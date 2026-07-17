# from __future__ import annotations

# import asyncio
# import json
# import re
# import uuid
# from collections import deque
# from dataclasses import asdict, is_dataclass
# from datetime import datetime, timezone
# from pathlib import Path
# from typing import Any
# from urllib.parse import urlparse

# import httpx

# from app.agents.download_content_agent import DownloadContentAgent
# from app.core.config import settings
# from app.utils.content_cleaner import parse_html
# from app.utils.log import setup_logger
# from app.utils.url_utils import (
#     extract_notice_id,
#     get_url_info,
#     is_current_notice_scope_url,
#     is_discovery_payload_url,
#     is_document_candidate_url,
#     is_schema_or_metadata_url,
#     is_static_asset_url,
#     is_tender_related_page_url,
#     is_useless_page_url,
#     normalize_url,
#     same_domain,
#     should_never_save_as_document,
# )

# logger = setup_logger(__name__)


# class WebsiteCrawlerAgent:
#     """
#     Recursive tender document crawler.

#     Fixes:
#     - If start URL is /Notice/<id>, crawler stays focused on that notice.
#     - Blocks /Search/Results, root page, pagination, and unrelated latest notices.
#     - Prevents wrong-notice PDF/OCDS download.
#     - Allows selected trusted external tender portals only.
#     - Blocks random external links like Twitter, LinkedIn, Google scripts, company homepages.
#     - Caps 429 retry wait to max 10 seconds.
#     """

#     MAX_RETRY_WAIT_SECONDS = 10.0

#     ALLOWED_EXTERNAL_TENDER_DOMAINS = {
#         "www.contractsfinder.service.gov.uk",
#         "contractsfinder.service.gov.uk",
#         "www.publiccontractsscotland.gov.uk",
#         "publiccontractsscotland.gov.uk",
#         "www.sell2wales.gov.wales",
#         "sell2wales.gov.wales",
#         "etendersni.gov.uk",
#         "www.etendersni.gov.uk",
#         "e-sourcingni.bravosolution.co.uk",
#         "supplierregistration.cabinetoffice.gov.uk",
#     }

#     def __init__(self) -> None:
#         self.downloader = DownloadContentAgent()

#     async def run(
#         self,
#         website_url: str,
#         *,
#         max_pages: int | None = None,
#         max_depth: int | None = None,
#         max_downloads: int | None = None,
#         crawl_mode: str | None = None,
#     ) -> dict[str, Any]:
#         start_url = normalize_url(website_url)

#         if not start_url:
#             raise ValueError("Invalid website_url")

#         crawl_id = f"CRAWL-{uuid.uuid4().hex[:10].upper()}"
#         notice_id = extract_notice_id(start_url)

#         output_dir = Path(settings.output_documents_dir) / crawl_id
#         output_dir.mkdir(parents=True, exist_ok=True)

#         requested_mode = (crawl_mode or settings.default_crawl_mode or "auto").lower().strip()

#         if requested_mode not in {"auto", "smart", "notice", "site"}:
#             requested_mode = "auto"

#         # IMPORTANT:
#         # Agar user direct /Notice/<id> se start karta hai,
#         # toh crawler ko Search Results/latest notices me nahi jaana chahiye.
#         if requested_mode in {"auto", "smart"} and notice_id:
#             effective_mode = "target_notice"
#         elif requested_mode in {"auto", "smart"}:
#             effective_mode = "smart"
#         else:
#             effective_mode = requested_mode

#         max_pages = max_pages or settings.max_total_pages
#         max_depth = max_depth if max_depth is not None else settings.max_page_depth
#         max_downloads = max_downloads or settings.max_download_files

#         summary: dict[str, Any] = {
#             "crawl_id": crawl_id,
#             "start_url": start_url,
#             "crawl_mode_requested": requested_mode,
#             "crawl_mode_effective": effective_mode,
#             "notice_id": notice_id,
#             "pages_visited": 0,
#             "links_found": 0,
#             "unique_links_found": 0,
#             "page_urls_visited": [],
#             "page_urls_queued": [start_url],
#             "page_urls_skipped": [],
#             "candidate_documents_checked": [],
#             "documents_found": 0,
#             "documents_downloaded": 0,
#             "documents_generated": 0,
#             "documents_skipped": 0,
#             "documents_rejected": 0,
#             "zip_files_extracted": 0,
#             "documents_extracted_from_zip": 0,
#             "document_files_saved_total": 0,
#             "discovery_payloads_processed": 0,
#             "discovered_document_urls_from_payloads": 0,
#             "files_saved": [],
#             "skipped_urls": [],
#             "rejected_urls": [],
#             "errors": [],
#             "output_folder": str(output_dir).replace("\\", "/"),
#             "log_file": settings.log_file,
#         }

#         logger.info(
#             "Crawl started: crawl_id=%s url=%s mode=%s notice_id=%s",
#             crawl_id,
#             start_url,
#             effective_mode,
#             notice_id,
#         )

#         notice_text = ""

#         page_queue: deque[tuple[str, int]] = deque([(start_url, 0)])
#         queued_pages: set[str] = {start_url}
#         visited_pages: set[str] = set()
#         seen_links: set[str] = set()

#         document_queue: deque[tuple[str, str]] = deque()
#         queued_documents: set[str] = set()

#         # Official Find Tender notice endpoints first.
#         if notice_id and settings.download_notice_pdf_endpoint:
#             base_notice = f"{get_url_info(start_url).origin}/Notice/{notice_id}"

#             self._enqueue_doc(
#                 document_queue,
#                 queued_documents,
#                 f"{base_notice}/PDF",
#                 start_url,
#                 priority=True,
#                 start_url=start_url,
#                 notice_id=notice_id,
#                 mode=effective_mode,
#             )

#             if settings.process_ocds_discovery_payload:
#                 self._enqueue_doc(
#                     document_queue,
#                     queued_documents,
#                     f"{base_notice}/OCDS/ReleasePackage",
#                     start_url,
#                     priority=False,
#                     start_url=start_url,
#                     notice_id=notice_id,
#                     mode=effective_mode,
#                 )

#         async with httpx.AsyncClient(
#             timeout=settings.request_timeout_seconds,
#             follow_redirects=True,
#             headers=self._page_headers(),
#             verify=False,
#         ) as client:
#             while (
#                 page_queue
#                 and summary["pages_visited"] < max_pages
#                 and summary["document_files_saved_total"] < max_downloads
#             ):
#                 page_url, depth = page_queue.popleft()

#                 if page_url in visited_pages:
#                     continue

#                 skip_reason = self._page_skip_reason(
#                     page_url,
#                     start_url=start_url,
#                     notice_id=notice_id,
#                     depth=depth,
#                     max_depth=max_depth,
#                     mode=effective_mode,
#                     is_start=(page_url == start_url),
#                 )

#                 if skip_reason:
#                     summary["page_urls_skipped"].append(
#                         {
#                             "url": page_url,
#                             "reason": skip_reason,
#                         }
#                     )
#                     continue

#                 await asyncio.sleep(settings.crawl_delay_seconds)

#                 response = await self._get_page_with_retries(client, page_url)
#                 visited_pages.add(page_url)

#                 if response is None:
#                     summary["page_urls_skipped"].append(
#                         {
#                             "url": page_url,
#                             "reason": "request_failed",
#                         }
#                     )
#                     continue

#                 if response.status_code >= 400:
#                     summary["page_urls_skipped"].append(
#                         {
#                             "url": page_url,
#                             "reason": f"http_{response.status_code}",
#                         }
#                     )
#                     continue

#                 content_type = response.headers.get("content-type", "")
#                 content_start = response.content[:800].lstrip().lower()

#                 is_html = (
#                     "text/html" in content_type.lower()
#                     or content_start.startswith((b"<!doctype", b"<html"))
#                     or b"<html" in content_start[:300]
#                 )

#                 if not is_html:
#                     self._enqueue_doc(
#                         document_queue,
#                         queued_documents,
#                         str(response.url),
#                         page_url,
#                         priority=True,
#                         start_url=start_url,
#                         notice_id=notice_id,
#                         mode=effective_mode,
#                     )

#                     await self._drain_document_queue(
#                         client,
#                         crawl_id,
#                         document_queue,
#                         queued_documents,
#                         start_url,
#                         notice_id,
#                         notice_text,
#                         summary,
#                         max_downloads,
#                         effective_mode,
#                     )
#                     continue

#                 try:
#                     text, links = parse_html(response.text, str(response.url))

#                 except Exception as exc:
#                     logger.exception(
#                         "HTML parse failed but crawl will continue: url=%s",
#                         page_url,
#                     )
#                     summary["page_urls_skipped"].append(
#                         {
#                             "url": page_url,
#                             "reason": f"html_parse_error:{exc}",
#                         }
#                     )
#                     continue

#                 if page_url == start_url or (notice_id and f"/Notice/{notice_id}" in page_url):
#                     notice_text = text or notice_text

#                 summary["pages_visited"] += 1
#                 summary["page_urls_visited"].append(page_url)
#                 summary["links_found"] += len(links)

#                 logger.info(
#                     "Visited page: %s links=%s depth=%s",
#                     page_url,
#                     len(links),
#                     depth,
#                 )

#                 for link in links:
#                     if link:
#                         seen_links.add(link)

#                 summary["unique_links_found"] = len(seen_links)

#                 if settings.save_page_content_to_output:
#                     page_name = f'PAGE_{summary["pages_visited"]:03d}.txt'
#                     (output_dir / page_name).write_text(
#                         text,
#                         encoding="utf-8",
#                         errors="ignore",
#                     )

#                 # Document links first.
#                 for link in links:
#                     nlink = normalize_url(link, base_url=page_url)

#                     if not nlink:
#                         continue

#                     if self._document_skip_reason(
#                         nlink,
#                         start_url=start_url,
#                         notice_id=notice_id,
#                         mode=effective_mode,
#                     ):
#                         continue

#                     if is_discovery_payload_url(nlink, notice_id=notice_id):
#                         self._enqueue_doc(
#                             document_queue,
#                             queued_documents,
#                             nlink,
#                             page_url,
#                             priority=False,
#                             start_url=start_url,
#                             notice_id=notice_id,
#                             mode=effective_mode,
#                         )

#                     elif is_document_candidate_url(nlink, notice_id=notice_id):
#                         self._enqueue_doc(
#                             document_queue,
#                             queued_documents,
#                             nlink,
#                             page_url,
#                             priority=True,
#                             start_url=start_url,
#                             notice_id=notice_id,
#                             mode=effective_mode,
#                         )

#                 await self._drain_document_queue(
#                     client,
#                     crawl_id,
#                     document_queue,
#                     queued_documents,
#                     start_url,
#                     notice_id,
#                     notice_text,
#                     summary,
#                     max_downloads,
#                     effective_mode,
#                 )

#                 # Page links follow only if valid scoped tender page.
#                 for link in links:
#                     nlink = normalize_url(link, base_url=page_url)

#                     if not nlink:
#                         continue

#                     if nlink in visited_pages or nlink in queued_pages:
#                         continue

#                     if is_document_candidate_url(nlink, notice_id=notice_id):
#                         continue

#                     if is_discovery_payload_url(nlink, notice_id=notice_id):
#                         continue

#                     reason = self._page_skip_reason(
#                         nlink,
#                         start_url=start_url,
#                         notice_id=notice_id,
#                         depth=depth + 1,
#                         max_depth=max_depth,
#                         mode=effective_mode,
#                         is_start=False,
#                     )

#                     if reason:
#                         # Summary ko useless links se huge mat banao.
#                         if reason not in {
#                             "not_tender_related_page",
#                             "static_asset_blocked",
#                             "schema_or_metadata_blocked",
#                             "search_or_listing_blocked",
#                             "root_page_blocked",
#                             "other_notice_blocked",
#                             "outside_target_notice_scope",
#                         }:
#                             summary["page_urls_skipped"].append(
#                                 {
#                                     "url": nlink,
#                                     "reason": reason,
#                                 }
#                             )
#                         continue

#                     queued_pages.add(nlink)
#                     page_queue.append((nlink, depth + 1))
#                     summary["page_urls_queued"].append(nlink)

#             await self._drain_document_queue(
#                 client,
#                 crawl_id,
#                 document_queue,
#                 queued_documents,
#                 start_url,
#                 notice_id,
#                 notice_text,
#                 summary,
#                 max_downloads,
#                 effective_mode,
#             )

#         summary["no_files_saved"] = len(summary["files_saved"]) == 0
#         summary["completed_at"] = datetime.now(timezone.utc).isoformat()

#         summary = self._json_safe(summary)

#         if settings.save_crawl_summary_json:
#             (output_dir / "crawl_summary.json").write_text(
#                 json.dumps(summary, indent=2, ensure_ascii=False),
#                 encoding="utf-8",
#             )

#         logger.info(
#             "Crawl completed: crawl_id=%s pages=%s saved=%s skipped=%s rejected=%s",
#             crawl_id,
#             summary["pages_visited"],
#             summary["document_files_saved_total"],
#             summary["documents_skipped"],
#             summary["documents_rejected"],
#         )

#         return {
#             "status": "success",
#             "crawl_id": crawl_id,
#             "message": "Website crawl completed. Check files_saved and output_folder.",
#             "summary": summary,
#         }

#     async def _drain_document_queue(
#         self,
#         client: httpx.AsyncClient,
#         crawl_id: str,
#         document_queue: deque[tuple[str, str]],
#         queued_documents: set[str],
#         start_url: str,
#         notice_id: str | None,
#         notice_text: str,
#         summary: dict[str, Any],
#         max_downloads: int,
#         mode: str,
#     ) -> None:
#         while (
#             document_queue
#             and summary["documents_found"] < settings.max_download_candidates
#             and summary["document_files_saved_total"] < max_downloads
#         ):
#             doc_url, source_page_url = document_queue.popleft()

#             skip_reason = self._document_skip_reason(
#                 doc_url,
#                 start_url=start_url,
#                 notice_id=notice_id,
#                 mode=mode,
#             )

#             if skip_reason:
#                 summary["documents_skipped"] += 1
#                 summary["skipped_urls"].append(
#                     {
#                         "url": doc_url,
#                         "reason": skip_reason,
#                     }
#                 )
#                 continue

#             summary["documents_found"] += 1
#             summary["candidate_documents_checked"].append(doc_url)

#             try:
#                 result = await self.downloader.process_candidate_url(
#                     client=client,
#                     crawl_id=crawl_id,
#                     url=doc_url,
#                     source_page_url=source_page_url,
#                     notice_id=notice_id,
#                     notice_text=notice_text,
#                 )

#             except Exception as exc:
#                 logger.exception(
#                     "Document processing failed but crawl will continue: url=%s",
#                     doc_url,
#                 )
#                 summary["errors"].append(
#                     {
#                         "url": doc_url,
#                         "error": f"document_processing_error:{exc}",
#                     }
#                 )
#                 continue

#             result = self._json_safe(result)
#             status = result.get("status")

#             if status == "discovery_payload_processed":
#                 summary["discovery_payloads_processed"] += 1

#                 discovered = result.get("discovered_urls", []) or []
#                 summary["discovered_document_urls_from_payloads"] += len(discovered)

#                 for discovered_url in discovered:
#                     self._enqueue_doc(
#                         document_queue,
#                         queued_documents,
#                         discovered_url,
#                         doc_url,
#                         priority=True,
#                         start_url=start_url,
#                         notice_id=notice_id,
#                         mode=mode,
#                     )

#             elif status == "downloaded":
#                 summary["documents_downloaded"] += 1

#                 extracted_files = result.get("extracted_files") or []
#                 extracted_ok = sum(
#                     1 for item in extracted_files if item.get("status") == "extracted"
#                 )

#                 if result.get("file_type") == "zip":
#                     if result.get("unzipped"):
#                         summary["zip_files_extracted"] += 1

#                     summary["documents_extracted_from_zip"] += extracted_ok

#                 summary["document_files_saved_total"] += 1 + extracted_ok
#                 summary["files_saved"].append(result)

#             elif status == "generated_notice_pdf_saved":
#                 summary["documents_generated"] += 1
#                 summary["document_files_saved_total"] += 1
#                 summary["files_saved"].append(result)

#             elif status == "rejected":
#                 summary["documents_rejected"] += 1
#                 summary["rejected_urls"].append(
#                     {
#                         "url": result.get("url"),
#                         "reason": result.get("reason"),
#                     }
#                 )

#             elif status == "error":
#                 summary["errors"].append(
#                     {
#                         "url": result.get("url"),
#                         "error": result.get("error"),
#                     }
#                 )

#             else:
#                 summary["documents_skipped"] += 1
#                 summary["skipped_urls"].append(
#                     {
#                         "url": result.get("url"),
#                         "reason": result.get("reason"),
#                     }
#                 )

#     def _page_skip_reason(
#         self,
#         url: str,
#         *,
#         start_url: str,
#         notice_id: str | None,
#         depth: int,
#         max_depth: int,
#         mode: str,
#         is_start: bool,
#     ) -> str | None:
#         if is_start:
#             return None

#         if depth > max_depth:
#             return "max_depth"

#         if is_static_asset_url(url):
#             return "static_asset_blocked"

#         if is_schema_or_metadata_url(url):
#             return "schema_or_metadata_blocked"

#         if should_never_save_as_document(url):
#             return "blocked_output_type"

#         if is_useless_page_url(url):
#             return "useless_page_blocked"

#         if notice_id and mode in {"target_notice", "notice"}:
#             if self._is_find_tender_root_or_search_noise(url, start_url=start_url):
#                 return "search_or_listing_blocked"

#             if self._is_other_notice_url(url, notice_id=notice_id):
#                 return "other_notice_blocked"

#         if not same_domain(url, start_url):
#             if getattr(settings, "follow_external_domains", False):
#                 return None

#             if not self._is_allowed_external_tender_domain(url):
#                 return "external_domain"

#             return None

#         if mode == "notice":
#             if not is_current_notice_scope_url(
#                 url,
#                 start_url=start_url,
#                 notice_id=notice_id,
#             ):
#                 return "outside_current_notice_scope"

#             return None

#         if mode == "target_notice":
#             if self._is_current_notice_or_related_page(
#                 url,
#                 start_url=start_url,
#                 notice_id=notice_id,
#             ):
#                 return None

#             return "outside_target_notice_scope"

#         if not is_tender_related_page_url(
#             url,
#             start_url=start_url,
#             notice_id=notice_id,
#             mode=mode,
#         ):
#             return "not_tender_related_page"

#         return None

#     def _document_skip_reason(
#         self,
#         url: str,
#         *,
#         start_url: str,
#         notice_id: str | None,
#         mode: str,
#     ) -> str | None:
#         if not url:
#             return "empty_url"

#         if is_static_asset_url(url):
#             return "static_asset_blocked"

#         if is_schema_or_metadata_url(url):
#             return "schema_or_metadata_blocked"

#         if should_never_save_as_document(url) and not is_discovery_payload_url(
#             url,
#             notice_id=notice_id,
#         ):
#             return "blocked_output_type"

#         if notice_id and mode in {"target_notice", "notice"}:
#             if self._is_find_tender_root_or_search_noise(url, start_url=start_url):
#                 return "search_or_listing_blocked"

#             other_notice_id = self._extract_notice_id_from_url(url)

#             if other_notice_id and other_notice_id != notice_id:
#                 return "other_notice_document_blocked"

#         if not same_domain(url, start_url):
#             if getattr(settings, "follow_external_domains", False):
#                 return None

#             if not self._is_allowed_external_tender_domain(url):
#                 return "external_domain"

#         return None

#     async def _get_page_with_retries(
#         self,
#         client: httpx.AsyncClient,
#         url: str,
#     ) -> httpx.Response | None:
#         last: httpx.Response | None = None

#         for attempt in range(1, settings.http_retry_count + 1):
#             try:
#                 response = await client.get(url)
#                 last = response

#                 if response.status_code == 429:
#                     wait = self._retry_after_seconds(response, attempt)
#                     logger.warning(
#                         "429 page rate limit url=%s attempt=%s wait=%ss",
#                         url,
#                         attempt,
#                         wait,
#                     )
#                     await asyncio.sleep(wait)
#                     continue

#                 if response.status_code in {500, 502, 503, 504}:
#                     await asyncio.sleep(
#                         min(
#                             settings.http_retry_backoff_seconds * attempt,
#                             self.MAX_RETRY_WAIT_SECONDS,
#                         )
#                     )
#                     continue

#                 return response

#             except httpx.HTTPError as exc:
#                 logger.warning(
#                     "Page request failed attempt=%s url=%s error=%s",
#                     attempt,
#                     url,
#                     exc,
#                 )
#                 await asyncio.sleep(
#                     min(
#                         settings.http_retry_backoff_seconds * attempt,
#                         self.MAX_RETRY_WAIT_SECONDS,
#                     )
#                 )

#         return last

#     @staticmethod
#     def _retry_after_seconds(response: httpx.Response, attempt: int) -> float:
#         retry_after = response.headers.get("retry-after")
#         max_wait = WebsiteCrawlerAgent.MAX_RETRY_WAIT_SECONDS

#         if retry_after:
#             try:
#                 return min(float(retry_after), max_wait)
#             except ValueError:
#                 pass

#         return min(
#             settings.rate_limit_sleep_seconds + settings.http_retry_backoff_seconds * attempt,
#             max_wait,
#         )

#     def _enqueue_doc(
#         self,
#         queue: deque[tuple[str, str]],
#         queued: set[str],
#         url: str,
#         source_page_url: str,
#         *,
#         priority: bool = False,
#         start_url: str | None = None,
#         notice_id: str | None = None,
#         mode: str | None = None,
#     ) -> None:
#         nurl = normalize_url(url, base_url=source_page_url)

#         if not nurl or nurl in queued:
#             return

#         if start_url and mode:
#             skip_reason = self._document_skip_reason(
#                 nurl,
#                 start_url=start_url,
#                 notice_id=notice_id,
#                 mode=mode,
#             )

#             if skip_reason:
#                 return

#         queued.add(nurl)
#         item = (nurl, source_page_url)

#         if priority:
#             queue.appendleft(item)
#         else:
#             queue.append(item)

#     def _is_find_tender_root_or_search_noise(self, url: str, *, start_url: str) -> bool:
#         if not same_domain(url, start_url):
#             return False

#         parsed = urlparse(url)
#         path = parsed.path.lower().rstrip("/")
#         query = parsed.query.lower()

#         if path in {"", "/"}:
#             return True

#         if path.startswith("/search"):
#             return True

#         if path.startswith("/dashboard/notices/form/control/hierarchy/popup"):
#             return True

#         if "origin=searchresults" in query:
#             return True

#         if re.search(r"(^|&)page=\d+", query):
#             return True

#         return False

#     @staticmethod
#     def _extract_notice_id_from_url(url: str) -> str | None:
#         match = re.search(r"/Notice/(\d{6}-\d{4})", url, flags=re.IGNORECASE)
#         if match:
#             return match.group(1)

#         return None

#     def _is_other_notice_url(self, url: str, *, notice_id: str) -> bool:
#         found_notice_id = self._extract_notice_id_from_url(url)

#         if not found_notice_id:
#             return False

#         return found_notice_id != notice_id

#     def _is_current_notice_or_related_page(
#         self,
#         url: str,
#         *,
#         start_url: str,
#         notice_id: str | None,
#     ) -> bool:
#         if not notice_id:
#             return is_tender_related_page_url(
#                 url,
#                 start_url=start_url,
#                 notice_id=notice_id,
#                 mode="smart",
#             )

#         lower = url.lower()
#         notice_lower = notice_id.lower()

#         if url.rstrip("/") == start_url.rstrip("/"):
#             return True

#         if f"/notice/{notice_lower}" in lower:
#             return True

#         if "/notice/attachment/" in lower:
#             return True

#         if f"/notice/{notice_lower}/ocds/" in lower:
#             return True

#         # Find Tender procurement OCDS page related to the current notice.
#         if same_domain(url, start_url) and "/procurement/ocds-" in lower:
#             return True

#         return False

#     @classmethod
#     def _is_allowed_external_tender_domain(cls, url: str) -> bool:
#         try:
#             domain = urlparse(url).netloc.lower()
#             return domain in cls.ALLOWED_EXTERNAL_TENDER_DOMAINS
#         except Exception:
#             return False

#     @staticmethod
#     def _json_safe(value: Any) -> Any:
#         if value is None or isinstance(value, (str, int, float, bool)):
#             return value

#         if is_dataclass(value):
#             return WebsiteCrawlerAgent._json_safe(asdict(value))

#         if isinstance(value, Path):
#             return str(value).replace("\\", "/")

#         if isinstance(value, bytes):
#             return value.decode("utf-8", errors="ignore")

#         if isinstance(value, dict):
#             return {
#                 str(k): WebsiteCrawlerAgent._json_safe(v)
#                 for k, v in value.items()
#             }

#         if isinstance(value, (list, tuple)):
#             return [WebsiteCrawlerAgent._json_safe(v) for v in value]

#         if isinstance(value, set):
#             return [
#                 WebsiteCrawlerAgent._json_safe(v)
#                 for v in sorted(value, key=str)
#             ]

#         return str(value)

#     @staticmethod
#     def _page_headers() -> dict[str, str]:
#         return {
#             "User-Agent": (
#                 "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
#                 "AppleWebKit/537.36 (KHTML, like Gecko) "
#                 "Chrome/124.0 Safari/537.36"
#             ),
#             "Accept": (
#                 "text/html,application/xhtml+xml,application/xml;q=0.9,"
#                 "application/json,*/*;q=0.8"
#             ),
#             "Accept-Language": "en-GB,en;q=0.9",
#             "Connection": "keep-alive",
#         }



#     #--------------------------------------------------------------------------------------------------    
# # from __future__ import annotations
# # from urllib.parse import urlparse
# # import asyncio
# # import json
# # import uuid
# # from dataclasses import asdict, is_dataclass
# # from collections import deque
# # from datetime import datetime, timezone
# # from pathlib import Path
# # from typing import Any

# # import httpx

# # from app.agents.download_content_agent import DownloadContentAgent
# # from app.core.config import settings
# # from app.utils.content_cleaner import parse_html
# # from app.utils.log import setup_logger
# # from app.utils.url_utils import (
# #     extract_notice_id,
# #     get_url_info,
# #     is_current_notice_scope_url,
# #     is_discovery_payload_url,
# #     is_document_candidate_url,
# #     is_schema_or_metadata_url,
# #     is_static_asset_url,
# #     is_tender_related_page_url,
# #     is_useless_page_url,
# #     normalize_url,
# #     same_domain,
# #     should_never_save_as_document,
# # )

# # logger = setup_logger(__name__)


# # class WebsiteCrawlerAgent:
# #     """
# #     Recursive tender document crawler.

# #     Core flow:
# #     1. Visit a page.
# #     2. Extract links from HTML, data attributes, and raw JS/HTML.
# #     3. If link is a document/download endpoint, download and verify it.
# #     4. If link is a tender/procurement/document-related page, visit it and repeat.
# #     5. Stay on same domain unless FOLLOW_EXTERNAL_DOMAINS=true.
# #     6. Never save JSON/TXT/XML/schema/static files as output documents.
# #     7. ZIP downloads are saved and valid inner documents are extracted.
# #     """

# #     MAX_RETRY_WAIT_SECONDS = 10.0

# #     def __init__(self) -> None:
# #         self.downloader = DownloadContentAgent()

# #     async def run(
# #         self,
# #         website_url: str,
# #         *,
# #         max_pages: int | None = None,
# #         max_depth: int | None = None,
# #         max_downloads: int | None = None,
# #         crawl_mode: str | None = None,
# #     ) -> dict[str, Any]:
# #         start_url = normalize_url(website_url)

# #         if not start_url:
# #             raise ValueError("Invalid website_url")

# #         crawl_id = f"CRAWL-{uuid.uuid4().hex[:10].upper()}"
# #         notice_id = extract_notice_id(start_url)

# #         output_dir = Path(settings.output_documents_dir) / crawl_id
# #         output_dir.mkdir(parents=True, exist_ok=True)

# #         requested_mode = (crawl_mode or settings.default_crawl_mode or "auto").lower().strip()

# #         if requested_mode not in {"auto", "smart", "notice", "site"}:
# #             requested_mode = "auto"

# #         effective_mode = "smart" if requested_mode in {"auto", "smart"} else requested_mode

# #         max_pages = max_pages or settings.max_total_pages
# #         max_depth = max_depth if max_depth is not None else settings.max_page_depth
# #         max_downloads = max_downloads or settings.max_download_files

# #         summary: dict[str, Any] = {
# #             "crawl_id": crawl_id,
# #             "start_url": start_url,
# #             "crawl_mode_requested": requested_mode,
# #             "crawl_mode_effective": effective_mode,
# #             "notice_id": notice_id,
# #             "pages_visited": 0,
# #             "links_found": 0,
# #             "unique_links_found": 0,
# #             "page_urls_visited": [],
# #             "page_urls_queued": [start_url],
# #             "page_urls_skipped": [],
# #             "candidate_documents_checked": [],
# #             "documents_found": 0,
# #             "documents_downloaded": 0,
# #             "documents_generated": 0,
# #             "documents_skipped": 0,
# #             "documents_rejected": 0,
# #             "zip_files_extracted": 0,
# #             "documents_extracted_from_zip": 0,
# #             "document_files_saved_total": 0,
# #             "discovery_payloads_processed": 0,
# #             "discovered_document_urls_from_payloads": 0,
# #             "files_saved": [],
# #             "skipped_urls": [],
# #             "rejected_urls": [],
# #             "errors": [],
# #             "output_folder": str(output_dir).replace("\\", "/"),
# #             "log_file": settings.log_file,
# #         }

# #         logger.info(
# #             "Crawl started: crawl_id=%s url=%s mode=%s notice_id=%s",
# #             crawl_id,
# #             start_url,
# #             effective_mode,
# #             notice_id,
# #         )

# #         notice_text = ""

# #         page_queue: deque[tuple[str, int]] = deque([(start_url, 0)])
# #         queued_pages: set[str] = {start_url}
# #         visited_pages: set[str] = set()
# #         seen_links: set[str] = set()

# #         document_queue: deque[tuple[str, str]] = deque()
# #         queued_documents: set[str] = set()

# #         if notice_id and settings.download_notice_pdf_endpoint:
# #             base_notice = f"{get_url_info(start_url).origin}/Notice/{notice_id}"

# #             self._enqueue_doc(
# #                 document_queue,
# #                 queued_documents,
# #                 f"{base_notice}/PDF",
# #                 start_url,
# #                 priority=True,
# #             )

# #             if settings.process_ocds_discovery_payload:
# #                 self._enqueue_doc(
# #                     document_queue,
# #                     queued_documents,
# #                     f"{base_notice}/OCDS/ReleasePackage",
# #                     start_url,
# #                     priority=False,
# #                 )

# #         async with httpx.AsyncClient(
# #             timeout=settings.request_timeout_seconds,
# #             follow_redirects=True,
# #             headers=self._page_headers(),
# #         ) as client:
# #             while (
# #                 page_queue
# #                 and summary["pages_visited"] < max_pages
# #                 and summary["document_files_saved_total"] < max_downloads
# #             ):
# #                 page_url, depth = page_queue.popleft()

# #                 if page_url in visited_pages:
# #                     continue

# #                 skip_reason = self._page_skip_reason(
# #                     page_url,
# #                     start_url=start_url,
# #                     notice_id=notice_id,
# #                     depth=depth,
# #                     max_depth=max_depth,
# #                     mode=effective_mode,
# #                     is_start=(page_url == start_url),
# #                 )

# #                 if skip_reason:
# #                     summary["page_urls_skipped"].append(
# #                         {
# #                             "url": page_url,
# #                             "reason": skip_reason,
# #                         }
# #                     )
# #                     continue

# #                 await asyncio.sleep(settings.crawl_delay_seconds)

# #                 response = await self._get_page_with_retries(client, page_url)
# #                 visited_pages.add(page_url)

# #                 if response is None:
# #                     summary["page_urls_skipped"].append(
# #                         {
# #                             "url": page_url,
# #                             "reason": "request_failed",
# #                         }
# #                     )
# #                     continue

# #                 if response.status_code >= 400:
# #                     summary["page_urls_skipped"].append(
# #                         {
# #                             "url": page_url,
# #                             "reason": f"http_{response.status_code}",
# #                         }
# #                     )
# #                     continue

# #                 content_type = response.headers.get("content-type", "")
# #                 content_start = response.content[:800].lstrip().lower()

# #                 is_html = (
# #                     "text/html" in content_type.lower()
# #                     or content_start.startswith((b"<!doctype", b"<html"))
# #                     or b"<html" in content_start[:300]
# #                 )

# #                 if not is_html:
# #                     self._enqueue_doc(
# #                         document_queue,
# #                         queued_documents,
# #                         str(response.url),
# #                         page_url,
# #                         priority=True,
# #                     )

# #                     await self._drain_document_queue(
# #                         client,
# #                         crawl_id,
# #                         document_queue,
# #                         queued_documents,
# #                         notice_id,
# #                         notice_text,
# #                         summary,
# #                         max_downloads,
# #                     )
# #                     continue

# #                 try:
# #                     text, links = parse_html(response.text, str(response.url))

# #                 except Exception as exc:
# #                     logger.exception(
# #                         "HTML parse failed but crawl will continue: url=%s",
# #                         page_url,
# #                     )
# #                     summary["page_urls_skipped"].append(
# #                         {
# #                             "url": page_url,
# #                             "reason": f"html_parse_error:{exc}",
# #                         }
# #                     )
# #                     continue

# #                 if page_url == start_url or (notice_id and f"/Notice/{notice_id}" in page_url):
# #                     notice_text = text or notice_text

# #                 summary["pages_visited"] += 1
# #                 summary["page_urls_visited"].append(page_url)
# #                 summary["links_found"] += len(links)

# #                 logger.info(
# #                     "Visited page: %s links=%s depth=%s",
# #                     page_url,
# #                     len(links),
# #                     depth,
# #                 )

# #                 for link in links:
# #                     if link:
# #                         seen_links.add(link)

# #                 summary["unique_links_found"] = len(seen_links)

# #                 if settings.save_page_content_to_output:
# #                     page_name = f'PAGE_{summary["pages_visited"]:03d}.txt'
# #                     (output_dir / page_name).write_text(
# #                         text,
# #                         encoding="utf-8",
# #                         errors="ignore",
# #                     )

# #                 for link in links:
# #                     nlink = normalize_url(link, base_url=page_url)

# #                     if not nlink:
# #                         continue

# #                     if is_discovery_payload_url(nlink, notice_id=notice_id):
# #                         self._enqueue_doc(
# #                             document_queue,
# #                             queued_documents,
# #                             nlink,
# #                             page_url,
# #                             priority=False,
# #                         )

# #                     elif is_document_candidate_url(nlink, notice_id=notice_id):
# #                         self._enqueue_doc(
# #                             document_queue,
# #                             queued_documents,
# #                             nlink,
# #                             page_url,
# #                             priority=True,
# #                         )

# #                 await self._drain_document_queue(
# #                     client,
# #                     crawl_id,
# #                     document_queue,
# #                     queued_documents,
# #                     notice_id,
# #                     notice_text,
# #                     summary,
# #                     max_downloads,
# #                 )

# #                 for link in links:
# #                     nlink = normalize_url(link, base_url=page_url)

# #                     if not nlink:
# #                         continue

# #                     if nlink in visited_pages or nlink in queued_pages:
# #                         continue

# #                     if is_document_candidate_url(nlink, notice_id=notice_id):
# #                         continue

# #                     if is_discovery_payload_url(nlink, notice_id=notice_id):
# #                         continue

# #                     reason = self._page_skip_reason(
# #                         nlink,
# #                         start_url=start_url,
# #                         notice_id=notice_id,
# #                         depth=depth + 1,
# #                         max_depth=max_depth,
# #                         mode=effective_mode,
# #                         is_start=False,
# #                     )

# #                     if reason:
# #                         if reason not in {
# #                             "not_tender_related_page",
# #                             "static_asset_blocked",
# #                             "schema_or_metadata_blocked",
# #                         }:
# #                             summary["page_urls_skipped"].append(
# #                                 {
# #                                     "url": nlink,
# #                                     "reason": reason,
# #                                 }
# #                             )
# #                         continue

# #                     queued_pages.add(nlink)
# #                     page_queue.append((nlink, depth + 1))
# #                     summary["page_urls_queued"].append(nlink)

# #             await self._drain_document_queue(
# #                 client,
# #                 crawl_id,
# #                 document_queue,
# #                 queued_documents,
# #                 notice_id,
# #                 notice_text,
# #                 summary,
# #                 max_downloads,
# #             )

# #         summary["no_files_saved"] = len(summary["files_saved"]) == 0
# #         summary["completed_at"] = datetime.now(timezone.utc).isoformat()

# #         summary = self._json_safe(summary)

# #         if settings.save_crawl_summary_json:
# #             (output_dir / "crawl_summary.json").write_text(
# #                 json.dumps(summary, indent=2, ensure_ascii=False),
# #                 encoding="utf-8",
# #             )

# #         logger.info(
# #             "Crawl completed: crawl_id=%s pages=%s saved=%s skipped=%s rejected=%s",
# #             crawl_id,
# #             summary["pages_visited"],
# #             summary["document_files_saved_total"],
# #             summary["documents_skipped"],
# #             summary["documents_rejected"],
# #         )

# #         return {
# #             "status": "success",
# #             "crawl_id": crawl_id,
# #             "message": "Website crawl completed. Check files_saved and output_folder.",
# #             "summary": summary,
# #         }

# #     async def _drain_document_queue(
# #         self,
# #         client: httpx.AsyncClient,
# #         crawl_id: str,
# #         document_queue: deque[tuple[str, str]],
# #         queued_documents: set[str],
# #         notice_id: str | None,
# #         notice_text: str,
# #         summary: dict[str, Any],
# #         max_downloads: int,
# #     ) -> None:
# #         while (
# #             document_queue
# #             and summary["documents_found"] < settings.max_download_candidates
# #             and summary["document_files_saved_total"] < max_downloads
# #         ):
# #             doc_url, source_page_url = document_queue.popleft()

# #             summary["documents_found"] += 1
# #             summary["candidate_documents_checked"].append(doc_url)

# #             try:
# #                 result = await self.downloader.process_candidate_url(
# #                     client=client,
# #                     crawl_id=crawl_id,
# #                     url=doc_url,
# #                     source_page_url=source_page_url,
# #                     notice_id=notice_id,
# #                     notice_text=notice_text,
# #                 )

# #             except Exception as exc:
# #                 logger.exception(
# #                     "Document processing failed but crawl will continue: url=%s",
# #                     doc_url,
# #                 )
# #                 summary["errors"].append(
# #                     {
# #                         "url": doc_url,
# #                         "error": f"document_processing_error:{exc}",
# #                     }
# #                 )
# #                 continue

# #             result = self._json_safe(result)
# #             status = result.get("status")

# #             if status == "discovery_payload_processed":
# #                 summary["discovery_payloads_processed"] += 1

# #                 discovered = result.get("discovered_urls", []) or []
# #                 summary["discovered_document_urls_from_payloads"] += len(discovered)

# #                 for discovered_url in discovered:
# #                     self._enqueue_doc(
# #                         document_queue,
# #                         queued_documents,
# #                         discovered_url,
# #                         doc_url,
# #                         priority=True,
# #                     )

# #             elif status == "downloaded":
# #                 summary["documents_downloaded"] += 1

# #                 extracted_files = result.get("extracted_files") or []
# #                 extracted_ok = sum(
# #                     1 for item in extracted_files if item.get("status") == "extracted"
# #                 )

# #                 if result.get("file_type") == "zip":
# #                     if result.get("unzipped"):
# #                         summary["zip_files_extracted"] += 1

# #                     summary["documents_extracted_from_zip"] += extracted_ok

# #                 summary["document_files_saved_total"] += 1 + extracted_ok
# #                 summary["files_saved"].append(result)

# #             elif status == "generated_notice_pdf_saved":
# #                 summary["documents_generated"] += 1
# #                 summary["document_files_saved_total"] += 1
# #                 summary["files_saved"].append(result)

# #             elif status == "rejected":
# #                 summary["documents_rejected"] += 1
# #                 summary["rejected_urls"].append(
# #                     {
# #                         "url": result.get("url"),
# #                         "reason": result.get("reason"),
# #                     }
# #                 )

# #             elif status == "error":
# #                 summary["errors"].append(
# #                     {
# #                         "url": result.get("url"),
# #                         "error": result.get("error"),
# #                     }
# #                 )

# #             else:
# #                 summary["documents_skipped"] += 1
# #                 summary["skipped_urls"].append(
# #                     {
# #                         "url": result.get("url"),
# #                         "reason": result.get("reason"),
# #                     }
# #                 )

# #     def _page_skip_reason(
# #         self,
# #         url: str,
# #         *,
# #         start_url: str,
# #         notice_id: str | None,
# #         depth: int,
# #         max_depth: int,
# #         mode: str,
# #         is_start: bool,
# #     ) -> str | None:
# #         if is_start:
# #             return None

# #         if depth > max_depth:
# #             return "max_depth"

# #         if not settings.follow_external_domains and not same_domain(url, start_url):
# #             return "external_domain"

# #         if is_static_asset_url(url):
# #             return "static_asset_blocked"

# #         if is_schema_or_metadata_url(url):
# #             return "schema_or_metadata_blocked"

# #         if should_never_save_as_document(url):
# #             return "blocked_output_type"

# #         if is_useless_page_url(url):
# #             return "useless_page_blocked"

# #         if mode == "notice":
# #             if not is_current_notice_scope_url(
# #                 url,
# #                 start_url=start_url,
# #                 notice_id=notice_id,
# #             ):
# #                 return "outside_current_notice_scope"

# #             return None

# #         if not is_tender_related_page_url(
# #             url,
# #             start_url=start_url,
# #             notice_id=notice_id,
# #             mode=mode,
# #         ):
# #             return "not_tender_related_page"

# #         return None

# #     async def _get_page_with_retries(
# #         self,
# #         client: httpx.AsyncClient,
# #         url: str,
# #     ) -> httpx.Response | None:
# #         last: httpx.Response | None = None

# #         for attempt in range(1, settings.http_retry_count + 1):
# #             try:
# #                 response = await client.get(url)
# #                 last = response

# #                 if response.status_code == 429:
# #                     wait = self._retry_after_seconds(response, attempt)
# #                     logger.warning(
# #                         "429 page rate limit url=%s attempt=%s wait=%ss",
# #                         url,
# #                         attempt,
# #                         wait,
# #                     )
# #                     await asyncio.sleep(wait)
# #                     continue

# #                 if response.status_code in {500, 502, 503, 504}:
# #                     await asyncio.sleep(
# #                         min(
# #                             settings.http_retry_backoff_seconds * attempt,
# #                             self.MAX_RETRY_WAIT_SECONDS,
# #                         )
# #                     )
# #                     continue

# #                 return response

# #             except httpx.HTTPError as exc:
# #                 logger.warning(
# #                     "Page request failed attempt=%s url=%s error=%s",
# #                     attempt,
# #                     url,
# #                     exc,
# #                 )
# #                 await asyncio.sleep(
# #                     min(
# #                         settings.http_retry_backoff_seconds * attempt,
# #                         self.MAX_RETRY_WAIT_SECONDS,
# #                     )
# #                 )

# #         return last

# #     @staticmethod
# #     def _retry_after_seconds(response: httpx.Response, attempt: int) -> float:
# #         retry_after = response.headers.get("retry-after")
# #         max_wait = WebsiteCrawlerAgent.MAX_RETRY_WAIT_SECONDS

# #         if retry_after:
# #             try:
# #                 return min(float(retry_after), max_wait)
# #             except ValueError:
# #                 pass

# #         return min(
# #             settings.rate_limit_sleep_seconds + settings.http_retry_backoff_seconds * attempt,
# #             max_wait,
# #         )

# #     @staticmethod
# #     def _enqueue_doc(
# #         queue: deque[tuple[str, str]],
# #         queued: set[str],
# #         url: str,
# #         source_page_url: str,
# #         *,
# #         priority: bool = False,
# #     ) -> None:
# #         nurl = normalize_url(url, base_url=source_page_url)

# #         if not nurl or nurl in queued:
# #             return

# #         if is_static_asset_url(nurl):
# #             return

# #         if is_schema_or_metadata_url(nurl):
# #             return

# #         if should_never_save_as_document(nurl) and not is_discovery_payload_url(nurl):
# #             return

# #         queued.add(nurl)
# #         item = (nurl, source_page_url)

# #         if priority:
# #             queue.appendleft(item)
# #         else:
# #             queue.append(item)

# #     @staticmethod
# #     def _json_safe(value: Any) -> Any:
# #         if value is None or isinstance(value, (str, int, float, bool)):
# #             return value

# #         if is_dataclass(value):
# #             return WebsiteCrawlerAgent._json_safe(asdict(value))

# #         if isinstance(value, Path):
# #             return str(value).replace("\\", "/")

# #         if isinstance(value, bytes):
# #             return value.decode("utf-8", errors="ignore")

# #         if isinstance(value, dict):
# #             return {
# #                 str(k): WebsiteCrawlerAgent._json_safe(v)
# #                 for k, v in value.items()
# #             }

# #         if isinstance(value, (list, tuple)):
# #             return [WebsiteCrawlerAgent._json_safe(v) for v in value]

# #         if isinstance(value, set):
# #             return [
# #                 WebsiteCrawlerAgent._json_safe(v)
# #                 for v in sorted(value, key=str)
# #             ]

# #         return str(value)

# #     @staticmethod
# #     def _page_headers() -> dict[str, str]:
# #         return {
# #             "User-Agent": (
# #                 "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
# #                 "AppleWebKit/537.36 (KHTML, like Gecko) "
# #                 "Chrome/124.0 Safari/537.36"
# #             ),
# #             "Accept": (
# #                 "text/html,application/xhtml+xml,application/xml;q=0.9,"
# #                 "application/json,*/*;q=0.8"
# #             ),
# #             "Accept-Language": "en-GB,en;q=0.9",
# #             "Connection": "keep-alive",
# #         }



# from __future__ import annotations

# import asyncio
# import json
# import re
# import uuid
# from collections import deque
# from dataclasses import asdict, is_dataclass
# from datetime import datetime, timezone
# from pathlib import Path
# from typing import Any
# from urllib.parse import unquote, urlparse

# import httpx

# from app.agents.download_content_agent import DownloadContentAgent
# from app.core.config import settings
# from app.services.mongo_service import mongo_service
# from app.utils.content_cleaner import parse_html
# from app.utils.log import setup_logger
# from app.utils.url_utils import (
#     is_discovery_payload_url,
#     is_document_candidate_url,
#     is_external_download_allowed,
#     is_probably_html,
#     is_schema_or_metadata_url,
#     is_static_asset_url,
#     is_useless_page_url,
#     normalize_url,
#     same_domain,
#     should_follow_page_url,
#     should_never_save_as_document,
# )

# logger = setup_logger(__name__)


# class WebsiteCrawlerAgent:
#     """
#     Generic Website File Collector.

#     Final behavior:
#     - No tender keyword filtering.
#     - Images are completely blocked: png/jpg/jpeg/gif/svg/webp/bmp/tiff/ico/heic/heif/avif.
#     - baseUrl is the fixed entry point for the whole run.
#     - parentUrl is the current page where a link was found.
#     - childUrl/documentUrl is the discovered file/download URL.
#     - HTML page crawling stays same-domain.
#     - External file/download links are allowed only if they look downloadable.
#     - Valid files are documents only: pdf/doc/docx/xls/xlsx/csv/ppt/pptx/zip/rtf/odt/ods.
#     - ZIP archive parent record and extracted child file records are saved by DownloadContentAgent.
#     """

#     MAX_RETRY_WAIT_SECONDS = 10.0
#     MAX_DEPTH_HARD_LIMIT = 5
#     MAX_LINK_DECISIONS_IN_SUMMARY = 1200

#     IMAGE_EXTENSIONS = {
#         "png",
#         "jpg",
#         "jpeg",
#         "gif",
#         "svg",
#         "webp",
#         "bmp",
#         "tif",
#         "tiff",
#         "ico",
#         "heic",
#         "heif",
#         "avif",
#     }

#     IMAGE_CONTENT_TYPES = {
#         "image/png",
#         "image/jpeg",
#         "image/jpg",
#         "image/gif",
#         "image/svg+xml",
#         "image/webp",
#         "image/bmp",
#         "image/tiff",
#         "image/x-icon",
#         "image/vnd.microsoft.icon",
#         "image/heic",
#         "image/heif",
#         "image/avif",
#     }

#     DOCUMENT_HOLDER_KEYWORDS = {
#         "download",
#         "downloads",
#         "attachment",
#         "attachments",
#         "document",
#         "documents",
#         "file",
#         "files",
#         "resource",
#         "resources",
#         "pack",
#         "folder",
#         "library",
#         "media",
#         "open",
#     }

#     ATTR_LINK_RE = re.compile(
#         r"""(?ix)
#         \b(?:href|src|data-url|data-href|data-download-url|data-file-url|data-document-url|data-attachment-url)
#         \s*=\s*
#         (?:
#             "([^"]+)" |
#             '([^']+)' |
#             ([^\s"'<>]+)
#         )
#         """
#     )

#     RAW_HTTP_URL_RE = re.compile(
#         r"""(?i)\bhttps?://[^\s"'<>\\)]+"""
#     )

#     def __init__(self) -> None:
#         self.downloader = DownloadContentAgent()

#     async def run(
#         self,
#         website_url: str | None = None,
#         *,
#         process_id: str | None = None,
#         base_url: str | None = None,
#         created_by: str | None = None,
#         max_pages: int | None = None,
#         max_depth: int | None = None,
#         max_downloads: int | None = None,
#         crawl_mode: str | None = None,
#     ) -> dict[str, Any]:
#         start_url = normalize_url(base_url or website_url)

#         if not start_url:
#             raise ValueError("Invalid baseUrl/website_url")

#         process_id = process_id or f"PROC-{uuid.uuid4().hex[:10].upper()}"
#         run_id = f"RUN-{uuid.uuid4().hex[:10].upper()}"

#         max_pages = int(max_pages or settings.max_total_pages)
#         max_depth = int(max_depth if max_depth is not None else settings.max_page_depth)
#         max_depth = max(0, min(max_depth, self.MAX_DEPTH_HARD_LIMIT))
#         max_downloads = int(max_downloads or settings.max_download_files)

#         output_dir = Path(settings.output_documents_dir) / run_id
#         output_dir.mkdir(parents=True, exist_ok=True)

#         request_payload = {
#             "processId": process_id,
#             "runId": run_id,
#             "baseUrl": start_url,
#             "maxPages": max_pages,
#             "maxDepth": max_depth,
#             "maxDownloads": max_downloads,
#             "createdBy": created_by,
#             "crawlMode": crawl_mode,
#         }

#         await mongo_service.create_run(
#             process_id=process_id,
#             run_id=run_id,
#             base_url=start_url,
#             request_payload=request_payload,
#             created_by=created_by,
#         )

#         summary: dict[str, Any] = {
#             "processId": process_id,
#             "runId": run_id,
#             "crawl_id": run_id,
#             "baseUrl": start_url,
#             "start_url": start_url,
#             "maxDepth": max_depth,
#             "maxPages": max_pages,
#             "maxDownloads": max_downloads,
#             "pages_visited": 0,
#             "links_found": 0,
#             "unique_links_found": 0,
#             "page_urls_visited": [],
#             "page_urls_queued": [start_url],
#             "page_urls_skipped": [],
#             "candidate_documents_checked": [],
#             "documents_found": 0,
#             "documents_downloaded": 0,
#             "documents_skipped": 0,
#             "documents_rejected": 0,
#             "zip_files_extracted": 0,
#             "documents_extracted_from_zip": 0,
#             "document_files_saved_total": 0,
#             "discovery_payloads_processed": 0,
#             "discovered_document_urls_from_payloads": 0,
#             "mongo_records_inserted_estimate": 0,
#             "files_saved": [],
#             "skipped_urls": [],
#             "rejected_urls": [],
#             "errors": [],
#             "link_decisions_sample": [],
#             "link_decisions_total": 0,
#             "link_decisions_truncated": False,
#             "output_folder": str(output_dir).replace("\\", "/"),
#             "log_file": settings.log_file,
#         }

#         logger.info(
#             "Generic crawl started: process_id=%s run_id=%s baseUrl=%s maxDepth=%s maxPages=%s",
#             process_id,
#             run_id,
#             start_url,
#             max_depth,
#             max_pages,
#         )

#         page_queue: deque[dict[str, Any]] = deque(
#             [
#                 {
#                     "url": start_url,
#                     "depth": 0,
#                     "parentUrl": None,
#                     "linkText": "base",
#                     "documentLabel": "base",
#                 }
#             ]
#         )

#         queued_pages: set[str] = {start_url}
#         visited_pages: set[str] = set()
#         seen_links: set[str] = set()

#         document_queue: deque[dict[str, Any]] = deque()
#         queued_documents: set[str] = set()

#         async with httpx.AsyncClient(
#             timeout=settings.request_timeout_seconds,
#             follow_redirects=True,
#             headers=self._page_headers(),
#             verify=False,
#         ) as client:
#             while (
#                 page_queue
#                 and summary["pages_visited"] < max_pages
#                 and summary["document_files_saved_total"] < max_downloads
#             ):
#                 page_item = page_queue.popleft()
#                 page_url = page_item["url"]
#                 depth = int(page_item.get("depth", 0))

#                 if page_url in visited_pages:
#                     continue

#                 skip_reason = self._page_skip_reason(
#                     page_url,
#                     base_url=start_url,
#                     depth=depth,
#                     max_depth=max_depth,
#                     is_start=(page_url == start_url),
#                 )

#                 if skip_reason:
#                     summary["page_urls_skipped"].append(
#                         {
#                             "url": page_url,
#                             "reason": skip_reason,
#                             "depth": depth,
#                         }
#                     )
#                     continue

#                 await asyncio.sleep(settings.crawl_delay_seconds)

#                 response = await self._get_page_with_retries(client, page_url)
#                 visited_pages.add(page_url)

#                 if response is None:
#                     summary["page_urls_skipped"].append(
#                         {
#                             "url": page_url,
#                             "reason": "request_failed",
#                             "depth": depth,
#                         }
#                     )
#                     continue

#                 if response.status_code >= 400:
#                     summary["page_urls_skipped"].append(
#                         {
#                             "url": page_url,
#                             "reason": f"http_{response.status_code}",
#                             "depth": depth,
#                         }
#                     )
#                     continue

#                 content_type = response.headers.get("content-type", "")
#                 content = response.content or b""

#                 if self._is_image_content_type(content_type):
#                     summary["page_urls_skipped"].append(
#                         {
#                             "url": page_url,
#                             "reason": "image_content_blocked",
#                             "depth": depth,
#                         }
#                     )
#                     continue

#                 if not is_probably_html(content_type, content):
#                     self._enqueue_doc(
#                         queue=document_queue,
#                         queued=queued_documents,
#                         url=str(response.url),
#                         parent_url=page_item.get("parentUrl") or start_url,
#                         base_url=start_url,
#                         link_text=page_item.get("linkText") or "download",
#                         document_label=page_item.get("documentLabel") or "download",
#                         depth=depth,
#                         priority=True,
#                         summary=summary,
#                     )

#                     await self._drain_document_queue(
#                         client=client,
#                         document_queue=document_queue,
#                         queued_documents=queued_documents,
#                         process_id=process_id,
#                         run_id=run_id,
#                         base_url=start_url,
#                         summary=summary,
#                         max_downloads=max_downloads,
#                         created_by=created_by,
#                     )
#                     continue

#                 try:
#                     clean_text, parsed_link_items = parse_html(response.text, str(response.url))
#                     link_items = self._merge_with_raw_links(
#                         parsed_link_items,
#                         response.text,
#                         str(response.url),
#                     )
#                 except Exception as exc:
#                     logger.exception("HTML parse failed but crawl will continue: url=%s", page_url)
#                     summary["page_urls_skipped"].append(
#                         {
#                             "url": page_url,
#                             "reason": f"html_parse_error:{exc}",
#                             "depth": depth,
#                         }
#                     )
#                     continue

#                 summary["pages_visited"] += 1
#                 summary["page_urls_visited"].append(page_url)
#                 summary["links_found"] += len(link_items)

#                 logger.info(
#                     "Visited page: %s links=%s depth=%s",
#                     page_url,
#                     len(link_items),
#                     depth,
#                 )

#                 for item in link_items:
#                     link_url = item.get("url") if isinstance(item, dict) else str(item)
#                     if link_url:
#                         seen_links.add(link_url)

#                 summary["unique_links_found"] = len(seen_links)

#                 if settings.save_page_content_to_output:
#                     page_name = f'PAGE_{summary["pages_visited"]:03d}.txt'
#                     (output_dir / page_name).write_text(
#                         clean_text,
#                         encoding="utf-8",
#                         errors="ignore",
#                     )

#                 # Pass 1: document/download candidates first.
#                 for item in link_items:
#                     self._handle_discovered_link(
#                         item=item,
#                         page_url=page_url,
#                         start_url=start_url,
#                         depth=depth,
#                         max_depth=max_depth,
#                         document_queue=document_queue,
#                         queued_documents=queued_documents,
#                         page_queue=page_queue,
#                         queued_pages=queued_pages,
#                         visited_pages=visited_pages,
#                         summary=summary,
#                         document_pass=True,
#                     )

#                 await self._drain_document_queue(
#                     client=client,
#                     document_queue=document_queue,
#                     queued_documents=queued_documents,
#                     process_id=process_id,
#                     run_id=run_id,
#                     base_url=start_url,
#                     summary=summary,
#                     max_downloads=max_downloads,
#                     created_by=created_by,
#                 )

#                 # Pass 2: useful same-domain pages.
#                 for item in link_items:
#                     self._handle_discovered_link(
#                         item=item,
#                         page_url=page_url,
#                         start_url=start_url,
#                         depth=depth,
#                         max_depth=max_depth,
#                         document_queue=document_queue,
#                         queued_documents=queued_documents,
#                         page_queue=page_queue,
#                         queued_pages=queued_pages,
#                         visited_pages=visited_pages,
#                         summary=summary,
#                         document_pass=False,
#                     )

#             await self._drain_document_queue(
#                 client=client,
#                 document_queue=document_queue,
#                 queued_documents=queued_documents,
#                 process_id=process_id,
#                 run_id=run_id,
#                 base_url=start_url,
#                 summary=summary,
#                 max_downloads=max_downloads,
#                 created_by=created_by,
#             )

#         summary["no_files_saved"] = len(summary["files_saved"]) == 0
#         summary["completed_at"] = datetime.now(timezone.utc).isoformat()
#         summary = self._json_safe(summary)

#         if settings.save_crawl_summary_json:
#             (output_dir / "crawl_summary.json").write_text(
#                 json.dumps(summary, indent=2, ensure_ascii=False),
#                 encoding="utf-8",
#             )

#         final_status = "completed"
#         final_message = "Website file collection completed."

#         await mongo_service.update_run(
#             run_id=run_id,
#             status=final_status,
#             summary=summary,
#             message=final_message,
#             modified_by=created_by,
#         )

#         logger.info(
#             "Generic crawl completed: process_id=%s run_id=%s pages=%s saved=%s skipped=%s rejected=%s",
#             process_id,
#             run_id,
#             summary["pages_visited"],
#             summary["document_files_saved_total"],
#             summary["documents_skipped"],
#             summary["documents_rejected"],
#         )

#         return {
#             "status": "success",
#             "processId": process_id,
#             "runId": run_id,
#             "crawl_id": run_id,
#             "message": final_message,
#             "summary": summary,
#         }

#     def _handle_discovered_link(
#         self,
#         *,
#         item: dict[str, Any] | str,
#         page_url: str,
#         start_url: str,
#         depth: int,
#         max_depth: int,
#         document_queue: deque[dict[str, Any]],
#         queued_documents: set[str],
#         page_queue: deque[dict[str, Any]],
#         queued_pages: set[str],
#         visited_pages: set[str],
#         summary: dict[str, Any],
#         document_pass: bool,
#     ) -> None:
#         link_url = item.get("url") if isinstance(item, dict) else str(item)
#         link_text = item.get("linkText") if isinstance(item, dict) else None
#         document_label = item.get("documentLabel") if isinstance(item, dict) else None

#         nlink = normalize_url(link_url, base_url=page_url)

#         if not nlink:
#             return

#         next_depth = depth + 1

#         if self._is_image_url(nlink):
#             self._record_link_decision(
#                 summary,
#                 url=nlink,
#                 parent_url=page_url,
#                 depth=next_depth,
#                 decision="skip",
#                 reason="image_url_blocked",
#                 link_text=link_text,
#             )
#             return

#         if next_depth > max_depth:
#             self._record_link_decision(
#                 summary,
#                 url=nlink,
#                 parent_url=page_url,
#                 depth=next_depth,
#                 decision="skip",
#                 reason="max_depth",
#                 link_text=link_text,
#             )
#             return

#         is_doc_like = is_document_candidate_url(nlink)
#         is_discovery = bool(
#             getattr(settings, "process_ocds_discovery_payload", False)
#             and is_discovery_payload_url(nlink)
#         )

#         if document_pass:
#             if is_discovery:
#                 self._enqueue_doc(
#                     queue=document_queue,
#                     queued=queued_documents,
#                     url=nlink,
#                     parent_url=page_url,
#                     base_url=start_url,
#                     link_text=link_text,
#                     document_label=document_label,
#                     depth=next_depth,
#                     priority=False,
#                     summary=summary,
#                 )
#                 return

#             if is_doc_like:
#                 skip_reason = self._document_skip_reason(nlink, base_url=start_url)
#                 if skip_reason:
#                     self._record_link_decision(
#                         summary,
#                         url=nlink,
#                         parent_url=page_url,
#                         depth=next_depth,
#                         decision="skip_document",
#                         reason=skip_reason,
#                         link_text=link_text,
#                     )
#                     return

#                 self._enqueue_doc(
#                     queue=document_queue,
#                     queued=queued_documents,
#                     url=nlink,
#                     parent_url=page_url,
#                     base_url=start_url,
#                     link_text=link_text,
#                     document_label=document_label,
#                     depth=next_depth,
#                     priority=True,
#                     summary=summary,
#                 )

#                 # Some same-domain "download/document" URLs are actually HTML holder pages.
#                 # So we also crawl them as pages when they have no direct file extension.
#                 if self._should_also_visit_doc_like_page(
#                     nlink,
#                     base_url=start_url,
#                     next_depth=next_depth,
#                     max_depth=max_depth,
#                     visited_pages=visited_pages,
#                     queued_pages=queued_pages,
#                 ):
#                     self._enqueue_page(
#                         queue=page_queue,
#                         queued=queued_pages,
#                         url=nlink,
#                         parent_url=page_url,
#                         link_text=link_text,
#                         document_label=document_label,
#                         depth=next_depth,
#                         priority=self._is_useful_page_candidate(nlink, link_text),
#                         summary=summary,
#                     )
#                 return

#             return

#         # Page pass.
#         if is_doc_like or is_discovery:
#             return

#         if nlink in visited_pages or nlink in queued_pages:
#             return

#         if not should_follow_page_url(
#             nlink,
#             base_url=start_url,
#             max_depth=max_depth,
#             next_depth=next_depth,
#             block_search_pages=settings.block_generic_search_pages,
#         ):
#             self._record_link_decision(
#                 summary,
#                 url=nlink,
#                 parent_url=page_url,
#                 depth=next_depth,
#                 decision="skip_page",
#                 reason="should_follow_page_url_false",
#                 link_text=link_text,
#             )
#             return

#         self._enqueue_page(
#             queue=page_queue,
#             queued=queued_pages,
#             url=nlink,
#             parent_url=page_url,
#             link_text=link_text,
#             document_label=document_label,
#             depth=next_depth,
#             priority=self._is_useful_page_candidate(nlink, link_text),
#             summary=summary,
#         )

#     async def _drain_document_queue(
#         self,
#         *,
#         client: httpx.AsyncClient,
#         document_queue: deque[dict[str, Any]],
#         queued_documents: set[str],
#         process_id: str,
#         run_id: str,
#         base_url: str,
#         summary: dict[str, Any],
#         max_downloads: int,
#         created_by: str | None,
#     ) -> None:
#         while (
#             document_queue
#             and summary["documents_found"] < settings.max_download_candidates
#             and summary["document_files_saved_total"] < max_downloads
#         ):
#             doc_item = document_queue.popleft()

#             doc_url = doc_item["url"]
#             parent_url = doc_item["parentUrl"]
#             depth = int(doc_item.get("depth", 1))

#             skip_reason = self._document_skip_reason(doc_url, base_url=base_url)

#             if skip_reason:
#                 summary["documents_skipped"] += 1
#                 summary["skipped_urls"].append(
#                     {
#                         "url": doc_url,
#                         "reason": skip_reason,
#                         "parentUrl": parent_url,
#                         "depth": depth,
#                     }
#                 )
#                 continue

#             summary["documents_found"] += 1
#             summary["candidate_documents_checked"].append(
#                 {
#                     "url": doc_url,
#                     "parentUrl": parent_url,
#                     "depth": depth,
#                     "linkText": doc_item.get("linkText"),
#                     "documentLabel": doc_item.get("documentLabel"),
#                 }
#             )

#             try:
#                 result = await self.downloader.process_candidate_url(
#                     client=client,
#                     process_id=process_id,
#                     run_id=run_id,
#                     base_url=base_url,
#                     parent_url=parent_url,
#                     child_url=doc_url,
#                     url=doc_url,
#                     link_text=doc_item.get("linkText"),
#                     document_label=doc_item.get("documentLabel"),
#                     depth=depth,
#                     created_by=created_by,
#                     source_page_url=parent_url,
#                     notice_id=None,
#                     notice_text="",
#                 )

#             except Exception as exc:
#                 logger.exception("Document processing failed but crawl will continue: url=%s", doc_url)
#                 summary["errors"].append(
#                     {
#                         "url": doc_url,
#                         "error": f"document_processing_error:{exc}",
#                         "parentUrl": parent_url,
#                         "depth": depth,
#                     }
#                 )
#                 continue

#             result = self._json_safe(result)
#             status = result.get("status")

#             if status == "discovery_payload_processed":
#                 summary["discovery_payloads_processed"] += 1

#                 discovered = result.get("discovered_urls", []) or []
#                 summary["discovered_document_urls_from_payloads"] += len(discovered)

#                 for discovered_url in discovered:
#                     if self._is_image_url(str(discovered_url)):
#                         continue

#                     self._enqueue_doc(
#                         queue=document_queue,
#                         queued=queued_documents,
#                         url=discovered_url,
#                         parent_url=doc_url,
#                         base_url=base_url,
#                         link_text="discovered document",
#                         document_label="discovered_document",
#                         depth=depth + 1,
#                         priority=True,
#                         summary=summary,
#                     )

#             elif status == "downloaded":
#                 # Extra safety: if downloader returns image file type, do not count/save it in summary.
#                 if self._is_image_file_type(result.get("file_type")) or self._is_image_content_type(result.get("content_type")):
#                     summary["documents_skipped"] += 1
#                     summary["skipped_urls"].append(
#                         {
#                             "url": result.get("url") or doc_url,
#                             "reason": "image_download_blocked",
#                             "parentUrl": parent_url,
#                             "depth": depth,
#                         }
#                     )
#                     continue

#                 summary["documents_downloaded"] += 1

#                 extracted_files = result.get("extracted_files") or []
#                 extracted_ok = [
#                     item
#                     for item in extracted_files
#                     if item.get("status") == "extracted"
#                     and not self._is_image_file_type(item.get("file_type"))
#                     and not self._is_image_url(str(item.get("filename") or ""))
#                 ]

#                 if result.get("file_type") == "zip":
#                     if result.get("unzipped"):
#                         summary["zip_files_extracted"] += 1

#                     summary["documents_extracted_from_zip"] += len(extracted_ok)

#                 summary["document_files_saved_total"] += 1 + len(extracted_ok)
#                 summary["mongo_records_inserted_estimate"] += 1 + len(extracted_ok)

#                 if extracted_files and len(extracted_ok) != len(extracted_files):
#                     result["extracted_files"] = extracted_ok
#                     result["image_extracted_files_removed_from_summary"] = True

#                 summary["files_saved"].append(result)

#             elif status == "rejected":
#                 summary["documents_rejected"] += 1
#                 summary["rejected_urls"].append(
#                     {
#                         "url": result.get("url"),
#                         "reason": result.get("reason"),
#                         "parentUrl": parent_url,
#                         "depth": depth,
#                     }
#                 )

#             else:
#                 summary["documents_skipped"] += 1
#                 summary["skipped_urls"].append(
#                     {
#                         "url": result.get("url"),
#                         "reason": result.get("reason"),
#                         "parentUrl": parent_url,
#                         "depth": depth,
#                     }
#                 )

#     def _page_skip_reason(
#         self,
#         url: str,
#         *,
#         base_url: str,
#         depth: int,
#         max_depth: int,
#         is_start: bool,
#     ) -> str | None:
#         if is_start:
#             return None

#         if depth > max_depth:
#             return "max_depth"

#         if self._is_image_url(url):
#             return "image_url_blocked"

#         if not same_domain(url, base_url):
#          if not settings.follow_external_domains:
#           return "external_page_blocked"

#         max_external_depth = getattr(settings, "max_external_page_depth", 2)

#         if depth > max_external_depth:
#          return "external_max_depth"

#         if is_schema_or_metadata_url(url):
#             return "schema_or_metadata_blocked"

#         if is_static_asset_url(url):
#             return "static_asset_blocked"

#         if is_useless_page_url(url):
#             return "useless_page_blocked"

#         # Do not block normal HTML pages here just because their URL has no file extension.
#         if should_never_save_as_document(url) and is_document_candidate_url(url):
#             return "blocked_output_type"

#         return None

#     def _document_skip_reason(self, url: str, *, base_url: str) -> str | None:
#         if not url:
#             return "empty_url"

#         if self._is_image_url(url):
#             return "image_url_blocked"

#         if is_schema_or_metadata_url(url):
#             return "schema_or_metadata_blocked"

#         if should_never_save_as_document(url) and not is_discovery_payload_url(url):
#             return "blocked_output_type"

#         if not is_external_download_allowed(url, base_url=base_url):
#             return "external_download_not_allowed"

#         return None

#     def _enqueue_doc(
#         self,
#         *,
#         queue: deque[dict[str, Any]],
#         queued: set[str],
#         url: str,
#         parent_url: str,
#         base_url: str,
#         link_text: str | None,
#         document_label: str | None,
#         depth: int,
#         priority: bool = False,
#         summary: dict[str, Any] | None = None,
#     ) -> None:
#         nurl = normalize_url(url, base_url=parent_url)

#         if not nurl or nurl in queued:
#             return

#         skip_reason = self._document_skip_reason(nurl, base_url=base_url)
#         if skip_reason:
#             if summary is not None:
#                 self._record_link_decision(
#                     summary,
#                     url=nurl,
#                     parent_url=parent_url,
#                     depth=depth,
#                     decision="skip_document",
#                     reason=skip_reason,
#                     link_text=link_text,
#                 )
#             return

#         queued.add(nurl)

#         item = {
#             "url": nurl,
#             "parentUrl": parent_url,
#             "baseUrl": base_url,
#             "linkText": link_text,
#             "documentLabel": document_label,
#             "depth": depth,
#         }

#         if priority:
#             queue.appendleft(item)
#         else:
#             queue.append(item)

#         if summary is not None:
#             self._record_link_decision(
#                 summary,
#                 url=nurl,
#                 parent_url=parent_url,
#                 depth=depth,
#                 decision="queue_document",
#                 reason="document_candidate",
#                 link_text=link_text,
#             )

#     def _enqueue_page(
#         self,
#         *,
#         queue: deque[dict[str, Any]],
#         queued: set[str],
#         url: str,
#         parent_url: str,
#         link_text: str | None,
#         document_label: str | None,
#         depth: int,
#         priority: bool,
#         summary: dict[str, Any],
#     ) -> None:
#         if not url or url in queued:
#             return

#         queued.add(url)

#         item = {
#             "url": url,
#             "depth": depth,
#             "parentUrl": parent_url,
#             "linkText": link_text,
#             "documentLabel": document_label,
#         }

#         if priority:
#             queue.appendleft(item)
#         else:
#             queue.append(item)

#         summary["page_urls_queued"].append(url)
#         self._record_link_decision(
#             summary,
#             url=url,
#             parent_url=parent_url,
#             depth=depth,
#             decision="queue_page",
#             reason="useful_page" if priority else "same_domain_page",
#             link_text=link_text,
#         )

#     def _merge_with_raw_links(
#         self,
#         parsed_link_items: list[Any],
#         html: str,
#         page_url: str,
#     ) -> list[dict[str, Any]]:
#         merged: list[dict[str, Any]] = []
#         seen: set[str] = set()

#         def add(url: str | None, link_text: str | None = None, source: str = "html") -> None:
#             nurl = normalize_url(url, base_url=page_url)

#             if not nurl or nurl in seen:
#                 return

#             if self._is_image_url(nurl):
#                 return

#             seen.add(nurl)
#             merged.append(
#                 {
#                     "url": nurl,
#                     "linkText": link_text or "",
#                     "documentLabel": self._safe_label(link_text or Path(urlparse(nurl).path).name or "link"),
#                     "source": source,
#                 }
#             )

#         for item in parsed_link_items or []:
#             if isinstance(item, dict):
#                 add(
#                     item.get("url"),
#                     item.get("linkText"),
#                     item.get("source") or "parse_html",
#                 )
#             else:
#                 add(str(item), "", "parse_html")

#         for match in self.ATTR_LINK_RE.finditer(html or ""):
#             raw = match.group(1) or match.group(2) or match.group(3)
#             add(raw, "", "raw_attr")

#         for match in self.RAW_HTTP_URL_RE.finditer(html or ""):
#             raw_url = match.group(0).rstrip(".,;")
#             lower = unquote(raw_url.lower())
#             if (
#                 any(keyword in lower for keyword in self.DOCUMENT_HOLDER_KEYWORDS)
#                 or self._has_direct_document_extension(lower)
#             ):
#                 add(raw_url, "", "raw_http")

#         return merged

#     def _should_also_visit_doc_like_page(
#         self,
#         url: str,
#         *,
#         base_url: str,
#         next_depth: int,
#         max_depth: int,
#         visited_pages: set[str],
#         queued_pages: set[str],
#     ) -> bool:
#         if next_depth > max_depth:
#             return False

#         if url in visited_pages or url in queued_pages:
#             return False

#         if not same_domain(url, base_url):
#             return False

#         if self._is_image_url(url):
#             return False

#         if self._has_direct_document_extension(url):
#             return False

#         if is_schema_or_metadata_url(url) or is_static_asset_url(url) or is_useless_page_url(url):
#             return False

#         return True

#     def _is_useful_page_candidate(self, url: str, link_text: str | None = None) -> bool:
#         text = unquote(f"{url} {link_text or ''}".lower())

#         if self._is_image_url(text):
#             return False

#         return any(keyword in text for keyword in self.DOCUMENT_HOLDER_KEYWORDS)

#     def _has_direct_document_extension(self, url: str) -> bool:
#         ext = Path(urlparse(url).path).suffix.lower().lstrip(".")

#         if not ext:
#             return False

#         if ext in self.IMAGE_EXTENSIONS:
#             return False

#         return ext in set(settings.allowed_file_types_list)

#     def _is_image_url(self, url: str | None) -> bool:
#         if not url:
#             return False

#         path = urlparse(str(url).lower()).path
#         ext = Path(path).suffix.lower().lstrip(".")

#         return ext in self.IMAGE_EXTENSIONS

#     def _is_image_file_type(self, file_type: Any) -> bool:
#         if not file_type:
#             return False

#         return str(file_type).lower().lstrip(".") in self.IMAGE_EXTENSIONS

#     def _is_image_content_type(self, content_type: Any) -> bool:
#         if not content_type:
#             return False

#         ct = str(content_type).lower().split(";")[0].strip()

#         return ct.startswith("image/") or ct in self.IMAGE_CONTENT_TYPES

#     def _safe_label(self, text: str | None) -> str:
#         text = unquote(text or "").strip().lower() or "document"
#         text = re.sub(r"[^a-z0-9]+", "_", text)
#         text = re.sub(r"_+", "_", text).strip("_")

#         return text or "document"

#     def _record_link_decision(
#         self,
#         summary: dict[str, Any],
#         *,
#         url: str,
#         parent_url: str,
#         depth: int,
#         decision: str,
#         reason: str,
#         link_text: str | None,
#     ) -> None:
#         summary["link_decisions_total"] += 1

#         if len(summary["link_decisions_sample"]) >= self.MAX_LINK_DECISIONS_IN_SUMMARY:
#             summary["link_decisions_truncated"] = True
#             return

#         summary["link_decisions_sample"].append(
#             {
#                 "url": url,
#                 "parentUrl": parent_url,
#                 "depth": depth,
#                 "decision": decision,
#                 "reason": reason,
#                 "linkText": link_text,
#             }
#         )

#     async def _get_page_with_retries(
#         self,
#         client: httpx.AsyncClient,
#         url: str,
#     ) -> httpx.Response | None:
#         last: httpx.Response | None = None
#         retry_count = max(1, int(settings.http_retry_count))

#         for attempt in range(1, retry_count + 1):
#             try:
#                 response = await client.get(url)
#                 last = response

#                 if response.status_code == 429:
#                     wait = self._retry_after_seconds(response, attempt)
#                     logger.warning(
#                         "429 page rate limit url=%s attempt=%s wait=%ss",
#                         url,
#                         attempt,
#                         wait,
#                     )
#                     await asyncio.sleep(wait)
#                     continue

#                 if response.status_code in {500, 502, 503, 504}:
#                     await asyncio.sleep(
#                         min(
#                             settings.http_retry_backoff_seconds * attempt,
#                             self.MAX_RETRY_WAIT_SECONDS,
#                         )
#                     )
#                     continue

#                 return response

#             except httpx.HTTPError as exc:
#                 logger.warning(
#                     "Page request failed attempt=%s url=%s error=%s",
#                     attempt,
#                     url,
#                     exc,
#                 )
#                 await asyncio.sleep(
#                     min(
#                         settings.http_retry_backoff_seconds * attempt,
#                         self.MAX_RETRY_WAIT_SECONDS,
#                     )
#                 )

#         return last

#     @staticmethod
#     def _retry_after_seconds(response: httpx.Response, attempt: int) -> float:
#         retry_after = response.headers.get("retry-after")
#         max_wait = WebsiteCrawlerAgent.MAX_RETRY_WAIT_SECONDS

#         if retry_after:
#             try:
#                 return min(float(retry_after), max_wait)
#             except ValueError:
#                 pass

#         return min(
#             settings.rate_limit_sleep_seconds + settings.http_retry_backoff_seconds * attempt,
#             max_wait,
#         )

#     @staticmethod
#     def _json_safe(value: Any) -> Any:
#         if value is None or isinstance(value, (str, int, float, bool)):
#             return value

#         if is_dataclass(value):
#             return WebsiteCrawlerAgent._json_safe(asdict(value))

#         if isinstance(value, Path):
#             return str(value).replace("\\", "/")

#         if isinstance(value, bytes):
#             return value.decode("utf-8", errors="ignore")

#         if isinstance(value, dict):
#             return {
#                 str(k): WebsiteCrawlerAgent._json_safe(v)
#                 for k, v in value.items()
#             }

#         if isinstance(value, (list, tuple)):
#             return [WebsiteCrawlerAgent._json_safe(v) for v in value]

#         if isinstance(value, set):
#             return [
#                 WebsiteCrawlerAgent._json_safe(v)
#                 for v in sorted(value, key=str)
#             ]

#         return str(value)

#     @staticmethod
#     def _page_headers() -> dict[str, str]:
#         return {
#             "User-Agent": (
#                 "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
#                 "AppleWebKit/537.36 (KHTML, like Gecko) "
#                 "Chrome/124.0 Safari/537.36"
#             ),
#             "Accept": (
#                 "text/html,application/xhtml+xml,application/xml;q=0.9,"
#                 "application/pdf,application/msword,"
#                 "application/vnd.openxmlformats-officedocument.wordprocessingml.document,"
#                 "application/vnd.ms-excel,"
#                 "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,"
#                 "application/zip,*/*;q=0.8"
#             ),
#             "Accept-Language": "en-GB,en;q=0.9",
#             "Connection": "keep-alive",
#         }



# from __future__ import annotations

# import asyncio
# import json
# import re
# import uuid
# from collections import deque
# from dataclasses import asdict, is_dataclass
# from datetime import datetime, timezone
# from pathlib import Path
# from typing import Any
# from urllib.parse import unquote, urlparse

# import httpx

# from app.agents.download_content_agent import DownloadContentAgent
# from app.core.config import settings
# from app.services.mongo_service import mongo_service
# from app.utils.content_cleaner import parse_html
# from app.utils.log import setup_logger
# from app.utils.enterprise_logger import send_enterprise_log_async, now_ms
# from app.utils.url_utils import (
#     is_discovery_payload_url,
#     is_document_candidate_url,
#     is_external_download_allowed,
#     is_probably_html,
#     is_schema_or_metadata_url,
#     is_static_asset_url,
#     is_useless_page_url,
#     normalize_url,
#     same_domain,
#     should_follow_page_url,
#     should_never_save_as_document,
# )

# logger = setup_logger(__name__)


# class WebsiteCrawlerAgent:
#     """
#     Generic Website File Collector.

  
#     """

#     MAX_RETRY_WAIT_SECONDS = 10.0
#     MAX_DEPTH_HARD_LIMIT = 5
#     MAX_LINK_DECISIONS_IN_SUMMARY = 1200

#     IMAGE_EXTENSIONS = {
#         "png",
#         "jpg",
#         "jpeg",
#         "gif",
#         "svg",
#         "webp",
#         "bmp",
#         "tif",
#         "tiff",
#         "ico",
#         "heic",
#         "heif",
#         "avif",
#     }

#     IMAGE_CONTENT_TYPES = {
#         "image/png",
#         "image/jpeg",
#         "image/jpg",
#         "image/gif",
#         "image/svg+xml",
#         "image/webp",
#         "image/bmp",
#         "image/tiff",
#         "image/x-icon",
#         "image/vnd.microsoft.icon",
#         "image/heic",
#         "image/heif",
#         "image/avif",
#     }

#     DOCUMENT_HOLDER_KEYWORDS = {
#         "download",
#         "downloads",
#         "attachment",
#         "attachments",
#         "document",
#         "documents",
#         "file",
#         "files",
#         "resource",
#         "resources",
#         "pack",
#         "folder",
#         "library",
#         "media",
#         "open",
#     }

#     ATTR_LINK_RE = re.compile(
#         r"""(?ix)
#         \b(?:href|src|data-url|data-href|data-download-url|data-file-url|data-document-url|data-attachment-url)
#         \s*=\s*
#         (?:
#             "([^"]+)" |
#             '([^']+)' |
#             ([^\s"'<>]+)
#         )
#         """
#     )

#     RAW_HTTP_URL_RE = re.compile(
#         r"""(?i)\bhttps?://[^\s"'<>\\)]+"""
#     )

#     def __init__(self) -> None:
#         self.downloader = DownloadContentAgent()

#     async def run(
#         self,
#         website_url: str | None = None,
#         *,
#         process_id: str | None = None,
#         base_url: str | None = None,
#         created_by: str | None = None,
#         max_pages: int | None = None,
#         max_depth: int | None = None,
#         max_downloads: int | None = None,
#         crawl_mode: str | None = None,
#     ) -> dict[str, Any]:
#         start_url = normalize_url(base_url or website_url)

#         if not start_url:
#             raise ValueError("Invalid baseUrl/website_url")

#         process_id = process_id or f"PROC-{uuid.uuid4().hex[:10].upper()}"
#         run_id = f"RUN-{uuid.uuid4().hex[:10].upper()}"

#         max_pages = int(max_pages or settings.max_total_pages)
#         max_depth = int(max_depth if max_depth is not None else settings.max_page_depth)
#         max_depth = max(0, min(max_depth, self.MAX_DEPTH_HARD_LIMIT))
#         max_downloads = int(max_downloads or settings.max_download_files)

#         output_dir = Path(settings.output_documents_dir) / run_id
#         output_dir.mkdir(parents=True, exist_ok=True)

#         request_payload = {
#             "processId": process_id,
#             "runId": run_id,
#             "baseUrl": start_url,
#             "maxPages": max_pages,
#             "maxDepth": max_depth,
#             "maxDownloads": max_downloads,
#             "createdBy": created_by,
#             "crawlMode": crawl_mode,
#         }

#         await mongo_service.create_run(
#             process_id=process_id,
#             run_id=run_id,
#             base_url=start_url,
#             request_payload=request_payload,
#             created_by=created_by,
#         )

#         summary: dict[str, Any] = {
#             "processId": process_id,
#             "runId": run_id,
#             "crawl_id": run_id,
#             "baseUrl": start_url,
#             "start_url": start_url,
#             "maxDepth": max_depth,
#             "maxPages": max_pages,
#             "maxDownloads": max_downloads,
#             "pages_visited": 0,
#             "links_found": 0,
#             "unique_links_found": 0,
#             "page_urls_visited": [],
#             "page_urls_queued": [start_url],
#             "page_urls_skipped": [],
#             "candidate_documents_checked": [],
#             "documents_found": 0,
#             "documents_downloaded": 0,
#             "documents_skipped": 0,
#             "documents_rejected": 0,
#             "zip_files_extracted": 0,
#             "documents_extracted_from_zip": 0,
#             "document_files_saved_total": 0,
#             "discovery_payloads_processed": 0,
#             "discovered_document_urls_from_payloads": 0,
#             "mongo_records_inserted_estimate": 0,
#             "files_saved": [],
#             "skipped_urls": [],
#             "rejected_urls": [],
#             "errors": [],
#             "link_decisions_sample": [],
#             "link_decisions_total": 0,
#             "link_decisions_truncated": False,
#             "output_folder": str(output_dir).replace("\\", "/"),
#             "log_file": settings.log_file,
#         }

#         logger.info(
#             "Generic crawl started: process_id=%s run_id=%s baseUrl=%s maxDepth=%s maxPages=%s",
#             process_id,
#             run_id,
#             start_url,
#             max_depth,
#             max_pages,
#         )

#         run_start_ms = now_ms()

#         await send_enterprise_log_async(
#             message="Website file collection started.",
#             event_type="run_started",
#             source_module="website_crawler_agent.run",
#             is_success=True,
#             payload={
#                 "processId": process_id,
#                 "runId": run_id,
#                 "baseUrl": start_url,
#                 "maxDepth": max_depth,
#                 "maxPages": max_pages,
#                 "maxDownloads": max_downloads,
#                 "crawlMode": crawl_mode,
#             },
#             correlation_id=run_id,
#         )

#         page_queue: deque[dict[str, Any]] = deque(
#             [
#                 {
#                     "url": start_url,
#                     "depth": 0,
#                     "parentUrl": None,
#                     "linkText": "base",
#                     "documentLabel": "base",
#                 }
#             ]
#         )

#         queued_pages: set[str] = {start_url}
#         visited_pages: set[str] = set()
#         seen_links: set[str] = set()

#         document_queue: deque[dict[str, Any]] = deque()
#         queued_documents: set[str] = set()

#         async with httpx.AsyncClient(
#             timeout=settings.request_timeout_seconds,
#             follow_redirects=True,
#             headers=self._page_headers(),
#             verify=False,
#         ) as client:
#             while (
#                 page_queue
#                 and summary["pages_visited"] < max_pages
#                 and summary["document_files_saved_total"] < max_downloads
#             ):
#                 page_item = page_queue.popleft()
#                 page_url = page_item["url"]
#                 depth = int(page_item.get("depth", 0))

#                 if page_url in visited_pages:
#                     continue

#                 skip_reason = self._page_skip_reason(
#                     page_url,
#                     base_url=start_url,
#                     depth=depth,
#                     max_depth=max_depth,
#                     is_start=(page_url == start_url),
#                 )

#                 if skip_reason:
#                     summary["page_urls_skipped"].append(
#                         {
#                             "url": page_url,
#                             "reason": skip_reason,
#                             "depth": depth,
#                         }
#                     )
#                     continue

#                 await asyncio.sleep(settings.crawl_delay_seconds)

#                 response = await self._get_page_with_retries(client, page_url)
#                 visited_pages.add(page_url)

#                 if response is None:
#                     summary["page_urls_skipped"].append(
#                         {
#                             "url": page_url,
#                             "reason": "request_failed",
#                             "depth": depth,
#                         }
#                     )
#                     continue

#                 if response.status_code >= 400:
#                     summary["page_urls_skipped"].append(
#                         {
#                             "url": page_url,
#                             "reason": f"http_{response.status_code}",
#                             "depth": depth,
#                         }
#                     )
#                     continue

#                 content_type = response.headers.get("content-type", "")
#                 content = response.content or b""

#                 if self._is_image_content_type(content_type):
#                     summary["page_urls_skipped"].append(
#                         {
#                             "url": page_url,
#                             "reason": "image_content_blocked",
#                             "depth": depth,
#                         }
#                     )
#                     continue

#                 if not is_probably_html(content_type, content):
#                     self._enqueue_doc(
#                         queue=document_queue,
#                         queued=queued_documents,
#                         url=str(response.url),
#                         parent_url=page_item.get("parentUrl") or start_url,
#                         base_url=start_url,
#                         link_text=page_item.get("linkText") or "download",
#                         document_label=page_item.get("documentLabel") or "download",
#                         depth=depth,
#                         priority=True,
#                         summary=summary,
#                     )

#                     await self._drain_document_queue(
#                         client=client,
#                         document_queue=document_queue,
#                         queued_documents=queued_documents,
#                         process_id=process_id,
#                         run_id=run_id,
#                         base_url=start_url,
#                         summary=summary,
#                         max_downloads=max_downloads,
#                         created_by=created_by,
#                     )
#                     continue

#                 try:
#                     clean_text, parsed_link_items = parse_html(response.text, str(response.url))
#                     link_items = self._merge_with_raw_links(
#                         parsed_link_items,
#                         response.text,
#                         str(response.url),
#                     )
#                 except Exception as exc:
#                     logger.exception("HTML parse failed but crawl will continue: url=%s", page_url)
#                     summary["page_urls_skipped"].append(
#                         {
#                             "url": page_url,
#                             "reason": f"html_parse_error:{exc}",
#                             "depth": depth,
#                         }
#                     )
#                     continue

#                 summary["pages_visited"] += 1
#                 summary["page_urls_visited"].append(page_url)
#                 summary["links_found"] += len(link_items)

#                 logger.info(
#                     "Visited page: %s links=%s depth=%s",
#                     page_url,
#                     len(link_items),
#                     depth,
#                 )

#                 await send_enterprise_log_async(
#                     message="Page visited.",
#                     event_type="page_visited",
#                     source_module="website_crawler_agent.run",
#                     is_success=True,
#                     payload={
#                         "processId": process_id,
#                         "runId": run_id,
#                         "pageUrl": page_url,
#                         "depth": depth,
#                         "linksFound": len(link_items),
#                     },
#                     correlation_id=run_id,
#                 )

#                 for item in link_items:
#                     link_url = item.get("url") if isinstance(item, dict) else str(item)
#                     if link_url:
#                         seen_links.add(link_url)

#                 summary["unique_links_found"] = len(seen_links)

#                 if settings.save_page_content_to_output:
#                     page_name = f'PAGE_{summary["pages_visited"]:03d}.txt'
#                     (output_dir / page_name).write_text(
#                         clean_text,
#                         encoding="utf-8",
#                         errors="ignore",
#                     )

#                 # Pass 1: document/download candidates first.
#                 for item in link_items:
#                     self._handle_discovered_link(
#                         item=item,
#                         page_url=page_url,
#                         start_url=start_url,
#                         depth=depth,
#                         max_depth=max_depth,
#                         document_queue=document_queue,
#                         queued_documents=queued_documents,
#                         page_queue=page_queue,
#                         queued_pages=queued_pages,
#                         visited_pages=visited_pages,
#                         summary=summary,
#                         document_pass=True,
#                     )

#                 await self._drain_document_queue(
#                     client=client,
#                     document_queue=document_queue,
#                     queued_documents=queued_documents,
#                     process_id=process_id,
#                     run_id=run_id,
#                     base_url=start_url,
#                     summary=summary,
#                     max_downloads=max_downloads,
#                     created_by=created_by,
#                 )

#                 # Pass 2: useful same-domain pages.
#                 for item in link_items:
#                     self._handle_discovered_link(
#                         item=item,
#                         page_url=page_url,
#                         start_url=start_url,
#                         depth=depth,
#                         max_depth=max_depth,
#                         document_queue=document_queue,
#                         queued_documents=queued_documents,
#                         page_queue=page_queue,
#                         queued_pages=queued_pages,
#                         visited_pages=visited_pages,
#                         summary=summary,
#                         document_pass=False,
#                     )

#             await self._drain_document_queue(
#                 client=client,
#                 document_queue=document_queue,
#                 queued_documents=queued_documents,
#                 process_id=process_id,
#                 run_id=run_id,
#                 base_url=start_url,
#                 summary=summary,
#                 max_downloads=max_downloads,
#                 created_by=created_by,
#             )

#         summary["no_files_saved"] = len(summary["files_saved"]) == 0
#         summary["completed_at"] = datetime.now(timezone.utc).isoformat()
#         summary = self._json_safe(summary)

#         if settings.save_crawl_summary_json:
#             (output_dir / "crawl_summary.json").write_text(
#                 json.dumps(summary, indent=2, ensure_ascii=False),
#                 encoding="utf-8",
#             )

#         final_status = "completed"
#         final_message = "Website file collection completed."

#         await mongo_service.update_run(
#             run_id=run_id,
#             status=final_status,
#             summary=summary,
#             message=final_message,
#             modified_by=created_by,
#         )

#         await send_enterprise_log_async(
#             message="Website file collection completed.",
#             event_type="run_completed",
#             source_module="website_crawler_agent.run",
#             is_success=True,
#             duration_ms=max(0, now_ms() - run_start_ms),
#             payload={
#                 "processId": process_id,
#                 "runId": run_id,
#                 "baseUrl": start_url,
#                 "pagesVisited": summary["pages_visited"],
#                 "documentsDownloaded": summary["documents_downloaded"],
#                 "documentFilesSavedTotal": summary["document_files_saved_total"],
#                 "documentsSkipped": summary["documents_skipped"],
#                 "documentsRejected": summary["documents_rejected"],
#                 "zipFilesExtracted": summary["zip_files_extracted"],
#                 "documentsExtractedFromZip": summary["documents_extracted_from_zip"],
#             },
#             correlation_id=run_id,
#         )

#         logger.info(
#             "Generic crawl completed: process_id=%s run_id=%s pages=%s saved=%s skipped=%s rejected=%s",
#             process_id,
#             run_id,
#             summary["pages_visited"],
#             summary["document_files_saved_total"],
#             summary["documents_skipped"],
#             summary["documents_rejected"],
#         )

#         return {
#             "status": "success",
#             "processId": process_id,
#             "runId": run_id,
#             "crawl_id": run_id,
#             "message": final_message,
#             "summary": summary,
#         }

#     def _handle_discovered_link(
#         self,
#         *,
#         item: dict[str, Any] | str,
#         page_url: str,
#         start_url: str,
#         depth: int,
#         max_depth: int,
#         document_queue: deque[dict[str, Any]],
#         queued_documents: set[str],
#         page_queue: deque[dict[str, Any]],
#         queued_pages: set[str],
#         visited_pages: set[str],
#         summary: dict[str, Any],
#         document_pass: bool,
#     ) -> None:
#         link_url = item.get("url") if isinstance(item, dict) else str(item)
#         link_text = item.get("linkText") if isinstance(item, dict) else None
#         document_label = item.get("documentLabel") if isinstance(item, dict) else None

#         nlink = normalize_url(link_url, base_url=page_url)

#         if not nlink:
#             return

#         next_depth = depth + 1

#         if self._is_image_url(nlink):
#             self._record_link_decision(
#                 summary,
#                 url=nlink,
#                 parent_url=page_url,
#                 depth=next_depth,
#                 decision="skip",
#                 reason="image_url_blocked",
#                 link_text=link_text,
#             )
#             return

#         if next_depth > max_depth:
#             self._record_link_decision(
#                 summary,
#                 url=nlink,
#                 parent_url=page_url,
#                 depth=next_depth,
#                 decision="skip",
#                 reason="max_depth",
#                 link_text=link_text,
#             )
#             return

#         is_doc_like = is_document_candidate_url(nlink)
#         is_discovery = bool(
#             getattr(settings, "process_ocds_discovery_payload", False)
#             and is_discovery_payload_url(nlink)
#         )

#         if document_pass:
#             if is_discovery:
#                 self._enqueue_doc(
#                     queue=document_queue,
#                     queued=queued_documents,
#                     url=nlink,
#                     parent_url=page_url,
#                     base_url=start_url,
#                     link_text=link_text,
#                     document_label=document_label,
#                     depth=next_depth,
#                     priority=False,
#                     summary=summary,
#                 )
#                 return

#             if is_doc_like:
#                 skip_reason = self._document_skip_reason(nlink, base_url=start_url)
#                 if skip_reason:
#                     self._record_link_decision(
#                         summary,
#                         url=nlink,
#                         parent_url=page_url,
#                         depth=next_depth,
#                         decision="skip_document",
#                         reason=skip_reason,
#                         link_text=link_text,
#                     )
#                     return

#                 self._enqueue_doc(
#                     queue=document_queue,
#                     queued=queued_documents,
#                     url=nlink,
#                     parent_url=page_url,
#                     base_url=start_url,
#                     link_text=link_text,
#                     document_label=document_label,
#                     depth=next_depth,
#                     priority=True,
#                     summary=summary,
#                 )

#                 # Some same-domain "download/document" URLs are actually HTML holder pages.
#                 # So we also crawl them as pages when they have no direct file extension.
#                 if self._should_also_visit_doc_like_page(
#                     nlink,
#                     base_url=start_url,
#                     next_depth=next_depth,
#                     max_depth=max_depth,
#                     visited_pages=visited_pages,
#                     queued_pages=queued_pages,
#                 ):
#                     self._enqueue_page(
#                         queue=page_queue,
#                         queued=queued_pages,
#                         url=nlink,
#                         parent_url=page_url,
#                         link_text=link_text,
#                         document_label=document_label,
#                         depth=next_depth,
#                         priority=self._is_useful_page_candidate(nlink, link_text),
#                         summary=summary,
#                     )
#                 return

#             return

#         # Page pass.
#         if is_doc_like or is_discovery:
#             return

#         if nlink in visited_pages or nlink in queued_pages:
#             return

#         if not should_follow_page_url(
#             nlink,
#             base_url=start_url,
#             max_depth=max_depth,
#             next_depth=next_depth,
#             block_search_pages=settings.block_generic_search_pages,
#         ):
#             self._record_link_decision(
#                 summary,
#                 url=nlink,
#                 parent_url=page_url,
#                 depth=next_depth,
#                 decision="skip_page",
#                 reason="should_follow_page_url_false",
#                 link_text=link_text,
#             )
#             return

#         self._enqueue_page(
#             queue=page_queue,
#             queued=queued_pages,
#             url=nlink,
#             parent_url=page_url,
#             link_text=link_text,
#             document_label=document_label,
#             depth=next_depth,
#             priority=self._is_useful_page_candidate(nlink, link_text),
#             summary=summary,
#         )

#     async def _drain_document_queue(
#         self,
#         *,
#         client: httpx.AsyncClient,
#         document_queue: deque[dict[str, Any]],
#         queued_documents: set[str],
#         process_id: str,
#         run_id: str,
#         base_url: str,
#         summary: dict[str, Any],
#         max_downloads: int,
#         created_by: str | None,
#     ) -> None:
#         while (
#             document_queue
#             and summary["documents_found"] < settings.max_download_candidates
#             and summary["document_files_saved_total"] < max_downloads
#         ):
#             doc_item = document_queue.popleft()

#             doc_url = doc_item["url"]
#             parent_url = doc_item["parentUrl"]
#             depth = int(doc_item.get("depth", 1))

#             skip_reason = self._document_skip_reason(doc_url, base_url=base_url)

#             if skip_reason:
#                 summary["documents_skipped"] += 1
#                 summary["skipped_urls"].append(
#                     {
#                         "url": doc_url,
#                         "reason": skip_reason,
#                         "parentUrl": parent_url,
#                         "depth": depth,
#                     }
#                 )
#                 continue

#             summary["documents_found"] += 1
#             summary["candidate_documents_checked"].append(
#                 {
#                     "url": doc_url,
#                     "parentUrl": parent_url,
#                     "depth": depth,
#                     "linkText": doc_item.get("linkText"),
#                     "documentLabel": doc_item.get("documentLabel"),
#                 }
#             )

#             try:
#                 result = await self.downloader.process_candidate_url(
#                     client=client,
#                     process_id=process_id,
#                     run_id=run_id,
#                     base_url=base_url,
#                     parent_url=parent_url,
#                     child_url=doc_url,
#                     url=doc_url,
#                     link_text=doc_item.get("linkText"),
#                     document_label=doc_item.get("documentLabel"),
#                     depth=depth,
#                     created_by=created_by,
#                     source_page_url=parent_url,
#                     notice_id=None,
#                     notice_text="",
#                 )

#             except Exception as exc:
#                 logger.exception("Document processing failed but crawl will continue: url=%s", doc_url)
#                 summary["errors"].append(
#                     {
#                         "url": doc_url,
#                         "error": f"document_processing_error:{exc}",
#                         "parentUrl": parent_url,
#                         "depth": depth,
#                     }
#                 )
#                 continue

#             result = self._json_safe(result)
#             status = result.get("status")

#             if status == "discovery_payload_processed":
#                 summary["discovery_payloads_processed"] += 1

#                 discovered = result.get("discovered_urls", []) or []
#                 summary["discovered_document_urls_from_payloads"] += len(discovered)

#                 for discovered_url in discovered:
#                     if self._is_image_url(str(discovered_url)):
#                         continue

#                     self._enqueue_doc(
#                         queue=document_queue,
#                         queued=queued_documents,
#                         url=discovered_url,
#                         parent_url=doc_url,
#                         base_url=base_url,
#                         link_text="discovered document",
#                         document_label="discovered_document",
#                         depth=depth + 1,
#                         priority=True,
#                         summary=summary,
#                     )

#             elif status == "downloaded":
#                 # Extra safety: if downloader returns image file type, do not count/save it in summary.
#                 if self._is_image_file_type(result.get("file_type")) or self._is_image_content_type(result.get("content_type")):
#                     summary["documents_skipped"] += 1
#                     summary["skipped_urls"].append(
#                         {
#                             "url": result.get("url") or doc_url,
#                             "reason": "image_download_blocked",
#                             "parentUrl": parent_url,
#                             "depth": depth,
#                         }
#                     )
#                     continue

#                 summary["documents_downloaded"] += 1

#                 extracted_files = result.get("extracted_files") or []
#                 extracted_ok = [
#                     item
#                     for item in extracted_files
#                     if item.get("status") == "extracted"
#                     and not self._is_image_file_type(item.get("file_type"))
#                     and not self._is_image_url(str(item.get("filename") or ""))
#                 ]

#                 if result.get("file_type") == "zip":
#                     if result.get("unzipped"):
#                         summary["zip_files_extracted"] += 1

#                     summary["documents_extracted_from_zip"] += len(extracted_ok)

#                 summary["document_files_saved_total"] += 1 + len(extracted_ok)
#                 summary["mongo_records_inserted_estimate"] += 1 + len(extracted_ok)

#                 if extracted_files and len(extracted_ok) != len(extracted_files):
#                     result["extracted_files"] = extracted_ok
#                     result["image_extracted_files_removed_from_summary"] = True

#                 summary["files_saved"].append(result)

#             elif status == "rejected":
#                 summary["documents_rejected"] += 1
#                 summary["rejected_urls"].append(
#                     {
#                         "url": result.get("url"),
#                         "reason": result.get("reason"),
#                         "parentUrl": parent_url,
#                         "depth": depth,
#                     }
#                 )

#             else:
#                 summary["documents_skipped"] += 1
#                 summary["skipped_urls"].append(
#                     {
#                         "url": result.get("url"),
#                         "reason": result.get("reason"),
#                         "parentUrl": parent_url,
#                         "depth": depth,
#                     }
#                 )

#     def _page_skip_reason(
#         self,
#         url: str,
#         *,
#         base_url: str,
#         depth: int,
#         max_depth: int,
#         is_start: bool,
#     ) -> str | None:
#         if is_start:
#             return None

#         if depth > max_depth:
#             return "max_depth"

#         if self._is_image_url(url):
#             return "image_url_blocked"

#         if not same_domain(url, base_url):
#             if not settings.follow_external_domains:
#                 return "external_page_blocked"

#             max_external_depth = getattr(settings, "max_external_page_depth", 2)
#             if depth > max_external_depth:
#                 return "external_max_depth"

#         if is_schema_or_metadata_url(url):
#             return "schema_or_metadata_blocked"

#         if is_static_asset_url(url):
#             return "static_asset_blocked"

#         if is_useless_page_url(url):
#             return "useless_page_blocked"

#         # Do not block normal HTML pages here just because their URL has no file extension.
#         if should_never_save_as_document(url) and is_document_candidate_url(url):
#             return "blocked_output_type"

#         return None

#     def _document_skip_reason(self, url: str, *, base_url: str) -> str | None:
#         if not url:
#             return "empty_url"

#         if self._is_image_url(url):
#             return "image_url_blocked"

#         if is_schema_or_metadata_url(url):
#             return "schema_or_metadata_blocked"

#         if should_never_save_as_document(url) and not is_discovery_payload_url(url):
#             return "blocked_output_type"

#         if not is_external_download_allowed(url, base_url=base_url):
#             return "external_download_not_allowed"

#         return None

#     def _enqueue_doc(
#         self,
#         *,
#         queue: deque[dict[str, Any]],
#         queued: set[str],
#         url: str,
#         parent_url: str,
#         base_url: str,
#         link_text: str | None,
#         document_label: str | None,
#         depth: int,
#         priority: bool = False,
#         summary: dict[str, Any] | None = None,
#     ) -> None:
#         nurl = normalize_url(url, base_url=parent_url)

#         if not nurl or nurl in queued:
#             return

#         skip_reason = self._document_skip_reason(nurl, base_url=base_url)
#         if skip_reason:
#             if summary is not None:
#                 self._record_link_decision(
#                     summary,
#                     url=nurl,
#                     parent_url=parent_url,
#                     depth=depth,
#                     decision="skip_document",
#                     reason=skip_reason,
#                     link_text=link_text,
#                 )
#             return

#         queued.add(nurl)

#         item = {
#             "url": nurl,
#             "parentUrl": parent_url,
#             "baseUrl": base_url,
#             "linkText": link_text,
#             "documentLabel": document_label,
#             "depth": depth,
#         }

#         if priority:
#             queue.appendleft(item)
#         else:
#             queue.append(item)

#         if summary is not None:
#             self._record_link_decision(
#                 summary,
#                 url=nurl,
#                 parent_url=parent_url,
#                 depth=depth,
#                 decision="queue_document",
#                 reason="document_candidate",
#                 link_text=link_text,
#             )

#     def _enqueue_page(
#         self,
#         *,
#         queue: deque[dict[str, Any]],
#         queued: set[str],
#         url: str,
#         parent_url: str,
#         link_text: str | None,
#         document_label: str | None,
#         depth: int,
#         priority: bool,
#         summary: dict[str, Any],
#     ) -> None:
#         if not url or url in queued:
#             return

#         queued.add(url)

#         item = {
#             "url": url,
#             "depth": depth,
#             "parentUrl": parent_url,
#             "linkText": link_text,
#             "documentLabel": document_label,
#         }

#         if priority:
#             queue.appendleft(item)
#         else:
#             queue.append(item)

#         summary["page_urls_queued"].append(url)
#         self._record_link_decision(
#             summary,
#             url=url,
#             parent_url=parent_url,
#             depth=depth,
#             decision="queue_page",
#             reason="useful_page" if priority else "same_domain_page",
#             link_text=link_text,
#         )

#     def _merge_with_raw_links(
#         self,
#         parsed_link_items: list[Any],
#         html: str,
#         page_url: str,
#     ) -> list[dict[str, Any]]:
#         merged: list[dict[str, Any]] = []
#         seen: set[str] = set()

#         def add(url: str | None, link_text: str | None = None, source: str = "html") -> None:
#             nurl = normalize_url(url, base_url=page_url)

#             if not nurl or nurl in seen:
#                 return

#             if self._is_image_url(nurl):
#                 return

#             seen.add(nurl)
#             merged.append(
#                 {
#                     "url": nurl,
#                     "linkText": link_text or "",
#                     "documentLabel": self._safe_label(link_text or Path(urlparse(nurl).path).name or "link"),
#                     "source": source,
#                 }
#             )

#         for item in parsed_link_items or []:
#             if isinstance(item, dict):
#                 add(
#                     item.get("url"),
#                     item.get("linkText"),
#                     item.get("source") or "parse_html",
#                 )
#             else:
#                 add(str(item), "", "parse_html")

#         for match in self.ATTR_LINK_RE.finditer(html or ""):
#             raw = match.group(1) or match.group(2) or match.group(3)
#             add(raw, "", "raw_attr")

#         for match in self.RAW_HTTP_URL_RE.finditer(html or ""):
#             raw_url = match.group(0).rstrip(".,;")
#             lower = unquote(raw_url.lower())
#             if (
#                 any(keyword in lower for keyword in self.DOCUMENT_HOLDER_KEYWORDS)
#                 or self._has_direct_document_extension(lower)
#             ):
#                 add(raw_url, "", "raw_http")

#         return merged

#     def _should_also_visit_doc_like_page(
#         self,
#         url: str,
#         *,
#         base_url: str,
#         next_depth: int,
#         max_depth: int,
#         visited_pages: set[str],
#         queued_pages: set[str],
#     ) -> bool:
#         if next_depth > max_depth:
#             return False

#         if url in visited_pages or url in queued_pages:
#             return False

#         if not same_domain(url, base_url):
#             return False

#         if self._is_image_url(url):
#             return False

#         if self._has_direct_document_extension(url):
#             return False

#         if is_schema_or_metadata_url(url) or is_static_asset_url(url) or is_useless_page_url(url):
#             return False

#         return True

#     def _is_useful_page_candidate(self, url: str, link_text: str | None = None) -> bool:
#         text = unquote(f"{url} {link_text or ''}".lower())

#         if self._is_image_url(text):
#             return False

#         return any(keyword in text for keyword in self.DOCUMENT_HOLDER_KEYWORDS)

#     def _has_direct_document_extension(self, url: str) -> bool:
#         ext = Path(urlparse(url).path).suffix.lower().lstrip(".")

#         if not ext:
#             return False

#         if ext in self.IMAGE_EXTENSIONS:
#             return False

#         return ext in set(settings.allowed_file_types_list)

#     def _is_image_url(self, url: str | None) -> bool:
#         if not url:
#             return False

#         path = urlparse(str(url).lower()).path
#         ext = Path(path).suffix.lower().lstrip(".")

#         return ext in self.IMAGE_EXTENSIONS

#     def _is_image_file_type(self, file_type: Any) -> bool:
#         if not file_type:
#             return False

#         return str(file_type).lower().lstrip(".") in self.IMAGE_EXTENSIONS

#     def _is_image_content_type(self, content_type: Any) -> bool:
#         if not content_type:
#             return False

#         ct = str(content_type).lower().split(";")[0].strip()

#         return ct.startswith("image/") or ct in self.IMAGE_CONTENT_TYPES

#     def _safe_label(self, text: str | None) -> str:
#         text = unquote(text or "").strip().lower() or "document"
#         text = re.sub(r"[^a-z0-9]+", "_", text)
#         text = re.sub(r"_+", "_", text).strip("_")

#         return text or "document"

#     def _record_link_decision(
#         self,
#         summary: dict[str, Any],
#         *,
#         url: str,
#         parent_url: str,
#         depth: int,
#         decision: str,
#         reason: str,
#         link_text: str | None,
#     ) -> None:
#         summary["link_decisions_total"] += 1

#         if len(summary["link_decisions_sample"]) >= self.MAX_LINK_DECISIONS_IN_SUMMARY:
#             summary["link_decisions_truncated"] = True
#             return

#         summary["link_decisions_sample"].append(
#             {
#                 "url": url,
#                 "parentUrl": parent_url,
#                 "depth": depth,
#                 "decision": decision,
#                 "reason": reason,
#                 "linkText": link_text,
#             }
#         )

#     async def _get_page_with_retries(
#         self,
#         client: httpx.AsyncClient,
#         url: str,
#     ) -> httpx.Response | None:
#         last: httpx.Response | None = None
#         retry_count = max(1, int(settings.http_retry_count))

#         for attempt in range(1, retry_count + 1):
#             try:
#                 response = await client.get(url)
#                 last = response

#                 if response.status_code == 429:
#                     wait = self._retry_after_seconds(response, attempt)
#                     logger.warning(
#                         "429 page rate limit url=%s attempt=%s wait=%ss",
#                         url,
#                         attempt,
#                         wait,
#                     )
#                     await asyncio.sleep(wait)
#                     continue

#                 if response.status_code in {500, 502, 503, 504}:
#                     await asyncio.sleep(
#                         min(
#                             settings.http_retry_backoff_seconds * attempt,
#                             self.MAX_RETRY_WAIT_SECONDS,
#                         )
#                     )
#                     continue

#                 return response

#             except httpx.HTTPError as exc:
#                 logger.warning(
#                     "Page request failed attempt=%s url=%s error=%s",
#                     attempt,
#                     url,
#                     exc,
#                 )
#                 await asyncio.sleep(
#                     min(
#                         settings.http_retry_backoff_seconds * attempt,
#                         self.MAX_RETRY_WAIT_SECONDS,
#                     )
#                 )

#         return last

#     @staticmethod
#     def _retry_after_seconds(response: httpx.Response, attempt: int) -> float:
#         retry_after = response.headers.get("retry-after")
#         max_wait = WebsiteCrawlerAgent.MAX_RETRY_WAIT_SECONDS

#         if retry_after:
#             try:
#                 return min(float(retry_after), max_wait)
#             except ValueError:
#                 pass

#         return min(
#             settings.rate_limit_sleep_seconds + settings.http_retry_backoff_seconds * attempt,
#             max_wait,
#         )

#     @staticmethod
#     def _json_safe(value: Any) -> Any:
#         if value is None or isinstance(value, (str, int, float, bool)):
#             return value

#         if is_dataclass(value):
#             return WebsiteCrawlerAgent._json_safe(asdict(value))

#         if isinstance(value, Path):
#             return str(value).replace("\\", "/")

#         if isinstance(value, bytes):
#             return value.decode("utf-8", errors="ignore")

#         if isinstance(value, dict):
#             return {
#                 str(k): WebsiteCrawlerAgent._json_safe(v)
#                 for k, v in value.items()
#             }

#         if isinstance(value, (list, tuple)):
#             return [WebsiteCrawlerAgent._json_safe(v) for v in value]

#         if isinstance(value, set):
#             return [
#                 WebsiteCrawlerAgent._json_safe(v)
#                 for v in sorted(value, key=str)
#             ]

#         return str(value)

#     @staticmethod
#     def _page_headers() -> dict[str, str]:
#         return {
#             "User-Agent": (
#                 "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
#                 "AppleWebKit/537.36 (KHTML, like Gecko) "
#                 "Chrome/124.0 Safari/537.36"
#             ),
#             "Accept": (
#                 "text/html,application/xhtml+xml,application/xml;q=0.9,"
#                 "application/pdf,application/msword,"
#                 "application/vnd.openxmlformats-officedocument.wordprocessingml.document,"
#                 "application/vnd.ms-excel,"
#                 "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,"
#                 "application/zip,*/*;q=0.8"
#             ),
#             "Accept-Language": "en-GB,en;q=0.9",
#             "Connection": "keep-alive",
#         }




#now with the masterurl and  max limit 




# from __future__ import annotations

# import asyncio
# import json
# import re
# import uuid
# from collections import deque
# from dataclasses import asdict, is_dataclass
# from datetime import datetime, timezone
# from pathlib import Path
# from typing import Any
# from urllib.parse import unquote, urlparse, urlunparse

# import httpx

# from app.agents.download_content_agent import DownloadContentAgent
# from app.core.config import settings
# from app.services.mongo_service import mongo_service
# from app.utils.content_cleaner import parse_html
# from app.utils.log import setup_logger
# from app.utils.enterprise_logger import send_enterprise_log_async, now_ms
# from app.utils.url_utils import (
#     is_discovery_payload_url,
#     is_document_candidate_url,
#     is_external_download_allowed,
#     is_probably_html,
#     is_schema_or_metadata_url,
#     is_static_asset_url,
#     is_useless_page_url,
#     normalize_url,
#     same_domain,
#     should_follow_page_url,
#     should_never_save_as_document,
# )

# logger = setup_logger(__name__)


# class WebsiteCrawlerAgent:
#     """
#     Generic Website File Collector.

  
#     """

#     MAX_RETRY_WAIT_SECONDS = 10.0
#     MAX_DEPTH_HARD_LIMIT = 5
#     MAX_LINK_DECISIONS_IN_SUMMARY = 1200

#     IMAGE_EXTENSIONS = {
#         "png",
#         "jpg",
#         "jpeg",
#         "gif",
#         "svg",
#         "webp",
#         "bmp",
#         "tif",
#         "tiff",
#         "ico",
#         "heic",
#         "heif",
#         "avif",
#     }

#     IMAGE_CONTENT_TYPES = {
#         "image/png",
#         "image/jpeg",
#         "image/jpg",
#         "image/gif",
#         "image/svg+xml",
#         "image/webp",
#         "image/bmp",
#         "image/tiff",
#         "image/x-icon",
#         "image/vnd.microsoft.icon",
#         "image/heic",
#         "image/heif",
#         "image/avif",
#     }

#     DOCUMENT_HOLDER_KEYWORDS = {
#         "download",
#         "downloads",
#         "attachment",
#         "attachments",
#         "document",
#         "documents",
#         "file",
#         "files",
#         "resource",
#         "resources",
#         "pack",
#         "folder",
#         "library",
#         "media",
#         "open",
#     }

#     ATTR_LINK_RE = re.compile(
#         r"""(?ix)
#         \b(?:href|src|data-url|data-href|data-download-url|data-file-url|data-document-url|data-attachment-url)
#         \s*=\s*
#         (?:
#             "([^"]+)" |
#             '([^']+)' |
#             ([^\s"'<>]+)
#         )
#         """
#     )

#     RAW_HTTP_URL_RE = re.compile(
#         r"""(?i)\bhttps?://[^\s"'<>\\)]+"""
#     )

#     def __init__(self) -> None:
#         self.downloader = DownloadContentAgent()

#     async def run(
#         self,
#         website_url: str | None = None,
#         *,
#         process_id: str | None = None,
#         base_url: str | None = None,
#         created_by: str | None = None,
#         max_pages: int | None = None,
#         max_depth: int | None = None,
#         max_downloads: int | None = None,
#         crawl_mode: str | None = None,
#     ) -> dict[str, Any]:
#         start_url = normalize_url(base_url or website_url)

#         if not start_url:
#             raise ValueError("Invalid baseUrl/website_url")

#         process_id = process_id or f"PROC-{uuid.uuid4().hex[:10].upper()}"
#         run_id = f"RUN-{uuid.uuid4().hex[:10].upper()}"

#         normalized_master_base_url = self._normalize_master_base_url(start_url)

#         master_reservation = await mongo_service.reserve_master_url(
#             base_url=start_url,
#             normalized_base_url=normalized_master_base_url,
#             process_id=process_id,
#             run_id=run_id,
#             created_by=created_by,
#         )

#         if not master_reservation.get("allowed", True):
#             existing_record = master_reservation.get("existingRecord") or {}
#             existing_run_id = existing_record.get("runId")
#             existing_process_id = existing_record.get("processId")
#             existing_status = existing_record.get("status")

#             message = "Base URL already exists in WebsiteMasterUrls. Skipping crawl."

#             logger.info(
#                 "Skipping already processed baseUrl=%s existingRunId=%s status=%s",
#                 start_url,
#                 existing_run_id,
#                 existing_status,
#             )

#             await send_enterprise_log_async(
#                 message=message,
#                 event_type="master_url_already_processed",
#                 source_module="website_crawler_agent.run",
#                 is_success=True,
#                 payload={
#                     "processId": process_id,
#                     "runId": run_id,
#                     "baseUrl": start_url,
#                     "normalizedBaseUrl": normalized_master_base_url,
#                     "existingProcessId": existing_process_id,
#                     "existingRunId": existing_run_id,
#                     "existingStatus": existing_status,
#                     "reason": master_reservation.get("reason"),
#                 },
#                 correlation_id=existing_run_id or run_id,
#             )

#             return {
#                 "status": "already_processed",
#                 "processId": process_id,
#                 "runId": existing_run_id,
#                 "crawl_id": existing_run_id,
#                 "message": message,
#                 "summary": {
#                     "baseUrl": start_url,
#                     "normalizedBaseUrl": normalized_master_base_url,
#                     "existingProcessId": existing_process_id,
#                     "existingRunId": existing_run_id,
#                     "existingStatus": existing_status,
#                     "masterUrlId": master_reservation.get("masterUrlId"),
#                     "skipped": True,
#                 },
#             }

#         master_url_id = master_reservation.get("masterUrlId")

#         max_pages = int(max_pages or settings.max_total_pages)
#         max_depth = int(max_depth if max_depth is not None else settings.max_page_depth)
#         max_depth = max(0, min(max_depth, self.MAX_DEPTH_HARD_LIMIT))
#         max_downloads = int(max_downloads or settings.max_download_files)

#         output_dir = Path(settings.output_documents_dir) / run_id
#         output_dir.mkdir(parents=True, exist_ok=True)

#         request_payload = {
#             "processId": process_id,
#             "runId": run_id,
#             "baseUrl": start_url,
#             "normalizedBaseUrl": normalized_master_base_url,
#             "masterUrlId": master_url_id,
#             "maxPages": max_pages,
#             "maxDepth": max_depth,
#             "maxDownloads": max_downloads,
#             "createdBy": created_by,
#             "crawlMode": crawl_mode,
#         }

#         await mongo_service.create_run(
#             process_id=process_id,
#             run_id=run_id,
#             base_url=start_url,
#             request_payload=request_payload,
#             created_by=created_by,
#         )

#         summary: dict[str, Any] = {
#             "processId": process_id,
#             "runId": run_id,
#             "crawl_id": run_id,
#             "baseUrl": start_url,
#             "normalizedBaseUrl": normalized_master_base_url,
#             "masterUrlId": master_url_id,
#             "start_url": start_url,
#             "maxDepth": max_depth,
#             "maxPages": max_pages,
#             "maxDownloads": max_downloads,
#             "pages_visited": 0,
#             "links_found": 0,
#             "unique_links_found": 0,
#             "page_urls_visited": [],
#             "page_urls_queued": [start_url],
#             "page_urls_skipped": [],
#             "candidate_documents_checked": [],
#             "documents_found": 0,
#             "documents_downloaded": 0,
#             "documents_skipped": 0,
#             "documents_rejected": 0,
#             "zip_files_extracted": 0,
#             "documents_extracted_from_zip": 0,
#             "document_files_saved_total": 0,
#             "discovery_payloads_processed": 0,
#             "discovered_document_urls_from_payloads": 0,
#             "mongo_records_inserted_estimate": 0,
#             "files_saved": [],
#             "skipped_urls": [],
#             "rejected_urls": [],
#             "errors": [],
#             "link_decisions_sample": [],
#             "link_decisions_total": 0,
#             "link_decisions_truncated": False,
#             "output_folder": str(output_dir).replace("\\", "/"),
#             "log_file": settings.log_file,
#         }

#         logger.info(
#             "Generic crawl started: process_id=%s run_id=%s baseUrl=%s maxDepth=%s maxPages=%s",
#             process_id,
#             run_id,
#             start_url,
#             max_depth,
#             max_pages,
#         )

#         run_start_ms = now_ms()

#         await send_enterprise_log_async(
#             message="Website file collection started.",
#             event_type="run_started",
#             source_module="website_crawler_agent.run",
#             is_success=True,
#             payload={
#                 "processId": process_id,
#                 "runId": run_id,
#                 "baseUrl": start_url,
#                 "maxDepth": max_depth,
#                 "maxPages": max_pages,
#                 "maxDownloads": max_downloads,
#                 "crawlMode": crawl_mode,
#             },
#             correlation_id=run_id,
#         )

#         page_queue: deque[dict[str, Any]] = deque(
#             [
#                 {
#                     "url": start_url,
#                     "depth": 0,
#                     "parentUrl": None,
#                     "linkText": "base",
#                     "documentLabel": "base",
#                 }
#             ]
#         )

#         queued_pages: set[str] = {start_url}
#         visited_pages: set[str] = set()
#         seen_links: set[str] = set()

#         document_queue: deque[dict[str, Any]] = deque()
#         queued_documents: set[str] = set()

#         async with httpx.AsyncClient(
#             timeout=settings.request_timeout_seconds,
#             follow_redirects=True,
#             headers=self._page_headers(),
#             verify=False,
#         ) as client:
#             while (
#                 page_queue
#                 and summary["pages_visited"] < max_pages
#                 and summary["document_files_saved_total"] < max_downloads
#             ):
#                 page_item = page_queue.popleft()
#                 page_url = page_item["url"]
#                 depth = int(page_item.get("depth", 0))

#                 if page_url in visited_pages:
#                     continue

#                 skip_reason = self._page_skip_reason(
#                     page_url,
#                     base_url=start_url,
#                     depth=depth,
#                     max_depth=max_depth,
#                     is_start=(page_url == start_url),
#                 )

#                 if skip_reason:
#                     summary["page_urls_skipped"].append(
#                         {
#                             "url": page_url,
#                             "reason": skip_reason,
#                             "depth": depth,
#                         }
#                     )
#                     continue

#                 await asyncio.sleep(settings.crawl_delay_seconds)

#                 response = await self._get_page_with_retries(client, page_url)
#                 visited_pages.add(page_url)

#                 if response is None:
#                     summary["page_urls_skipped"].append(
#                         {
#                             "url": page_url,
#                             "reason": "request_failed",
#                             "depth": depth,
#                         }
#                     )
#                     continue

#                 if response.status_code >= 400:
#                     summary["page_urls_skipped"].append(
#                         {
#                             "url": page_url,
#                             "reason": f"http_{response.status_code}",
#                             "depth": depth,
#                         }
#                     )
#                     continue

#                 content_type = response.headers.get("content-type", "")
#                 content = response.content or b""

#                 if self._is_image_content_type(content_type):
#                     summary["page_urls_skipped"].append(
#                         {
#                             "url": page_url,
#                             "reason": "image_content_blocked",
#                             "depth": depth,
#                         }
#                     )
#                     continue

#                 if not is_probably_html(content_type, content):
#                     self._enqueue_doc(
#                         queue=document_queue,
#                         queued=queued_documents,
#                         url=str(response.url),
#                         parent_url=page_item.get("parentUrl") or start_url,
#                         base_url=start_url,
#                         link_text=page_item.get("linkText") or "download",
#                         document_label=page_item.get("documentLabel") or "download",
#                         depth=depth,
#                         priority=True,
#                         summary=summary,
#                     )

#                     await self._drain_document_queue(
#                         client=client,
#                         document_queue=document_queue,
#                         queued_documents=queued_documents,
#                         process_id=process_id,
#                         run_id=run_id,
#                         base_url=start_url,
#                         summary=summary,
#                         max_downloads=max_downloads,
#                         created_by=created_by,
#                     )
#                     continue

#                 try:
#                     clean_text, parsed_link_items = parse_html(response.text, str(response.url))
#                     link_items = self._merge_with_raw_links(
#                         parsed_link_items,
#                         response.text,
#                         str(response.url),
#                     )
#                 except Exception as exc:
#                     logger.exception("HTML parse failed but crawl will continue: url=%s", page_url)
#                     summary["page_urls_skipped"].append(
#                         {
#                             "url": page_url,
#                             "reason": f"html_parse_error:{exc}",
#                             "depth": depth,
#                         }
#                     )
#                     continue

#                 summary["pages_visited"] += 1
#                 summary["page_urls_visited"].append(page_url)
#                 summary["links_found"] += len(link_items)

#                 logger.info(
#                     "Visited page: %s links=%s depth=%s",
#                     page_url,
#                     len(link_items),
#                     depth,
#                 )

#                 await send_enterprise_log_async(
#                     message="Page visited.",
#                     event_type="page_visited",
#                     source_module="website_crawler_agent.run",
#                     is_success=True,
#                     payload={
#                         "processId": process_id,
#                         "runId": run_id,
#                         "pageUrl": page_url,
#                         "depth": depth,
#                         "linksFound": len(link_items),
#                     },
#                     correlation_id=run_id,
#                 )

#                 for item in link_items:
#                     link_url = item.get("url") if isinstance(item, dict) else str(item)
#                     if link_url:
#                         seen_links.add(link_url)

#                 summary["unique_links_found"] = len(seen_links)

#                 if settings.save_page_content_to_output:
#                     page_name = f'PAGE_{summary["pages_visited"]:03d}.txt'
#                     (output_dir / page_name).write_text(
#                         clean_text,
#                         encoding="utf-8",
#                         errors="ignore",
#                     )

#                 # Pass 1: document/download candidates first.
#                 for item in link_items:
#                     self._handle_discovered_link(
#                         item=item,
#                         page_url=page_url,
#                         start_url=start_url,
#                         depth=depth,
#                         max_depth=max_depth,
#                         document_queue=document_queue,
#                         queued_documents=queued_documents,
#                         page_queue=page_queue,
#                         queued_pages=queued_pages,
#                         visited_pages=visited_pages,
#                         summary=summary,
#                         document_pass=True,
#                     )

#                 await self._drain_document_queue(
#                     client=client,
#                     document_queue=document_queue,
#                     queued_documents=queued_documents,
#                     process_id=process_id,
#                     run_id=run_id,
#                     base_url=start_url,
#                     summary=summary,
#                     max_downloads=max_downloads,
#                     created_by=created_by,
#                 )

#                 # Pass 2: useful same-domain pages.
#                 for item in link_items:
#                     self._handle_discovered_link(
#                         item=item,
#                         page_url=page_url,
#                         start_url=start_url,
#                         depth=depth,
#                         max_depth=max_depth,
#                         document_queue=document_queue,
#                         queued_documents=queued_documents,
#                         page_queue=page_queue,
#                         queued_pages=queued_pages,
#                         visited_pages=visited_pages,
#                         summary=summary,
#                         document_pass=False,
#                     )

#             await self._drain_document_queue(
#                 client=client,
#                 document_queue=document_queue,
#                 queued_documents=queued_documents,
#                 process_id=process_id,
#                 run_id=run_id,
#                 base_url=start_url,
#                 summary=summary,
#                 max_downloads=max_downloads,
#                 created_by=created_by,
#             )

#         summary["no_files_saved"] = len(summary["files_saved"]) == 0
#         summary["completed_at"] = datetime.now(timezone.utc).isoformat()
#         summary = self._json_safe(summary)

#         if settings.save_crawl_summary_json:
#             (output_dir / "crawl_summary.json").write_text(
#                 json.dumps(summary, indent=2, ensure_ascii=False),
#                 encoding="utf-8",
#             )

#         final_status = "completed"
#         final_message = "Website file collection completed."

#         await mongo_service.update_run(
#             run_id=run_id,
#             status=final_status,
#             summary=summary,
#             message=final_message,
#             modified_by=created_by,
#         )

#         await mongo_service.update_master_url_status(
#             normalized_base_url=normalized_master_base_url,
#             status=final_status,
#             message=final_message,
#             process_id=process_id,
#             run_id=run_id,
#             modified_by=created_by,
#         )

#         await send_enterprise_log_async(
#             message="Website file collection completed.",
#             event_type="run_completed",
#             source_module="website_crawler_agent.run",
#             is_success=True,
#             duration_ms=max(0, now_ms() - run_start_ms),
#             payload={
#                 "processId": process_id,
#                 "runId": run_id,
#                 "baseUrl": start_url,
#                 "pagesVisited": summary["pages_visited"],
#                 "documentsDownloaded": summary["documents_downloaded"],
#                 "documentFilesSavedTotal": summary["document_files_saved_total"],
#                 "documentsSkipped": summary["documents_skipped"],
#                 "documentsRejected": summary["documents_rejected"],
#                 "zipFilesExtracted": summary["zip_files_extracted"],
#                 "documentsExtractedFromZip": summary["documents_extracted_from_zip"],
#             },
#             correlation_id=run_id,
#         )

#         logger.info(
#             "Generic crawl completed: process_id=%s run_id=%s pages=%s saved=%s skipped=%s rejected=%s",
#             process_id,
#             run_id,
#             summary["pages_visited"],
#             summary["document_files_saved_total"],
#             summary["documents_skipped"],
#             summary["documents_rejected"],
#         )

#         return {
#             "status": "success",
#             "processId": process_id,
#             "runId": run_id,
#             "crawl_id": run_id,
#             "message": final_message,
#             "summary": summary,
#         }

#     @staticmethod
#     def _normalize_master_base_url(url: str) -> str:
#         """
#         Master URL duplicate check ke liye stable normalized key banata hai.
#         https://example.com/page aur https://example.com/page/ ko same treat karta hai.
#         """
#         normalized = normalize_url(url) or url
#         parsed = urlparse(normalized)

#         scheme = (parsed.scheme or "https").lower()
#         netloc = parsed.netloc.lower()
#         path = parsed.path or ""

#         if path == "/":
#             path = ""
#         else:
#             path = path.rstrip("/")

#         return urlunparse((scheme, netloc, path, "", parsed.query, "")).rstrip("/")

#     def _handle_discovered_link(
#         self,
#         *,
#         item: dict[str, Any] | str,
#         page_url: str,
#         start_url: str,
#         depth: int,
#         max_depth: int,
#         document_queue: deque[dict[str, Any]],
#         queued_documents: set[str],
#         page_queue: deque[dict[str, Any]],
#         queued_pages: set[str],
#         visited_pages: set[str],
#         summary: dict[str, Any],
#         document_pass: bool,
#     ) -> None:
#         link_url = item.get("url") if isinstance(item, dict) else str(item)
#         link_text = item.get("linkText") if isinstance(item, dict) else None
#         document_label = item.get("documentLabel") if isinstance(item, dict) else None

#         nlink = normalize_url(link_url, base_url=page_url)

#         if not nlink:
#             return

#         next_depth = depth + 1

#         if self._is_image_url(nlink):
#             self._record_link_decision(
#                 summary,
#                 url=nlink,
#                 parent_url=page_url,
#                 depth=next_depth,
#                 decision="skip",
#                 reason="image_url_blocked",
#                 link_text=link_text,
#             )
#             return

#         if next_depth > max_depth:
#             self._record_link_decision(
#                 summary,
#                 url=nlink,
#                 parent_url=page_url,
#                 depth=next_depth,
#                 decision="skip",
#                 reason="max_depth",
#                 link_text=link_text,
#             )
#             return

#         is_doc_like = is_document_candidate_url(nlink)
#         is_discovery = bool(
#             getattr(settings, "process_ocds_discovery_payload", False)
#             and is_discovery_payload_url(nlink)
#         )

#         if document_pass:
#             if is_discovery:
#                 self._enqueue_doc(
#                     queue=document_queue,
#                     queued=queued_documents,
#                     url=nlink,
#                     parent_url=page_url,
#                     base_url=start_url,
#                     link_text=link_text,
#                     document_label=document_label,
#                     depth=next_depth,
#                     priority=False,
#                     summary=summary,
#                 )
#                 return

#             if is_doc_like:
#                 skip_reason = self._document_skip_reason(nlink, base_url=start_url)
#                 if skip_reason:
#                     self._record_link_decision(
#                         summary,
#                         url=nlink,
#                         parent_url=page_url,
#                         depth=next_depth,
#                         decision="skip_document",
#                         reason=skip_reason,
#                         link_text=link_text,
#                     )
#                     return

#                 self._enqueue_doc(
#                     queue=document_queue,
#                     queued=queued_documents,
#                     url=nlink,
#                     parent_url=page_url,
#                     base_url=start_url,
#                     link_text=link_text,
#                     document_label=document_label,
#                     depth=next_depth,
#                     priority=True,
#                     summary=summary,
#                 )

#                 # Some same-domain "download/document" URLs are actually HTML holder pages.
#                 # So we also crawl them as pages when they have no direct file extension.
#                 if self._should_also_visit_doc_like_page(
#                     nlink,
#                     base_url=start_url,
#                     next_depth=next_depth,
#                     max_depth=max_depth,
#                     visited_pages=visited_pages,
#                     queued_pages=queued_pages,
#                 ):
#                     self._enqueue_page(
#                         queue=page_queue,
#                         queued=queued_pages,
#                         url=nlink,
#                         parent_url=page_url,
#                         link_text=link_text,
#                         document_label=document_label,
#                         depth=next_depth,
#                         priority=self._is_useful_page_candidate(nlink, link_text),
#                         summary=summary,
#                     )
#                 return

#             return

#         # Page pass.
#         if is_doc_like or is_discovery:
#             return

#         if nlink in visited_pages or nlink in queued_pages:
#             return

#         if not should_follow_page_url(
#             nlink,
#             base_url=start_url,
#             max_depth=max_depth,
#             next_depth=next_depth,
#             block_search_pages=settings.block_generic_search_pages,
#         ):
#             self._record_link_decision(
#                 summary,
#                 url=nlink,
#                 parent_url=page_url,
#                 depth=next_depth,
#                 decision="skip_page",
#                 reason="should_follow_page_url_false",
#                 link_text=link_text,
#             )
#             return

#         self._enqueue_page(
#             queue=page_queue,
#             queued=queued_pages,
#             url=nlink,
#             parent_url=page_url,
#             link_text=link_text,
#             document_label=document_label,
#             depth=next_depth,
#             priority=self._is_useful_page_candidate(nlink, link_text),
#             summary=summary,
#         )

#     async def _drain_document_queue(
#         self,
#         *,
#         client: httpx.AsyncClient,
#         document_queue: deque[dict[str, Any]],
#         queued_documents: set[str],
#         process_id: str,
#         run_id: str,
#         base_url: str,
#         summary: dict[str, Any],
#         max_downloads: int,
#         created_by: str | None,
#     ) -> None:
#         while (
#             document_queue
#             and summary["documents_found"] < settings.max_download_candidates
#             and summary["document_files_saved_total"] < max_downloads
#         ):
#             doc_item = document_queue.popleft()

#             doc_url = doc_item["url"]
#             parent_url = doc_item["parentUrl"]
#             depth = int(doc_item.get("depth", 1))

#             skip_reason = self._document_skip_reason(doc_url, base_url=base_url)

#             if skip_reason:
#                 summary["documents_skipped"] += 1
#                 summary["skipped_urls"].append(
#                     {
#                         "url": doc_url,
#                         "reason": skip_reason,
#                         "parentUrl": parent_url,
#                         "depth": depth,
#                     }
#                 )
#                 continue

#             summary["documents_found"] += 1
#             summary["candidate_documents_checked"].append(
#                 {
#                     "url": doc_url,
#                     "parentUrl": parent_url,
#                     "depth": depth,
#                     "linkText": doc_item.get("linkText"),
#                     "documentLabel": doc_item.get("documentLabel"),
#                 }
#             )

#             try:
#                 result = await self.downloader.process_candidate_url(
#                     client=client,
#                     process_id=process_id,
#                     run_id=run_id,
#                     base_url=base_url,
#                     parent_url=parent_url,
#                     child_url=doc_url,
#                     url=doc_url,
#                     link_text=doc_item.get("linkText"),
#                     document_label=doc_item.get("documentLabel"),
#                     depth=depth,
#                     created_by=created_by,
#                     source_page_url=parent_url,
#                     notice_id=None,
#                     notice_text="",
#                 )

#             except Exception as exc:
#                 logger.exception("Document processing failed but crawl will continue: url=%s", doc_url)
#                 summary["errors"].append(
#                     {
#                         "url": doc_url,
#                         "error": f"document_processing_error:{exc}",
#                         "parentUrl": parent_url,
#                         "depth": depth,
#                     }
#                 )
#                 continue

#             result = self._json_safe(result)
#             status = result.get("status")

#             if status == "discovery_payload_processed":
#                 summary["discovery_payloads_processed"] += 1

#                 discovered = result.get("discovered_urls", []) or []
#                 summary["discovered_document_urls_from_payloads"] += len(discovered)

#                 for discovered_url in discovered:
#                     if self._is_image_url(str(discovered_url)):
#                         continue

#                     self._enqueue_doc(
#                         queue=document_queue,
#                         queued=queued_documents,
#                         url=discovered_url,
#                         parent_url=doc_url,
#                         base_url=base_url,
#                         link_text="discovered document",
#                         document_label="discovered_document",
#                         depth=depth + 1,
#                         priority=True,
#                         summary=summary,
#                     )

#             elif status == "downloaded":
#                 # Extra safety: if downloader returns image file type, do not count/save it in summary.
#                 if self._is_image_file_type(result.get("file_type")) or self._is_image_content_type(result.get("content_type")):
#                     summary["documents_skipped"] += 1
#                     summary["skipped_urls"].append(
#                         {
#                             "url": result.get("url") or doc_url,
#                             "reason": "image_download_blocked",
#                             "parentUrl": parent_url,
#                             "depth": depth,
#                         }
#                     )
#                     continue

#                 summary["documents_downloaded"] += 1

#                 extracted_files = result.get("extracted_files") or []
#                 extracted_ok = [
#                     item
#                     for item in extracted_files
#                     if item.get("status") == "extracted"
#                     and not self._is_image_file_type(item.get("file_type"))
#                     and not self._is_image_url(str(item.get("filename") or ""))
#                 ]

#                 if result.get("file_type") == "zip":
#                     if result.get("unzipped"):
#                         summary["zip_files_extracted"] += 1

#                     summary["documents_extracted_from_zip"] += len(extracted_ok)

#                 summary["document_files_saved_total"] += 1 + len(extracted_ok)
#                 summary["mongo_records_inserted_estimate"] += 1 + len(extracted_ok)

#                 if extracted_files and len(extracted_ok) != len(extracted_files):
#                     result["extracted_files"] = extracted_ok
#                     result["image_extracted_files_removed_from_summary"] = True

#                 summary["files_saved"].append(result)

#             elif status == "rejected":
#                 summary["documents_rejected"] += 1
#                 summary["rejected_urls"].append(
#                     {
#                         "url": result.get("url"),
#                         "reason": result.get("reason"),
#                         "parentUrl": parent_url,
#                         "depth": depth,
#                     }
#                 )

#             else:
#                 summary["documents_skipped"] += 1
#                 summary["skipped_urls"].append(
#                     {
#                         "url": result.get("url"),
#                         "reason": result.get("reason"),
#                         "parentUrl": parent_url,
#                         "depth": depth,
#                     }
#                 )

#     def _page_skip_reason(
#         self,
#         url: str,
#         *,
#         base_url: str,
#         depth: int,
#         max_depth: int,
#         is_start: bool,
#     ) -> str | None:
#         if is_start:
#             return None

#         if depth > max_depth:
#             return "max_depth"

#         if self._is_image_url(url):
#             return "image_url_blocked"

#         if not same_domain(url, base_url):
#             if not settings.follow_external_domains:
#                 return "external_page_blocked"

#             max_external_depth = getattr(settings, "max_external_page_depth", 2)
#             if depth > max_external_depth:
#                 return "external_max_depth"

#         if is_schema_or_metadata_url(url):
#             return "schema_or_metadata_blocked"

#         if is_static_asset_url(url):
#             return "static_asset_blocked"

#         if is_useless_page_url(url):
#             return "useless_page_blocked"

#         # Do not block normal HTML pages here just because their URL has no file extension.
#         if should_never_save_as_document(url) and is_document_candidate_url(url):
#             return "blocked_output_type"

#         return None

#     def _document_skip_reason(self, url: str, *, base_url: str) -> str | None:
#         if not url:
#             return "empty_url"

#         if self._is_image_url(url):
#             return "image_url_blocked"

#         if is_schema_or_metadata_url(url):
#             return "schema_or_metadata_blocked"

#         if should_never_save_as_document(url) and not is_discovery_payload_url(url):
#             return "blocked_output_type"

#         if not is_external_download_allowed(url, base_url=base_url):
#             return "external_download_not_allowed"

#         return None

#     def _enqueue_doc(
#         self,
#         *,
#         queue: deque[dict[str, Any]],
#         queued: set[str],
#         url: str,
#         parent_url: str,
#         base_url: str,
#         link_text: str | None,
#         document_label: str | None,
#         depth: int,
#         priority: bool = False,
#         summary: dict[str, Any] | None = None,
#     ) -> None:
#         nurl = normalize_url(url, base_url=parent_url)

#         if not nurl or nurl in queued:
#             return

#         skip_reason = self._document_skip_reason(nurl, base_url=base_url)
#         if skip_reason:
#             if summary is not None:
#                 self._record_link_decision(
#                     summary,
#                     url=nurl,
#                     parent_url=parent_url,
#                     depth=depth,
#                     decision="skip_document",
#                     reason=skip_reason,
#                     link_text=link_text,
#                 )
#             return

#         queued.add(nurl)

#         item = {
#             "url": nurl,
#             "parentUrl": parent_url,
#             "baseUrl": base_url,
#             "linkText": link_text,
#             "documentLabel": document_label,
#             "depth": depth,
#         }

#         if priority:
#             queue.appendleft(item)
#         else:
#             queue.append(item)

#         if summary is not None:
#             self._record_link_decision(
#                 summary,
#                 url=nurl,
#                 parent_url=parent_url,
#                 depth=depth,
#                 decision="queue_document",
#                 reason="document_candidate",
#                 link_text=link_text,
#             )

#     def _enqueue_page(
#         self,
#         *,
#         queue: deque[dict[str, Any]],
#         queued: set[str],
#         url: str,
#         parent_url: str,
#         link_text: str | None,
#         document_label: str | None,
#         depth: int,
#         priority: bool,
#         summary: dict[str, Any],
#     ) -> None:
#         if not url or url in queued:
#             return

#         queued.add(url)

#         item = {
#             "url": url,
#             "depth": depth,
#             "parentUrl": parent_url,
#             "linkText": link_text,
#             "documentLabel": document_label,
#         }

#         if priority:
#             queue.appendleft(item)
#         else:
#             queue.append(item)

#         summary["page_urls_queued"].append(url)
#         self._record_link_decision(
#             summary,
#             url=url,
#             parent_url=parent_url,
#             depth=depth,
#             decision="queue_page",
#             reason="useful_page" if priority else "same_domain_page",
#             link_text=link_text,
#         )

#     def _merge_with_raw_links(
#         self,
#         parsed_link_items: list[Any],
#         html: str,
#         page_url: str,
#     ) -> list[dict[str, Any]]:
#         merged: list[dict[str, Any]] = []
#         seen: set[str] = set()

#         def add(url: str | None, link_text: str | None = None, source: str = "html") -> None:
#             nurl = normalize_url(url, base_url=page_url)

#             if not nurl or nurl in seen:
#                 return

#             if self._is_image_url(nurl):
#                 return

#             seen.add(nurl)
#             merged.append(
#                 {
#                     "url": nurl,
#                     "linkText": link_text or "",
#                     "documentLabel": self._safe_label(link_text or Path(urlparse(nurl).path).name or "link"),
#                     "source": source,
#                 }
#             )

#         for item in parsed_link_items or []:
#             if isinstance(item, dict):
#                 add(
#                     item.get("url"),
#                     item.get("linkText"),
#                     item.get("source") or "parse_html",
#                 )
#             else:
#                 add(str(item), "", "parse_html")

#         for match in self.ATTR_LINK_RE.finditer(html or ""):
#             raw = match.group(1) or match.group(2) or match.group(3)
#             add(raw, "", "raw_attr")

#         for match in self.RAW_HTTP_URL_RE.finditer(html or ""):
#             raw_url = match.group(0).rstrip(".,;")
#             lower = unquote(raw_url.lower())
#             if (
#                 any(keyword in lower for keyword in self.DOCUMENT_HOLDER_KEYWORDS)
#                 or self._has_direct_document_extension(lower)
#             ):
#                 add(raw_url, "", "raw_http")

#         return merged

#     def _should_also_visit_doc_like_page(
#         self,
#         url: str,
#         *,
#         base_url: str,
#         next_depth: int,
#         max_depth: int,
#         visited_pages: set[str],
#         queued_pages: set[str],
#     ) -> bool:
#         if next_depth > max_depth:
#             return False

#         if url in visited_pages or url in queued_pages:
#             return False

#         if not same_domain(url, base_url):
#             return False

#         if self._is_image_url(url):
#             return False

#         if self._has_direct_document_extension(url):
#             return False

#         if is_schema_or_metadata_url(url) or is_static_asset_url(url) or is_useless_page_url(url):
#             return False

#         return True

#     def _is_useful_page_candidate(self, url: str, link_text: str | None = None) -> bool:
#         text = unquote(f"{url} {link_text or ''}".lower())

#         if self._is_image_url(text):
#             return False

#         return any(keyword in text for keyword in self.DOCUMENT_HOLDER_KEYWORDS)

#     def _has_direct_document_extension(self, url: str) -> bool:
#         ext = Path(urlparse(url).path).suffix.lower().lstrip(".")

#         if not ext:
#             return False

#         if ext in self.IMAGE_EXTENSIONS:
#             return False

#         return ext in set(settings.allowed_file_types_list)

#     def _is_image_url(self, url: str | None) -> bool:
#         if not url:
#             return False

#         path = urlparse(str(url).lower()).path
#         ext = Path(path).suffix.lower().lstrip(".")

#         return ext in self.IMAGE_EXTENSIONS

#     def _is_image_file_type(self, file_type: Any) -> bool:
#         if not file_type:
#             return False

#         return str(file_type).lower().lstrip(".") in self.IMAGE_EXTENSIONS

#     def _is_image_content_type(self, content_type: Any) -> bool:
#         if not content_type:
#             return False

#         ct = str(content_type).lower().split(";")[0].strip()

#         return ct.startswith("image/") or ct in self.IMAGE_CONTENT_TYPES

#     def _safe_label(self, text: str | None) -> str:
#         text = unquote(text or "").strip().lower() or "document"
#         text = re.sub(r"[^a-z0-9]+", "_", text)
#         text = re.sub(r"_+", "_", text).strip("_")

#         return text or "document"

#     def _record_link_decision(
#         self,
#         summary: dict[str, Any],
#         *,
#         url: str,
#         parent_url: str,
#         depth: int,
#         decision: str,
#         reason: str,
#         link_text: str | None,
#     ) -> None:
#         summary["link_decisions_total"] += 1

#         if len(summary["link_decisions_sample"]) >= self.MAX_LINK_DECISIONS_IN_SUMMARY:
#             summary["link_decisions_truncated"] = True
#             return

#         summary["link_decisions_sample"].append(
#             {
#                 "url": url,
#                 "parentUrl": parent_url,
#                 "depth": depth,
#                 "decision": decision,
#                 "reason": reason,
#                 "linkText": link_text,
#             }
#         )

#     async def _get_page_with_retries(
#         self,
#         client: httpx.AsyncClient,
#         url: str,
#     ) -> httpx.Response | None:
#         last: httpx.Response | None = None
#         retry_count = max(1, int(settings.http_retry_count))

#         for attempt in range(1, retry_count + 1):
#             try:
#                 response = await client.get(url)
#                 last = response

#                 if response.status_code == 429:
#                     wait = self._retry_after_seconds(response, attempt)
#                     logger.warning(
#                         "429 page rate limit url=%s attempt=%s wait=%ss",
#                         url,
#                         attempt,
#                         wait,
#                     )
#                     await asyncio.sleep(wait)
#                     continue

#                 if response.status_code in {500, 502, 503, 504}:
#                     await asyncio.sleep(
#                         min(
#                             settings.http_retry_backoff_seconds * attempt,
#                             self.MAX_RETRY_WAIT_SECONDS,
#                         )
#                     )
#                     continue

#                 return response

#             except httpx.HTTPError as exc:
#                 logger.warning(
#                     "Page request failed attempt=%s url=%s error=%s",
#                     attempt,
#                     url,
#                     exc,
#                 )
#                 await asyncio.sleep(
#                     min(
#                         settings.http_retry_backoff_seconds * attempt,
#                         self.MAX_RETRY_WAIT_SECONDS,
#                     )
#                 )

#         return last

#     @staticmethod
#     def _retry_after_seconds(response: httpx.Response, attempt: int) -> float:
#         retry_after = response.headers.get("retry-after")
#         max_wait = WebsiteCrawlerAgent.MAX_RETRY_WAIT_SECONDS

#         if retry_after:
#             try:
#                 return min(float(retry_after), max_wait)
#             except ValueError:
#                 pass

#         return min(
#             settings.rate_limit_sleep_seconds + settings.http_retry_backoff_seconds * attempt,
#             max_wait,
#         )

#     @staticmethod
#     def _json_safe(value: Any) -> Any:
#         if value is None or isinstance(value, (str, int, float, bool)):
#             return value

#         if is_dataclass(value):
#             return WebsiteCrawlerAgent._json_safe(asdict(value))

#         if isinstance(value, Path):
#             return str(value).replace("\\", "/")

#         if isinstance(value, bytes):
#             return value.decode("utf-8", errors="ignore")

#         if isinstance(value, dict):
#             return {
#                 str(k): WebsiteCrawlerAgent._json_safe(v)
#                 for k, v in value.items()
#             }

#         if isinstance(value, (list, tuple)):
#             return [WebsiteCrawlerAgent._json_safe(v) for v in value]

#         if isinstance(value, set):
#             return [
#                 WebsiteCrawlerAgent._json_safe(v)
#                 for v in sorted(value, key=str)
#             ]

#         return str(value)

#     @staticmethod
#     def _page_headers() -> dict[str, str]:
#         return {
#             "User-Agent": (
#                 "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
#                 "AppleWebKit/537.36 (KHTML, like Gecko) "
#                 "Chrome/124.0 Safari/537.36"
#             ),
#             "Accept": (
#                 "text/html,application/xhtml+xml,application/xml;q=0.9,"
#                 "application/pdf,application/msword,"
#                 "application/vnd.openxmlformats-officedocument.wordprocessingml.document,"
#                 "application/vnd.ms-excel,"
#                 "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,"
#                 "application/zip,*/*;q=0.8"
#             ),
#             "Accept-Language": "en-GB,en;q=0.9",
#             "Connection": "keep-alive",
#         }





from __future__ import annotations

import asyncio
import json
import re
import uuid
from collections import deque
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse, urlunparse

import httpx

from app.agents.download_content_agent import DownloadContentAgent
from app.core.config import settings
from app.services.mongo_service import mongo_service
from app.utils.content_cleaner import parse_html
from app.utils.log import setup_logger
from app.utils.enterprise_logger import send_enterprise_log_async, now_ms
from app.utils.url_utils import (
    is_discovery_payload_url,
    is_document_candidate_url,
    is_external_download_allowed,
    is_probably_html,
    is_schema_or_metadata_url,
    is_static_asset_url,
    is_useless_page_url,
    normalize_url,
    same_domain,
    should_follow_page_url,
    should_never_save_as_document,
)

logger = setup_logger(__name__)


class WebsiteCrawlerAgent:
    """
    Generic Website File Collector.

  
    """

    MAX_RETRY_WAIT_SECONDS = 10.0
    MAX_DEPTH_HARD_LIMIT = 5
    MAX_LINK_DECISIONS_IN_SUMMARY = 1200

    IMAGE_EXTENSIONS = {
        "png",
        "jpg",
        "jpeg",
        "gif",
        "svg",
        "webp",
        "bmp",
        "tif",
        "tiff",
        "ico",
        "heic",
        "heif",
        "avif",
    }

    IMAGE_CONTENT_TYPES = {
        "image/png",
        "image/jpeg",
        "image/jpg",
        "image/gif",
        "image/svg+xml",
        "image/webp",
        "image/bmp",
        "image/tiff",
        "image/x-icon",
        "image/vnd.microsoft.icon",
        "image/heic",
        "image/heif",
        "image/avif",
    }

    DOCUMENT_HOLDER_KEYWORDS = {
        "download",
        "downloads",
        "attachment",
        "attachments",
        "document",
        "documents",
        "file",
        "files",
        "resource",
        "resources",
        "pack",
        "folder",
        "library",
        "media",
        "open",
    }

    ATTR_LINK_RE = re.compile(
        r"""(?ix)
        \b(?:href|src|data-url|data-href|data-download-url|data-file-url|data-document-url|data-attachment-url)
        \s*=\s*
        (?:
            "([^"]+)" |
            '([^']+)' |
            ([^\s"'<>]+)
        )
        """
    )

    RAW_HTTP_URL_RE = re.compile(
        r"""(?i)\bhttps?://[^\s"'<>\\)]+"""
    )

    def __init__(self) -> None:
        self.downloader = DownloadContentAgent()

    async def run(
        self,
        website_url: str | None = None,
        *,
        process_id: str | None = None,
        base_url: str | None = None,
        created_by: str | None = None,
        reload_flag: bool = False,
        max_pages: int | None = None,
        max_depth: int | None = None,
        max_downloads: int | None = None,
        crawl_mode: str | None = None,
    ) -> dict[str, Any]:
        start_url = normalize_url(base_url or website_url)

        if not start_url:
            raise ValueError("Invalid baseUrl/website_url")

        process_id = process_id or f"PROC-{uuid.uuid4().hex[:10].upper()}"
        run_id = f"RUN-{uuid.uuid4().hex[:10].upper()}"

        normalized_master_base_url = self._normalize_master_base_url(start_url)

        master_reservation = await mongo_service.prepare_master_url_for_run(
            base_url=start_url,
            normalized_base_url=normalized_master_base_url,
            process_id=process_id,
            run_id=run_id,
            reload_flag=reload_flag,
            created_by=created_by,
        )

        if not master_reservation.get("allowed", True):
            existing_record = master_reservation.get("existingRecord") or {}
            existing_run_id = existing_record.get("runId")
            existing_process_id = existing_record.get("processId")
            existing_status = existing_record.get("status")

            message = "Base URL already exists in WebsiteMasterUrls. Skipping crawl."

            logger.info(
                "Skipping already processed baseUrl=%s existingRunId=%s status=%s",
                start_url,
                existing_run_id,
                existing_status,
            )

            await send_enterprise_log_async(
                message=message,
                event_type="master_url_already_processed",
                source_module="website_crawler_agent.run",
                is_success=True,
                payload={
                    "processId": process_id,
                    "runId": run_id,
                    "baseUrl": start_url,
                    "normalizedBaseUrl": normalized_master_base_url,
                    "existingProcessId": existing_process_id,
                    "existingRunId": existing_run_id,
                    "existingStatus": existing_status,
                    "reason": master_reservation.get("reason"),
                    "reloadFlag": reload_flag,
                    "masterUrlId": master_reservation.get("masterUrlId"),
                },
                correlation_id=existing_run_id or run_id,
            )

            return {
                "status": "already_processed",
                "processId": process_id,
                "runId": existing_run_id,
                "crawl_id": existing_run_id,
                "message": message,
                "summary": {
                    "baseUrl": start_url,
                    "normalizedBaseUrl": normalized_master_base_url,
                    "existingProcessId": existing_process_id,
                    "existingRunId": existing_run_id,
                    "existingStatus": existing_status,
                    "masterUrlId": master_reservation.get("masterUrlId"),
                    "reloadFlag": False,
                    "reason": master_reservation.get("reason"),
                    "skipped": True,
                },
            }

        master_url_id = master_reservation.get("masterUrlId")
        cleanup_summary = master_reservation.get("cleanupSummary") or {}

        max_pages = int(max_pages or settings.max_total_pages)
        max_depth = int(max_depth if max_depth is not None else settings.max_page_depth)
        max_depth = max(0, min(max_depth, self.MAX_DEPTH_HARD_LIMIT))
        max_downloads = int(max_downloads or settings.max_download_files)

        output_dir = Path(settings.output_documents_dir) / run_id
        output_dir.mkdir(parents=True, exist_ok=True)

        request_payload = {
            "processId": process_id,
            "runId": run_id,
            "baseUrl": start_url,
            "normalizedBaseUrl": normalized_master_base_url,
            "masterUrlId": master_url_id,
            "reloadFlag": reload_flag,
            "masterUrlCleanupSummary": cleanup_summary,
            "maxPages": max_pages,
            "maxDepth": max_depth,
            "maxDownloads": max_downloads,
            "createdBy": created_by,
            "crawlMode": crawl_mode,
        }

        await mongo_service.create_run(
            process_id=process_id,
            run_id=run_id,
            base_url=start_url,
            master_url_id=master_url_id,
            normalized_base_url=normalized_master_base_url,
            reload_flag=reload_flag,
            request_payload=request_payload,
            created_by=created_by,
        )

        summary: dict[str, Any] = {
            "processId": process_id,
            "runId": run_id,
            "crawl_id": run_id,
            "baseUrl": start_url,
            "normalizedBaseUrl": normalized_master_base_url,
            "masterUrlId": master_url_id,
            "reloadFlag": reload_flag,
            "masterUrlCleanupSummary": cleanup_summary,
            "start_url": start_url,
            "maxDepth": max_depth,
            "maxPages": max_pages,
            "maxDownloads": max_downloads,
            "pages_visited": 0,
            "links_found": 0,
            "unique_links_found": 0,
            "page_urls_visited": [],
            "page_urls_queued": [start_url],
            "page_urls_skipped": [],
            "candidate_documents_checked": [],
            "documents_found": 0,
            "documents_downloaded": 0,
            "documents_skipped": 0,
            "documents_rejected": 0,
            "zip_files_extracted": 0,
            "documents_extracted_from_zip": 0,
            "document_files_saved_total": 0,
            "discovery_payloads_processed": 0,
            "discovered_document_urls_from_payloads": 0,
            "mongo_records_inserted_estimate": 0,
            "files_saved": [],
            "skipped_urls": [],
            "rejected_urls": [],
            "errors": [],
            "link_decisions_sample": [],
            "link_decisions_total": 0,
            "link_decisions_truncated": False,
            "output_folder": str(output_dir).replace("\\", "/"),
            "log_file": settings.log_file,
        }

        logger.info(
            "Generic crawl started: process_id=%s run_id=%s baseUrl=%s maxDepth=%s maxPages=%s",
            process_id,
            run_id,
            start_url,
            max_depth,
            max_pages,
        )

        run_start_ms = now_ms()

        await send_enterprise_log_async(
            message="Website file collection started.",
            event_type="run_started",
            source_module="website_crawler_agent.run",
            is_success=True,
            payload={
                "processId": process_id,
                "runId": run_id,
                "baseUrl": start_url,
                "normalizedBaseUrl": normalized_master_base_url,
                "masterUrlId": master_url_id,
                "reloadFlag": reload_flag,
                "maxDepth": max_depth,
                "maxPages": max_pages,
                "maxDownloads": max_downloads,
                "crawlMode": crawl_mode,
            },
            correlation_id=run_id,
        )

        page_queue: deque[dict[str, Any]] = deque(
            [
                {
                    "url": start_url,
                    "depth": 0,
                    "parentUrl": None,
                    "linkText": "base",
                    "documentLabel": "base",
                }
            ]
        )

        queued_pages: set[str] = {start_url}
        visited_pages: set[str] = set()
        seen_links: set[str] = set()

        document_queue: deque[dict[str, Any]] = deque()
        queued_documents: set[str] = set()

        async with httpx.AsyncClient(
            timeout=settings.request_timeout_seconds,
            follow_redirects=True,
            headers=self._page_headers(),
            verify=False,
        ) as client:
            while (
                page_queue
                and summary["pages_visited"] < max_pages
                and summary["document_files_saved_total"] < max_downloads
            ):
                page_item = page_queue.popleft()
                page_url = page_item["url"]
                depth = int(page_item.get("depth", 0))

                if page_url in visited_pages:
                    continue

                skip_reason = self._page_skip_reason(
                    page_url,
                    base_url=start_url,
                    depth=depth,
                    max_depth=max_depth,
                    is_start=(page_url == start_url),
                )

                if skip_reason:
                    summary["page_urls_skipped"].append(
                        {
                            "url": page_url,
                            "reason": skip_reason,
                            "depth": depth,
                        }
                    )
                    continue

                await asyncio.sleep(settings.crawl_delay_seconds)

                response = await self._get_page_with_retries(client, page_url)
                visited_pages.add(page_url)

                if response is None:
                    summary["page_urls_skipped"].append(
                        {
                            "url": page_url,
                            "reason": "request_failed",
                            "depth": depth,
                        }
                    )
                    continue

                if response.status_code >= 400:
                    summary["page_urls_skipped"].append(
                        {
                            "url": page_url,
                            "reason": f"http_{response.status_code}",
                            "depth": depth,
                        }
                    )
                    continue

                content_type = response.headers.get("content-type", "")
                content = response.content or b""

                if self._is_image_content_type(content_type):
                    summary["page_urls_skipped"].append(
                        {
                            "url": page_url,
                            "reason": "image_content_blocked",
                            "depth": depth,
                        }
                    )
                    continue

                if not is_probably_html(content_type, content):
                    self._enqueue_doc(
                        queue=document_queue,
                        queued=queued_documents,
                        url=str(response.url),
                        parent_url=page_item.get("parentUrl") or start_url,
                        base_url=start_url,
                        link_text=page_item.get("linkText") or "download",
                        document_label=page_item.get("documentLabel") or "download",
                        depth=depth,
                        priority=True,
                        summary=summary,
                    )

                    await self._drain_document_queue(
                        client=client,
                        document_queue=document_queue,
                        queued_documents=queued_documents,
                        process_id=process_id,
                        run_id=run_id,
                        base_url=start_url,
                        summary=summary,
                        max_downloads=max_downloads,
                        created_by=created_by,
                        master_url_id=master_url_id,
                        
                    )
                    continue

                try:
                    clean_text, parsed_link_items = parse_html(response.text, str(response.url))
                    link_items = self._merge_with_raw_links(
                        parsed_link_items,
                        response.text,
                        str(response.url),
                    )
                except Exception as exc:
                    logger.exception("HTML parse failed but crawl will continue: url=%s", page_url)
                    summary["page_urls_skipped"].append(
                        {
                            "url": page_url,
                            "reason": f"html_parse_error:{exc}",
                            "depth": depth,
                        }
                    )
                    continue

                summary["pages_visited"] += 1
                summary["page_urls_visited"].append(page_url)
                summary["links_found"] += len(link_items)

                logger.info(
                    "Visited page: %s links=%s depth=%s",
                    page_url,
                    len(link_items),
                    depth,
                )

                await send_enterprise_log_async(
                    message="Page visited.",
                    event_type="page_visited",
                    source_module="website_crawler_agent.run",
                    is_success=True,
                    payload={
                        "processId": process_id,
                        "runId": run_id,
                        "pageUrl": page_url,
                        "depth": depth,
                        "linksFound": len(link_items),
                    },
                    correlation_id=run_id,
                )

                for item in link_items:
                    link_url = item.get("url") if isinstance(item, dict) else str(item)
                    if link_url:
                        seen_links.add(link_url)

                summary["unique_links_found"] = len(seen_links)

                if settings.save_page_content_to_output:
                    page_name = f'PAGE_{summary["pages_visited"]:03d}.txt'
                    (output_dir / page_name).write_text(
                        clean_text,
                        encoding="utf-8",
                        errors="ignore",
                    )

                # Pass 1: document/download candidates first.
                for item in link_items:
                    self._handle_discovered_link(
                        item=item,
                        page_url=page_url,
                        start_url=start_url,
                        depth=depth,
                        max_depth=max_depth,
                        document_queue=document_queue,
                        queued_documents=queued_documents,
                        page_queue=page_queue,
                        queued_pages=queued_pages,
                        visited_pages=visited_pages,
                        summary=summary,
                        document_pass=True,
                    )

                await self._drain_document_queue(
                    client=client,
                    document_queue=document_queue,
                    queued_documents=queued_documents,
                    process_id=process_id,
                    run_id=run_id,
                    base_url=start_url,
                    summary=summary,
                    max_downloads=max_downloads,
                    created_by=created_by,
                    master_url_id=master_url_id,
                    
                )

                # Pass 2: useful same-domain pages.
                for item in link_items:
                    self._handle_discovered_link(
                        item=item,
                        page_url=page_url,
                        start_url=start_url,
                        depth=depth,
                        max_depth=max_depth,
                        document_queue=document_queue,
                        queued_documents=queued_documents,
                        page_queue=page_queue,
                        queued_pages=queued_pages,
                        visited_pages=visited_pages,
                        summary=summary,
                        document_pass=False,
                    )

            await self._drain_document_queue(
                client=client,
                document_queue=document_queue,
                queued_documents=queued_documents,
                process_id=process_id,
                run_id=run_id,
                base_url=start_url,
                summary=summary,
                max_downloads=max_downloads,
                created_by=created_by,
                master_url_id=master_url_id,
            )

        summary["no_files_saved"] = len(summary["files_saved"]) == 0
        summary["completed_at"] = datetime.now(timezone.utc).isoformat()
        summary = self._json_safe(summary)

        if settings.save_crawl_summary_json:
            (output_dir / "crawl_summary.json").write_text(
                json.dumps(summary, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )

        final_status = "completed"
        final_message = "Website file collection completed."

        await mongo_service.update_run(
            run_id=run_id,
            status=final_status,
            summary=summary,
            message=final_message,
            modified_by=created_by,
        )

        await mongo_service.update_master_url_status(
            master_url_id=master_url_id,
            normalized_base_url=normalized_master_base_url,
            status=final_status,
            message=final_message,
            process_id=process_id,
            run_id=run_id,
            modified_by=created_by,
            is_reload=reload_flag,
        )

        await send_enterprise_log_async(
            message="Website file collection completed.",
            event_type="run_completed",
            source_module="website_crawler_agent.run",
            is_success=True,
            duration_ms=max(0, now_ms() - run_start_ms),
            payload={
                "processId": process_id,
                "runId": run_id,
                "baseUrl": start_url,
                "normalizedBaseUrl": normalized_master_base_url,
                "masterUrlId": master_url_id,
                "reloadFlag": reload_flag,
                "pagesVisited": summary["pages_visited"],
                "documentsDownloaded": summary["documents_downloaded"],
                "documentFilesSavedTotal": summary["document_files_saved_total"],
                "documentsSkipped": summary["documents_skipped"],
                "documentsRejected": summary["documents_rejected"],
                "zipFilesExtracted": summary["zip_files_extracted"],
                "documentsExtractedFromZip": summary["documents_extracted_from_zip"],
            },
            correlation_id=run_id,
        )

        logger.info(
            "Generic crawl completed: process_id=%s run_id=%s pages=%s saved=%s skipped=%s rejected=%s",
            process_id,
            run_id,
            summary["pages_visited"],
            summary["document_files_saved_total"],
            summary["documents_skipped"],
            summary["documents_rejected"],
        )

        return {
            "status": "success",
            "processId": process_id,
            "runId": run_id,
            "crawl_id": run_id,
            "message": final_message,
            "summary": summary,
        }

    @staticmethod
    def _normalize_master_base_url(url: str) -> str:
        """
        Master URL duplicate check ke liye stable normalized key banata hai.
        https://example.com/page aur https://example.com/page/ ko same treat karta hai.
        """
        normalized = normalize_url(url) or url
        parsed = urlparse(normalized)

        scheme = (parsed.scheme or "https").lower()
        netloc = parsed.netloc.lower()
        path = parsed.path or ""

        if path == "/":
            path = ""
        else:
            path = path.rstrip("/")

        return urlunparse((scheme, netloc, path, "", parsed.query, "")).rstrip("/")

    def _handle_discovered_link(
        self,
        *,
        item: dict[str, Any] | str,
        page_url: str,
        start_url: str,
        depth: int,
        max_depth: int,
        document_queue: deque[dict[str, Any]],
        queued_documents: set[str],
        page_queue: deque[dict[str, Any]],
        queued_pages: set[str],
        visited_pages: set[str],
        summary: dict[str, Any],
        document_pass: bool,
    ) -> None:
        link_url = item.get("url") if isinstance(item, dict) else str(item)
        link_text = item.get("linkText") if isinstance(item, dict) else None
        document_label = item.get("documentLabel") if isinstance(item, dict) else None

        nlink = normalize_url(link_url, base_url=page_url)

        if not nlink:
            return

        next_depth = depth + 1

        if self._is_image_url(nlink):
            self._record_link_decision(
                summary,
                url=nlink,
                parent_url=page_url,
                depth=next_depth,
                decision="skip",
                reason="image_url_blocked",
                link_text=link_text,
            )
            return

        if next_depth > max_depth:
            self._record_link_decision(
                summary,
                url=nlink,
                parent_url=page_url,
                depth=next_depth,
                decision="skip",
                reason="max_depth",
                link_text=link_text,
            )
            return

        is_doc_like = is_document_candidate_url(nlink)
        is_discovery = bool(
            getattr(settings, "process_ocds_discovery_payload", False)
            and is_discovery_payload_url(nlink)
        )

        if document_pass:
            if is_discovery:
                self._enqueue_doc(
                    queue=document_queue,
                    queued=queued_documents,
                    url=nlink,
                    parent_url=page_url,
                    base_url=start_url,
                    link_text=link_text,
                    document_label=document_label,
                    depth=next_depth,
                    priority=False,
                    summary=summary,
                )
                return

            if is_doc_like:
                skip_reason = self._document_skip_reason(nlink, base_url=start_url)
                if skip_reason:
                    self._record_link_decision(
                        summary,
                        url=nlink,
                        parent_url=page_url,
                        depth=next_depth,
                        decision="skip_document",
                        reason=skip_reason,
                        link_text=link_text,
                    )
                    return

                self._enqueue_doc(
                    queue=document_queue,
                    queued=queued_documents,
                    url=nlink,
                    parent_url=page_url,
                    base_url=start_url,
                    link_text=link_text,
                    document_label=document_label,
                    depth=next_depth,
                    priority=True,
                    summary=summary,
                )

                # Some same-domain "download/document" URLs are actually HTML holder pages.
                # So we also crawl them as pages when they have no direct file extension.
                if self._should_also_visit_doc_like_page(
                    nlink,
                    base_url=start_url,
                    next_depth=next_depth,
                    max_depth=max_depth,
                    visited_pages=visited_pages,
                    queued_pages=queued_pages,
                ):
                    self._enqueue_page(
                        queue=page_queue,
                        queued=queued_pages,
                        url=nlink,
                        parent_url=page_url,
                        link_text=link_text,
                        document_label=document_label,
                        depth=next_depth,
                        priority=self._is_useful_page_candidate(nlink, link_text),
                        summary=summary,
                    )
                return

            return

        # Page pass.
        if is_doc_like or is_discovery:
            return

        if nlink in visited_pages or nlink in queued_pages:
            return

        if not should_follow_page_url(
            nlink,
            base_url=start_url,
            max_depth=max_depth,
            next_depth=next_depth,
            block_search_pages=settings.block_generic_search_pages,
        ):
            self._record_link_decision(
                summary,
                url=nlink,
                parent_url=page_url,
                depth=next_depth,
                decision="skip_page",
                reason="should_follow_page_url_false",
                link_text=link_text,
            )
            return

        self._enqueue_page(
            queue=page_queue,
            queued=queued_pages,
            url=nlink,
            parent_url=page_url,
            link_text=link_text,
            document_label=document_label,
            depth=next_depth,
            priority=self._is_useful_page_candidate(nlink, link_text),
            summary=summary,
        )

    async def _drain_document_queue(
        self,
        *,
        client: httpx.AsyncClient,
        document_queue: deque[dict[str, Any]],
        queued_documents: set[str],
        process_id: str,
        run_id: str,
        base_url: str,
        summary: dict[str, Any],
        max_downloads: int,
        created_by: str | None,
        master_url_id: str | None = None,
    ) -> None:
        while (
            document_queue
            and summary["documents_found"] < settings.max_download_candidates
            and summary["document_files_saved_total"] < max_downloads
        ):
            doc_item = document_queue.popleft()

            doc_url = doc_item["url"]
            parent_url = doc_item["parentUrl"]
            depth = int(doc_item.get("depth", 1))

            skip_reason = self._document_skip_reason(doc_url, base_url=base_url)

            if skip_reason:
                summary["documents_skipped"] += 1
                summary["skipped_urls"].append(
                    {
                        "url": doc_url,
                        "reason": skip_reason,
                        "parentUrl": parent_url,
                        "depth": depth,
                    }
                )
                continue

            summary["documents_found"] += 1
            summary["candidate_documents_checked"].append(
                {
                    "url": doc_url,
                    "parentUrl": parent_url,
                    "depth": depth,
                    "linkText": doc_item.get("linkText"),
                    "documentLabel": doc_item.get("documentLabel"),
                }
            )

            try:
                result = await self.downloader.process_candidate_url(
                    client=client,
                    process_id=process_id,
                    run_id=run_id,
                    base_url=base_url,
                    master_url_id=master_url_id,
                    parent_url=parent_url,
                    child_url=doc_url,
                    url=doc_url,
                    link_text=doc_item.get("linkText"),
                    document_label=doc_item.get("documentLabel"),
                    depth=depth,
                    created_by=created_by,
                    source_page_url=parent_url,
                    notice_id=None,
                    notice_text="",
                )

            except Exception as exc:
                logger.exception("Document processing failed but crawl will continue: url=%s", doc_url)
                summary["errors"].append(
                    {
                        "url": doc_url,
                        "error": f"document_processing_error:{exc}",
                        "parentUrl": parent_url,
                        "depth": depth,
                    }
                )
                continue

            result = self._json_safe(result)
            status = result.get("status")

            if status == "discovery_payload_processed":
                summary["discovery_payloads_processed"] += 1

                discovered = result.get("discovered_urls", []) or []
                summary["discovered_document_urls_from_payloads"] += len(discovered)

                for discovered_url in discovered:
                    if self._is_image_url(str(discovered_url)):
                        continue

                    self._enqueue_doc(
                        queue=document_queue,
                        queued=queued_documents,
                        url=discovered_url,
                        parent_url=doc_url,
                        base_url=base_url,
                        link_text="discovered document",
                        document_label="discovered_document",
                        depth=depth + 1,
                        priority=True,
                        summary=summary,
                    )

            elif status == "downloaded":
                # Extra safety: if downloader returns image file type, do not count/save it in summary.
                if self._is_image_file_type(result.get("file_type")) or self._is_image_content_type(result.get("content_type")):
                    summary["documents_skipped"] += 1
                    summary["skipped_urls"].append(
                        {
                            "url": result.get("url") or doc_url,
                            "reason": "image_download_blocked",
                            "parentUrl": parent_url,
                            "depth": depth,
                        }
                    )
                    continue

                summary["documents_downloaded"] += 1

                extracted_files = result.get("extracted_files") or []
                extracted_ok = [
                    item
                    for item in extracted_files
                    if item.get("status") == "extracted"
                    and not self._is_image_file_type(item.get("file_type"))
                    and not self._is_image_url(str(item.get("filename") or ""))
                ]

                if result.get("file_type") == "zip":
                    if result.get("unzipped"):
                        summary["zip_files_extracted"] += 1

                    summary["documents_extracted_from_zip"] += len(extracted_ok)

                summary["document_files_saved_total"] += 1 + len(extracted_ok)
                summary["mongo_records_inserted_estimate"] += 1 + len(extracted_ok)

                if extracted_files and len(extracted_ok) != len(extracted_files):
                    result["extracted_files"] = extracted_ok
                    result["image_extracted_files_removed_from_summary"] = True

                summary["files_saved"].append(result)

            elif status == "rejected":
                summary["documents_rejected"] += 1
                summary["rejected_urls"].append(
                    {
                        "url": result.get("url"),
                        "reason": result.get("reason"),
                        "parentUrl": parent_url,
                        "depth": depth,
                    }
                )

            else:
                summary["documents_skipped"] += 1
                summary["skipped_urls"].append(
                    {
                        "url": result.get("url"),
                        "reason": result.get("reason"),
                        "parentUrl": parent_url,
                        "depth": depth,
                    }
                )

    def _page_skip_reason(
        self,
        url: str,
        *,
        base_url: str,
        depth: int,
        max_depth: int,
        is_start: bool,
    ) -> str | None:
        if is_start:
            return None

        if depth > max_depth:
            return "max_depth"

        if self._is_image_url(url):
            return "image_url_blocked"

        if not same_domain(url, base_url):
            if not settings.follow_external_domains:
                return "external_page_blocked"

            max_external_depth = getattr(settings, "max_external_page_depth", 2)
            if depth > max_external_depth:
                return "external_max_depth"

        if is_schema_or_metadata_url(url):
            return "schema_or_metadata_blocked"

        if is_static_asset_url(url):
            return "static_asset_blocked"

        if is_useless_page_url(url):
            return "useless_page_blocked"

        # Do not block normal HTML pages here just because their URL has no file extension.
        if should_never_save_as_document(url) and is_document_candidate_url(url):
            return "blocked_output_type"

        return None

    def _document_skip_reason(self, url: str, *, base_url: str) -> str | None:
        if not url:
            return "empty_url"

        if self._is_image_url(url):
            return "image_url_blocked"

        if is_schema_or_metadata_url(url):
            return "schema_or_metadata_blocked"

        if should_never_save_as_document(url) and not is_discovery_payload_url(url):
            return "blocked_output_type"

        if not is_external_download_allowed(url, base_url=base_url):
            return "external_download_not_allowed"

        return None

    def _enqueue_doc(
        self,
        *,
        queue: deque[dict[str, Any]],
        queued: set[str],
        url: str,
        parent_url: str,
        base_url: str,
        link_text: str | None,
        document_label: str | None,
        depth: int,
        priority: bool = False,
        summary: dict[str, Any] | None = None,
    ) -> None:
        nurl = normalize_url(url, base_url=parent_url)

        if not nurl or nurl in queued:
            return

        skip_reason = self._document_skip_reason(nurl, base_url=base_url)
        if skip_reason:
            if summary is not None:
                self._record_link_decision(
                    summary,
                    url=nurl,
                    parent_url=parent_url,
                    depth=depth,
                    decision="skip_document",
                    reason=skip_reason,
                    link_text=link_text,
                )
            return

        queued.add(nurl)

        item = {
            "url": nurl,
            "parentUrl": parent_url,
            "baseUrl": base_url,
            "linkText": link_text,
            "documentLabel": document_label,
            "depth": depth,
        }

        if priority:
            queue.appendleft(item)
        else:
            queue.append(item)

        if summary is not None:
            self._record_link_decision(
                summary,
                url=nurl,
                parent_url=parent_url,
                depth=depth,
                decision="queue_document",
                reason="document_candidate",
                link_text=link_text,
            )

    def _enqueue_page(
        self,
        *,
        queue: deque[dict[str, Any]],
        queued: set[str],
        url: str,
        parent_url: str,
        link_text: str | None,
        document_label: str | None,
        depth: int,
        priority: bool,
        summary: dict[str, Any],
    ) -> None:
        if not url or url in queued:
            return

        queued.add(url)

        item = {
            "url": url,
            "depth": depth,
            "parentUrl": parent_url,
            "linkText": link_text,
            "documentLabel": document_label,
        }

        if priority:
            queue.appendleft(item)
        else:
            queue.append(item)

        summary["page_urls_queued"].append(url)
        self._record_link_decision(
            summary,
            url=url,
            parent_url=parent_url,
            depth=depth,
            decision="queue_page",
            reason="useful_page" if priority else "same_domain_page",
            link_text=link_text,
        )

    def _merge_with_raw_links(
        self,
        parsed_link_items: list[Any],
        html: str,
        page_url: str,
    ) -> list[dict[str, Any]]:
        merged: list[dict[str, Any]] = []
        seen: set[str] = set()

        def add(url: str | None, link_text: str | None = None, source: str = "html") -> None:
            nurl = normalize_url(url, base_url=page_url)

            if not nurl or nurl in seen:
                return

            if self._is_image_url(nurl):
                return

            seen.add(nurl)
            merged.append(
                {
                    "url": nurl,
                    "linkText": link_text or "",
                    "documentLabel": self._safe_label(link_text or Path(urlparse(nurl).path).name or "link"),
                    "source": source,
                }
            )

        for item in parsed_link_items or []:
            if isinstance(item, dict):
                add(
                    item.get("url"),
                    item.get("linkText"),
                    item.get("source") or "parse_html",
                )
            else:
                add(str(item), "", "parse_html")

        for match in self.ATTR_LINK_RE.finditer(html or ""):
            raw = match.group(1) or match.group(2) or match.group(3)
            add(raw, "", "raw_attr")

        for match in self.RAW_HTTP_URL_RE.finditer(html or ""):
            raw_url = match.group(0).rstrip(".,;")
            lower = unquote(raw_url.lower())
            if (
                any(keyword in lower for keyword in self.DOCUMENT_HOLDER_KEYWORDS)
                or self._has_direct_document_extension(lower)
            ):
                add(raw_url, "", "raw_http")

        return merged

    def _should_also_visit_doc_like_page(
        self,
        url: str,
        *,
        base_url: str,
        next_depth: int,
        max_depth: int,
        visited_pages: set[str],
        queued_pages: set[str],
    ) -> bool:
        if next_depth > max_depth:
            return False

        if url in visited_pages or url in queued_pages:
            return False

        if not same_domain(url, base_url):
            return False

        if self._is_image_url(url):
            return False

        if self._has_direct_document_extension(url):
            return False

        if is_schema_or_metadata_url(url) or is_static_asset_url(url) or is_useless_page_url(url):
            return False

        return True

    def _is_useful_page_candidate(self, url: str, link_text: str | None = None) -> bool:
        text = unquote(f"{url} {link_text or ''}".lower())

        if self._is_image_url(text):
            return False

        return any(keyword in text for keyword in self.DOCUMENT_HOLDER_KEYWORDS)

    def _has_direct_document_extension(self, url: str) -> bool:
        ext = Path(urlparse(url).path).suffix.lower().lstrip(".")

        if not ext:
            return False

        if ext in self.IMAGE_EXTENSIONS:
            return False

        return ext in set(settings.allowed_file_types_list)

    def _is_image_url(self, url: str | None) -> bool:
        if not url:
            return False

        path = urlparse(str(url).lower()).path
        ext = Path(path).suffix.lower().lstrip(".")

        return ext in self.IMAGE_EXTENSIONS

    def _is_image_file_type(self, file_type: Any) -> bool:
        if not file_type:
            return False

        return str(file_type).lower().lstrip(".") in self.IMAGE_EXTENSIONS

    def _is_image_content_type(self, content_type: Any) -> bool:
        if not content_type:
            return False

        ct = str(content_type).lower().split(";")[0].strip()

        return ct.startswith("image/") or ct in self.IMAGE_CONTENT_TYPES

    def _safe_label(self, text: str | None) -> str:
        text = unquote(text or "").strip().lower() or "document"
        text = re.sub(r"[^a-z0-9]+", "_", text)
        text = re.sub(r"_+", "_", text).strip("_")

        return text or "document"

    def _record_link_decision(
        self,
        summary: dict[str, Any],
        *,
        url: str,
        parent_url: str,
        depth: int,
        decision: str,
        reason: str,
        link_text: str | None,
    ) -> None:
        summary["link_decisions_total"] += 1

        if len(summary["link_decisions_sample"]) >= self.MAX_LINK_DECISIONS_IN_SUMMARY:
            summary["link_decisions_truncated"] = True
            return

        summary["link_decisions_sample"].append(
            {
                "url": url,
                "parentUrl": parent_url,
                "depth": depth,
                "decision": decision,
                "reason": reason,
                "linkText": link_text,
            }
        )

    async def _get_page_with_retries(
        self,
        client: httpx.AsyncClient,
        url: str,
    ) -> httpx.Response | None:
        last: httpx.Response | None = None
        retry_count = max(1, int(settings.http_retry_count))

        for attempt in range(1, retry_count + 1):
            try:
                response = await client.get(url)
                last = response

                if response.status_code == 429:
                    wait = self._retry_after_seconds(response, attempt)
                    logger.warning(
                        "429 page rate limit url=%s attempt=%s wait=%ss",
                        url,
                        attempt,
                        wait,
                    )
                    await asyncio.sleep(wait)
                    continue

                if response.status_code in {500, 502, 503, 504}:
                    await asyncio.sleep(
                        min(
                            settings.http_retry_backoff_seconds * attempt,
                            self.MAX_RETRY_WAIT_SECONDS,
                        )
                    )
                    continue

                return response

            except httpx.HTTPError as exc:
                logger.warning(
                    "Page request failed attempt=%s url=%s error=%s",
                    attempt,
                    url,
                    exc,
                )
                await asyncio.sleep(
                    min(
                        settings.http_retry_backoff_seconds * attempt,
                        self.MAX_RETRY_WAIT_SECONDS,
                    )
                )

        return last

    @staticmethod
    def _retry_after_seconds(response: httpx.Response, attempt: int) -> float:
        retry_after = response.headers.get("retry-after")
        max_wait = WebsiteCrawlerAgent.MAX_RETRY_WAIT_SECONDS

        if retry_after:
            try:
                return min(float(retry_after), max_wait)
            except ValueError:
                pass

        return min(
            settings.rate_limit_sleep_seconds + settings.http_retry_backoff_seconds * attempt,
            max_wait,
        )

    @staticmethod
    def _json_safe(value: Any) -> Any:
        if value is None or isinstance(value, (str, int, float, bool)):
            return value

        if is_dataclass(value):
            return WebsiteCrawlerAgent._json_safe(asdict(value))

        if isinstance(value, Path):
            return str(value).replace("\\", "/")

        if isinstance(value, bytes):
            return value.decode("utf-8", errors="ignore")

        if isinstance(value, dict):
            return {
                str(k): WebsiteCrawlerAgent._json_safe(v)
                for k, v in value.items()
            }

        if isinstance(value, (list, tuple)):
            return [WebsiteCrawlerAgent._json_safe(v) for v in value]

        if isinstance(value, set):
            return [
                WebsiteCrawlerAgent._json_safe(v)
                for v in sorted(value, key=str)
            ]

        return str(value)

    @staticmethod
    def _page_headers() -> dict[str, str]:
        return {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0 Safari/537.36"
            ),
            "Accept": (
                "text/html,application/xhtml+xml,application/xml;q=0.9,"
                "application/pdf,application/msword,"
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document,"
                "application/vnd.ms-excel,"
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,"
                "application/zip,*/*;q=0.8"
            ),
            "Accept-Language": "en-GB,en;q=0.9",
            "Connection": "keep-alive",
        }