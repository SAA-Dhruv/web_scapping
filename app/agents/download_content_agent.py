
        
        
        
# from __future__ import annotations

# import asyncio
# import json
# import re
# import zipfile
# from pathlib import Path
# from typing import Any
# from datetime import datetime, timezone

# from bson import ObjectId

# import httpx

# from app.core.config import settings
# from app.services.mongo_service import mongo_service
# from app.utils.log import setup_logger
# from app.utils.url_utils import (
#     content_type_to_extension,
#     extension_from_url,
#     filename_from_content_disposition,
#     filename_from_url,
#     is_discovery_payload_url,
#     is_probably_html,
#     is_schema_or_metadata_url,
#     normalize_url,
#     safe_filename,
#     safe_label,
#     should_never_save_as_document,
# )

# logger = setup_logger(__name__)


# class DownloadContentAgent:
#     """
#     Generic Website File Collector downloader.

#     Rules:
#     - Tender keyword verification nahi hogi.
#     - All valid files download honge.
#     - Allowed: pdf, doc, docx, xls, xlsx, csv, ppt, pptx, zip, rtf, odt, ods, png, jpg, jpeg
#     - Blocked: json, txt, xml, css, js, font, video, html
#     - ZIP parent archive record MongoDB me save hoga.
#     - ZIP ke andar wali files child extracted_file record ke form me MongoDB me save hongi.
#     - urlHash/fileHash/isDuplicate abhi use nahi kar rahe.
#     """

#     MAX_RETRY_WAIT_SECONDS = 10.0

#     def __init__(self) -> None:
#         self.output_root = Path(settings.output_documents_dir)
#         self.output_root.mkdir(parents=True, exist_ok=True)

#         self.save_extensions = {
#             f".{item.lower().lstrip('.')}"
#             for item in settings.allowed_file_types_list
#         }

#         self.block_extensions = {
#             ".json",
#             ".txt",
#             ".xml",
#             ".xsd",
#             ".xslt",
#             ".html",
#             ".htm",
#             ".css",
#             ".js",
#             ".mjs",
#             ".map",
#             ".ico",
#             ".gif",
#             ".svg",
#             ".webp",
#             ".woff",
#             ".woff2",
#             ".ttf",
#             ".eot",
#             ".otf",
#             ".mp4",
#             ".mp3",
#             ".webm",
#             ".avi",
#             ".mov",
#             ".exe",
#             ".dll",
#             ".bin",
#         }

#     async def process_candidate_url(
#         self,
#         *,
#         client: httpx.AsyncClient,
#         url: str,
#         process_id: str | None = None,
#         run_id: str | None = None,
#         base_url: str | None = None,
#         parent_url: str | None = None,
#         child_url: str | None = None,
#         link_text: str | None = None,
#         document_label: str | None = None,
#         depth: int = 1,
#         created_by: str | None = None,
#         crawl_id: str | None = None,
#         source_page_url: str | None = None,
#         notice_id: str | None = None,
#         notice_text: str = "",
#     ) -> dict[str, Any]:
#         """
#         Download one candidate URL and save local file + MongoDB record.

#         New hierarchy:
#         baseUrl -> parentUrl -> childUrl
#         """

#         run_id = run_id or crawl_id or "RUN-UNKNOWN"
#         process_id = process_id or "PROCESS-UNKNOWN"

#         parent_url = parent_url or source_page_url or base_url or ""
#         base_url = base_url or parent_url
#         child_url = child_url or url

#         normalized_child_url = normalize_url(child_url, base_url=parent_url)

#         if not normalized_child_url:
#             return self._skipped(child_url, "empty_or_invalid_url")

#         document_url = normalized_child_url

#         if is_schema_or_metadata_url(document_url):
#             return self._skipped(document_url, "schema_or_metadata_blocked")

#         if should_never_save_as_document(document_url):
#             if not is_discovery_payload_url(document_url, notice_id=notice_id):
#                 return self._skipped(document_url, "blocked_output_type")

#         if is_discovery_payload_url(document_url, notice_id=notice_id):
#             return await self._process_discovery_payload(
#                 client=client,
#                 url=document_url,
#                 source_page_url=parent_url,
#                 notice_id=notice_id,
#             )

#         await asyncio.sleep(getattr(settings, "download_delay_seconds", 0))

#         response = await self._get_with_retries(
#             client=client,
#             url=document_url,
#             source_page_url=parent_url,
#         )

#         if response is None:
#             return self._skipped(document_url, "request_failed")

#         if response.status_code >= 400:
#             return self._skipped(document_url, f"http_{response.status_code}")

#         content = response.content or b""

#         if not content:
#             return self._skipped(document_url, "empty_response")

#         max_size = getattr(settings, "max_file_size_bytes", 80 * 1024 * 1024)

#         if len(content) > max_size:
#             return self._skipped(document_url, "file_too_large")

#         content_type = response.headers.get("content-type", "").lower()
#         content_disposition = response.headers.get("content-disposition", "")

#         if is_probably_html(content_type, content):
#             return self._rejected(document_url, "html_or_error_page_not_file")

#         file_type = self.detect_file_type(
#             url=str(response.url),
#             content_type=content_type,
#             content_disposition=content_disposition,
#             content=content,
#         )

#         if not file_type:
#             return self._skipped(document_url, "unsupported_file_type")

#         file_type = file_type.lower().lstrip(".")
#         ext = f".{file_type}"

#         if ext in self.block_extensions:
#             return self._skipped(document_url, f"blocked_extension:{ext}")

#         if ext not in self.save_extensions:
#             return self._skipped(document_url, f"unsupported_extension:{ext}")

#         if should_never_save_as_document(document_url, file_type):
#             return self._skipped(document_url, f"blocked_output_file_type:{file_type}")

#         original_filename = (
#             filename_from_content_disposition(content_disposition)
#             or filename_from_url(str(response.url))
#             or filename_from_url(document_url)
#             or f"document.{file_type}"
#         )

#         original_filename = safe_filename(
#             original_filename,
#             fallback=f"document.{file_type}",
#         )

#         if "." not in original_filename:
#             original_filename = f"{original_filename}.{file_type}"

#         if not link_text:
#             link_text = self._label_from_filename(original_filename)

#         document_label = document_label or safe_label(link_text)

#         return await self._save_document(
#             process_id=process_id,
#             run_id=run_id,
#             base_url=base_url,
#             parent_url=parent_url,
#             child_url=normalized_child_url,
#             document_url=str(response.url),
#             link_text=link_text,
#             document_label=document_label,
#             depth=depth,
#             created_by=created_by,
#             filename=original_filename,
#             file_type=file_type,
#             content=content,
#             content_type=content_type,
#             content_disposition=content_disposition,
#         )

#     async def _save_document(
#         self,
#         *,
#         process_id: str,
#         run_id: str,
#         base_url: str,
#         parent_url: str,
#         child_url: str,
#         document_url: str,
#         link_text: str | None,
#         document_label: str | None,
#         depth: int,
#         created_by: str | None,
#         filename: str,
#         file_type: str,
#         content: bytes,
#         content_type: str,
#         content_disposition: str,
#     ) -> dict[str, Any]:
#         output_dir = self.output_root / run_id
#         output_dir.mkdir(parents=True, exist_ok=True)

#         safe_name = safe_filename(filename, fallback=f"document.{file_type}")

#         if "." not in safe_name:
#             safe_name = f"{safe_name}.{file_type}"

#         output_path = self._unique_path(output_dir / safe_name)
#         output_path.write_bytes(content)

#         local_path = str(output_path).replace("\\", "/")
#         file_size_bytes = len(content)

#         is_archive = file_type == "zip"
#         record_type = "archive" if is_archive else "document"

#         extracted_files: list[dict[str, Any]] = []
#         unzipped = False

#         # Important:
#         # Archive parent record must be inserted BEFORE extraction,
#         # so extracted child records can store parentArchiveId.
#         if is_archive and settings.unzip_downloaded_archives:
#             extraction_status = "pending"
#         elif is_archive:
#             extraction_status = "disabled"
#         else:
#             extraction_status = "not_required"

#         mongo_record = mongo_service.build_base_document_record(
#             process_id=process_id,
#             run_id=run_id,
#             base_url=base_url,
#             parent_url=parent_url,
#             child_url=child_url,
#             document_url=document_url,
#             link_text=link_text,
#             document_label=document_label,
#             depth=depth,
#             record_type=record_type,
#             file_name=output_path.name,
#             file_type=file_type,
#             content_type=content_type,
#             file_size_bytes=file_size_bytes,
#             local_path=local_path,
#             is_archive=is_archive,
#             is_extracted_from_archive=False,
#             download_status="success",
#             extraction_status=extraction_status,
#             error_message=None,
#             created_by=created_by,
#             extra_fields={
#                 "contentDisposition": content_disposition or None,
#             },
#         )

#         mongo_record_id = await mongo_service.insert_document_record(mongo_record)

#         if is_archive and settings.unzip_downloaded_archives:
#             extracted_files = await self._extract_zip(
#                 zip_path=output_path,
#                 process_id=process_id,
#                 run_id=run_id,
#                 base_url=base_url,
#                 parent_url=parent_url,
#                 child_url=child_url,
#                 document_url=document_url,
#                 link_text=link_text,
#                 document_label=document_label,
#                 depth=depth,
#                 created_by=created_by,
#                 parent_archive_id=mongo_record_id,
#                 parent_archive_file_name=output_path.name,
#                 parent_archive_url=document_url,
#                 parent_archive_local_path=local_path,
#             )

#             unzipped = any(item.get("status") == "extracted" for item in extracted_files)
#             extraction_status = "success" if unzipped else "failed_or_no_valid_files"

#             await self._update_archive_extraction_status(
#                 mongo_record_id=mongo_record_id,
#                 extraction_status=extraction_status,
#             )

#         result: dict[str, Any] = {
#             "status": "downloaded",
#             "recordType": record_type,
#             "mongoRecordId": mongo_record_id,
#             "processId": process_id,
#             "runId": run_id,
#             "baseUrl": base_url,
#             "parentUrl": parent_url,
#             "childUrl": child_url,
#             "documentUrl": document_url,
#             "linkText": link_text,
#             "documentLabel": document_label,
#             "depth": depth,
#             "filename": output_path.name,
#             "file_type": file_type,
#             "content_type": content_type,
#             "output_file_path": local_path,
#             "file_size_bytes": file_size_bytes,
#             "isArchive": is_archive,
#             "isExtractedFromArchive": False,
#             "extractionStatus": extraction_status,
#             "unzipped": unzipped,
#             "extracted_files": extracted_files,
#         }

#         logger.info("Saved file: %s", output_path)
#         return result

#     async def _extract_zip(
#         self,
#         *,
#         zip_path: Path,
#         process_id: str,
#         run_id: str,
#         base_url: str,
#         parent_url: str,
#         child_url: str,
#         document_url: str,
#         link_text: str | None,
#         document_label: str | None,
#         depth: int,
#         created_by: str | None,
#         parent_archive_id: str | None,
#         parent_archive_file_name: str,
#         parent_archive_url: str,
#         parent_archive_local_path: str,
#     ) -> list[dict[str, Any]]:
#         extracted: list[dict[str, Any]] = []

#         extract_dir = self.output_root / run_id / f"unzipped_{zip_path.stem[:80]}"
#         extract_dir.mkdir(parents=True, exist_ok=True)

#         try:
#             with zipfile.ZipFile(zip_path, "r") as zf:
#                 members = [member for member in zf.infolist() if not member.is_dir()]
#                 total_size = 0

#                 for member in members[: settings.max_zip_extract_files]:
#                     original_inside_path = member.filename.replace("\\", "/")
#                     inner_name = Path(original_inside_path).name
#                     inner_name = safe_filename(inner_name, fallback="unzipped_file")

#                     file_type = Path(inner_name).suffix.lower().lstrip(".")

#                     if not file_type:
#                         extracted.append(
#                             {
#                                 "status": "skipped",
#                                 "filename": original_inside_path,
#                                 "reason": "missing_extension",
#                             }
#                         )
#                         continue

#                     ext = f".{file_type}"

#                     if ext in self.block_extensions:
#                         extracted.append(
#                             {
#                                 "status": "skipped",
#                                 "filename": original_inside_path,
#                                 "reason": f"blocked_extension:{ext}",
#                             }
#                         )
#                         continue

#                     if ext not in self.save_extensions:
#                         extracted.append(
#                             {
#                                 "status": "skipped",
#                                 "filename": original_inside_path,
#                                 "reason": f"unsupported_extension:{ext}",
#                             }
#                         )
#                         continue

#                     total_size += max(member.file_size, 0)

#                     if total_size > settings.max_zip_extract_total_bytes:
#                         extracted.append(
#                             {
#                                 "status": "skipped",
#                                 "filename": original_inside_path,
#                                 "reason": "zip_total_size_limit",
#                             }
#                         )
#                         break

#                     try:
#                         data = zf.read(member)
#                     except Exception as exc:
#                         extracted.append(
#                             {
#                                 "status": "skipped",
#                                 "filename": original_inside_path,
#                                 "reason": f"zip_read_error:{exc}",
#                             }
#                         )
#                         continue

#                     if not data:
#                         extracted.append(
#                             {
#                                 "status": "skipped",
#                                 "filename": original_inside_path,
#                                 "reason": "empty_file",
#                             }
#                         )
#                         continue

#                     if len(data) > settings.max_file_size_bytes:
#                         extracted.append(
#                             {
#                                 "status": "skipped",
#                                 "filename": original_inside_path,
#                                 "reason": "zip_inner_file_too_large",
#                             }
#                         )
#                         continue

#                     if is_probably_html("", data):
#                         extracted.append(
#                             {
#                                 "status": "rejected",
#                                 "filename": original_inside_path,
#                                 "reason": "zip_inner_html_or_error_page",
#                             }
#                         )
#                         continue

#                     out_path = self._unique_path(extract_dir / inner_name)
#                     out_path.write_bytes(data)

#                     local_path = str(out_path).replace("\\", "/")
#                     content_type = self._content_type_from_extension(file_type)

#                     is_inner_archive = file_type == "zip"
#                     extraction_status = (
#                         "not_extracted_nested_archive"
#                         if is_inner_archive
#                         else "success"
#                     )

#                     child_record = mongo_service.build_base_document_record(
#                         process_id=process_id,
#                         run_id=run_id,
#                         base_url=base_url,
#                         parent_url=parent_url,
#                         child_url=child_url,
#                         document_url=document_url,
#                         link_text=link_text,
#                         document_label=document_label,
#                         depth=depth,
#                         record_type="extracted_file",
#                         file_name=out_path.name,
#                         file_type=file_type,
#                         content_type=content_type,
#                         file_size_bytes=len(data),
#                         local_path=local_path,
#                         is_archive=is_inner_archive,
#                         is_extracted_from_archive=True,
#                         download_status="success",
#                         extraction_status=extraction_status,
#                         error_message=None,
#                         created_by=created_by,
#                         extra_fields={
#                             "parentArchiveId": parent_archive_id,
#                             "parentArchiveFileName": parent_archive_file_name,
#                             "parentArchiveUrl": parent_archive_url,
#                             "parentArchiveLocalPath": parent_archive_local_path,
#                             "originalInsidePath": original_inside_path,
#                         },
#                     )

#                     mongo_record_id = await mongo_service.insert_document_record(child_record)

#                     # WebsiteExtractedFiles collection me only 3 fields jayenge:
#                     # fileName, filePath, websiteDocumentId.
#                     if mongo_record_id:
#                         await mongo_service.insert_extracted_file_reference(
#                             file_name=out_path.name,
#                             file_path=local_path,
#                             website_document_id=mongo_record_id,
#                         )

#                     extracted.append(
#                         {
#                             "status": "extracted",
#                             "recordType": "extracted_file",
#                             "mongoRecordId": mongo_record_id,
#                             "filename": out_path.name,
#                             "originalInsidePath": original_inside_path,
#                             "file_type": file_type,
#                             "content_type": content_type,
#                             "output_file_path": local_path,
#                             "file_size_bytes": len(data),
#                             "parentArchiveId": parent_archive_id,
#                             "parentArchiveFileName": parent_archive_file_name,
#                             "parentArchiveUrl": parent_archive_url,
#                             "parentArchiveLocalPath": parent_archive_local_path,
#                             "isArchive": is_inner_archive,
#                             "isExtractedFromArchive": True,
#                             "extractionStatus": extraction_status,
#                         }
#                     )

#         except zipfile.BadZipFile:
#             extracted.append(
#                 {
#                     "status": "failed",
#                     "filename": zip_path.name,
#                     "reason": "bad_zip_file",
#                 }
#             )

#         except Exception as exc:
#             extracted.append(
#                 {
#                     "status": "failed",
#                     "filename": zip_path.name,
#                     "reason": f"zip_extract_error:{exc}",
#                 }
#             )

#         return extracted

#     async def _update_archive_extraction_status(
#         self,
#         *,
#         mongo_record_id: str | None,
#         extraction_status: str,
#     ) -> None:
#         """
#         Parent archive record is inserted before ZIP extraction.
#         After extraction finishes, update only its extractionStatus.
#         This keeps parentArchiveId available for child records.
#         """
#         if not mongo_record_id:
#             return

#         if not getattr(mongo_service, "enabled", False):
#             return

#         if mongo_service.documents_collection is None:
#             return

#         try:
#             await mongo_service.documents_collection.update_one(
#                 {"_id": ObjectId(mongo_record_id)},
#                 {
#                     "$set": {
#                         "extractionStatus": extraction_status,
#                         "modifiedDate": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
#                     }
#                 },
#             )
#         except Exception as exc:
#             logger.exception(
#                 "Failed to update archive extractionStatus in MongoDB: id=%s error=%s",
#                 mongo_record_id,
#                 exc,
#             )

#     async def _get_with_retries(
#         self,
#         *,
#         client: httpx.AsyncClient,
#         url: str,
#         source_page_url: str,
#     ) -> httpx.Response | None:
#         last: httpx.Response | None = None

#         for attempt in range(1, settings.http_retry_count + 1):
#             try:
#                 response = await client.get(
#                     url,
#                     headers=self._download_headers(source_page_url),
#                     timeout=settings.download_timeout_seconds,
#                     follow_redirects=True,
#                 )

#                 last = response

#                 if response.status_code == 429:
#                     wait = self._retry_after_seconds(response, attempt)
#                     logger.warning(
#                         "429 download rate limit url=%s attempt=%s/%s wait=%ss",
#                         url,
#                         attempt,
#                         settings.http_retry_count,
#                         wait,
#                     )
#                     await asyncio.sleep(wait)
#                     continue

#                 if response.status_code in {500, 502, 503, 504}:
#                     wait = min(
#                         settings.http_retry_backoff_seconds * attempt,
#                         self.MAX_RETRY_WAIT_SECONDS,
#                     )
#                     logger.warning(
#                         "Server error status=%s url=%s attempt=%s wait=%ss",
#                         response.status_code,
#                         url,
#                         attempt,
#                         wait,
#                     )
#                     await asyncio.sleep(wait)
#                     continue

#                 return response

#             except httpx.HTTPError as exc:
#                 wait = min(
#                     settings.http_retry_backoff_seconds * attempt,
#                     self.MAX_RETRY_WAIT_SECONDS,
#                 )
#                 logger.warning(
#                     "Download request failed attempt=%s url=%s error=%s wait=%ss",
#                     attempt,
#                     url,
#                     exc,
#                     wait,
#                 )
#                 await asyncio.sleep(wait)

#         return last

#     @staticmethod
#     def _retry_after_seconds(response: httpx.Response, attempt: int) -> float:
#         retry_after = response.headers.get("retry-after")
#         max_wait = DownloadContentAgent.MAX_RETRY_WAIT_SECONDS

#         if retry_after:
#             try:
#                 return min(float(retry_after), max_wait)
#             except ValueError:
#                 pass

#         return min(
#             settings.rate_limit_sleep_seconds + settings.http_retry_backoff_seconds * attempt,
#             max_wait,
#         )

#     async def _process_discovery_payload(
#         self,
#         *,
#         client: httpx.AsyncClient,
#         url: str,
#         source_page_url: str,
#         notice_id: str | None,
#     ) -> dict[str, Any]:
#         if not getattr(settings, "process_ocds_discovery_payload", False):
#             return self._skipped(url, "discovery_payload_disabled")

#         response = await self._get_with_retries(
#             client=client,
#             url=url,
#             source_page_url=source_page_url,
#         )

#         if response is None:
#             return self._skipped(url, "discovery_payload_request_failed")

#         if response.status_code >= 400:
#             return self._skipped(url, f"discovery_payload_http_{response.status_code}")

#         try:
#             data = response.json()
#         except Exception:
#             try:
#                 data = json.loads(response.text)
#             except Exception:
#                 return self._skipped(url, "invalid_discovery_payload_json")

#         discovered_urls = self._extract_document_urls_from_json(data, base_url=url)

#         return {
#             "status": "discovery_payload_processed",
#             "url": url,
#             "source_page_url": source_page_url,
#             "discovered_urls": discovered_urls,
#             "count": len(discovered_urls),
#         }

#     def _extract_document_urls_from_json(self, data: Any, *, base_url: str) -> list[str]:
#         found: list[str] = []
#         seen: set[str] = set()

#         def add(raw: Any) -> None:
#             if not raw:
#                 return

#             value = str(raw).strip().rstrip(".,);]}")

#             if not value:
#                 return

#             absolute = normalize_url(value, base_url=base_url)

#             if not absolute or absolute in seen:
#                 return

#             if is_schema_or_metadata_url(absolute):
#                 return

#             if should_never_save_as_document(absolute):
#                 return

#             file_type = extension_from_url(absolute)

#             if not file_type:
#                 return

#             if file_type.lower() not in settings.allowed_file_types_list:
#                 return

#             seen.add(absolute)
#             found.append(absolute)

#         def walk(node: Any) -> None:
#             if isinstance(node, dict):
#                 for key, value in node.items():
#                     key_lower = str(key).lower()

#                     if key_lower in {
#                         "extensions",
#                         "dependencies",
#                         "testdependencies",
#                         "schemas",
#                         "codelists",
#                         "documentationurl",
#                         "profile",
#                         "publisher",
#                         "license",
#                     }:
#                         continue

#                     if key_lower in {
#                         "url",
#                         "downloadurl",
#                         "documenturl",
#                         "attachmenturl",
#                         "href",
#                         "src",
#                     }:
#                         add(value)

#                     walk(value)

#             elif isinstance(node, list):
#                 for item in node:
#                     walk(item)

#         walk(data)

#         return found[: getattr(settings, "max_download_candidates", 500)]

#     @staticmethod
#     def detect_file_type(
#         url: str,
#         content_type: str,
#         content_disposition: str | None,
#         content: bytes,
#     ) -> str | None:
#         cd_name = filename_from_content_disposition(content_disposition)

#         if cd_name and "." in cd_name:
#             return cd_name.rsplit(".", 1)[-1].lower()

#         content_type_ext = content_type_to_extension(content_type)

#         if content_type_ext:
#             return content_type_ext.lower()

#         url_ext = extension_from_url(url)

#         if url_ext:
#             return url_ext.lower()

#         head = content[:100].lstrip()

#         if head.startswith(b"%PDF"):
#             return "pdf"

#         if head.startswith(b"PK\x03\x04"):
#             return "zip"

#         if head.startswith(b"\x89PNG\r\n\x1a\n"):
#             return "png"

#         if head.startswith(b"\xff\xd8\xff"):
#             return "jpg"

#         return None

#     @staticmethod
#     def _content_type_from_extension(file_type: str | None) -> str | None:
#         if not file_type:
#             return None

#         ext = file_type.lower().lstrip(".")

#         mapping = {
#             "pdf": "application/pdf",
#             "doc": "application/msword",
#             "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
#             "xls": "application/vnd.ms-excel",
#             "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
#             "csv": "text/csv",
#             "zip": "application/zip",
#             "ppt": "application/vnd.ms-powerpoint",
#             "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
#             "rtf": "application/rtf",
#             "odt": "application/vnd.oasis.opendocument.text",
#             "ods": "application/vnd.oasis.opendocument.spreadsheet",
#             "png": "image/png",
#             "jpg": "image/jpeg",
#             "jpeg": "image/jpeg",
#         }

#         return mapping.get(ext)

#     @staticmethod
#     def _label_from_filename(filename: str | None) -> str:
#         if not filename:
#             return "document"

#         name = Path(filename).stem
#         name = re.sub(r"[_\-]+", " ", name).strip()

#         return name or "document"

#     @staticmethod
#     def _unique_path(path: Path) -> Path:
#         if not path.exists():
#             return path

#         stem = path.stem
#         suffix = path.suffix
#         parent = path.parent
#         counter = 1

#         while True:
#             candidate = parent / f"{stem}_{counter}{suffix}"

#             if not candidate.exists():
#                 return candidate

#             counter += 1

#     @staticmethod
#     def _download_headers(source_page_url: str) -> dict[str, str]:
#         return {
#             "User-Agent": (
#                 "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
#                 "AppleWebKit/537.36 (KHTML, like Gecko) "
#                 "Chrome/124.0 Safari/537.36"
#             ),
#             "Accept": (
#                 "application/pdf,"
#                 "application/octet-stream,"
#                 "application/zip,"
#                 "application/msword,"
#                 "application/vnd.openxmlformats-officedocument.wordprocessingml.document,"
#                 "application/vnd.ms-excel,"
#                 "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,"
#                 "application/vnd.ms-powerpoint,"
#                 "application/vnd.openxmlformats-officedocument.presentationml.presentation,"
#                 "text/csv,"
#                 "image/png,"
#                 "image/jpeg,"
#                 "*/*;q=0.7"
#             ),
#             "Accept-Language": "en-GB,en;q=0.9",
#             "Referer": source_page_url,
#             "Connection": "keep-alive",
#         }

#     @staticmethod
#     def _skipped(url: str | None, reason: str) -> dict[str, Any]:
#         logger.info("Skipped file: %s reason=%s", url, reason)
#         return {
#             "status": "skipped",
#             "url": url,
#             "reason": reason,
#         }

#     @staticmethod
#     def _rejected(url: str | None, reason: str) -> dict[str, Any]:
#         logger.info("Rejected file: %s reason=%s", url, reason)
#         return {
#             "status": "rejected",
#             "url": url,
#             "reason": reason,
#         }
 
        
        
        
        
# from __future__ import annotations

# import asyncio
# import json
# import re
# import zipfile
# from pathlib import Path
# from typing import Any
# from datetime import datetime, timezone

# from bson import ObjectId

# import httpx

# from app.core.config import settings
# from app.services.mongo_service import mongo_service
# from app.utils.log import setup_logger
# from app.utils.enterprise_logger import send_enterprise_log_async
# from app.utils.url_utils import (
#     content_type_to_extension,
#     extension_from_url,
#     filename_from_content_disposition,
#     filename_from_url,
#     is_discovery_payload_url,
#     is_probably_html,
#     is_schema_or_metadata_url,
#     normalize_url,
#     safe_filename,
#     safe_label,
#     should_never_save_as_document,
# )

# logger = setup_logger(__name__)


# class DownloadContentAgent:
#     """
#     Generic Website File Collector downloader.

    
#     """

#     MAX_RETRY_WAIT_SECONDS = 10.0

#     def __init__(self) -> None:
#         self.output_root = Path(settings.output_documents_dir)
#         self.output_root.mkdir(parents=True, exist_ok=True)

#         self.save_extensions = {
#             f".{item.lower().lstrip('.')}"
#             for item in settings.allowed_file_types_list
#         }

#         self.block_extensions = {
#             ".json",
#             ".txt",
#             ".xml",
#             ".xsd",
#             ".xslt",
#             ".html",
#             ".htm",
#             ".css",
#             ".js",
#             ".mjs",
#             ".map",
#             ".ico",
#             ".gif",
#             ".svg",
#             ".webp",
#             ".woff",
#             ".woff2",
#             ".ttf",
#             ".eot",
#             ".otf",
#             ".mp4",
#             ".mp3",
#             ".webm",
#             ".avi",
#             ".mov",
#             ".exe",
#             ".dll",
#             ".bin",
#         }

#     async def process_candidate_url(
#         self,
#         *,
#         client: httpx.AsyncClient,
#         url: str,
#         process_id: str | None = None,
#         run_id: str | None = None,
#         base_url: str | None = None,
#         parent_url: str | None = None,
#         child_url: str | None = None,
#         link_text: str | None = None,
#         document_label: str | None = None,
#         depth: int = 1,
#         created_by: str | None = None,
#         crawl_id: str | None = None,
#         source_page_url: str | None = None,
#         notice_id: str | None = None,
#         notice_text: str = "",
#     ) -> dict[str, Any]:
#         """
#         Download one candidate URL and save local file + MongoDB record.

#         New hierarchy:
#         baseUrl -> parentUrl -> childUrl
#         """

#         run_id = run_id or crawl_id or "RUN-UNKNOWN"
#         process_id = process_id or "PROCESS-UNKNOWN"

#         parent_url = parent_url or source_page_url or base_url or ""
#         base_url = base_url or parent_url
#         child_url = child_url or url

#         normalized_child_url = normalize_url(child_url, base_url=parent_url)

#         if not normalized_child_url:
#             return self._skipped(child_url, "empty_or_invalid_url")

#         document_url = normalized_child_url

#         if is_schema_or_metadata_url(document_url):
#             return self._skipped(document_url, "schema_or_metadata_blocked")

#         if should_never_save_as_document(document_url):
#             if not is_discovery_payload_url(document_url, notice_id=notice_id):
#                 return self._skipped(document_url, "blocked_output_type")

#         if is_discovery_payload_url(document_url, notice_id=notice_id):
#             return await self._process_discovery_payload(
#                 client=client,
#                 url=document_url,
#                 source_page_url=parent_url,
#                 notice_id=notice_id,
#             )

#         await send_enterprise_log_async(
#             message="Document download started.",
#             event_type="document_download_started",
#             source_module="download_content_agent.process_candidate_url",
#             is_success=True,
#             payload={
#                 "processId": process_id,
#                 "runId": run_id,
#                 "baseUrl": base_url,
#                 "parentUrl": parent_url,
#                 "childUrl": normalized_child_url,
#                 "documentUrl": document_url,
#                 "linkText": link_text,
#                 "documentLabel": document_label,
#                 "depth": depth,
#             },
#             correlation_id=run_id,
#         )

#         await asyncio.sleep(getattr(settings, "download_delay_seconds", 0))

#         response = await self._get_with_retries(
#             client=client,
#             url=document_url,
#             source_page_url=parent_url,
#         )

#         if response is None:
#             return self._skipped(document_url, "request_failed")

#         if response.status_code >= 400:
#             return self._skipped(document_url, f"http_{response.status_code}")

#         content = response.content or b""

#         if not content:
#             return self._skipped(document_url, "empty_response")

#         max_size = getattr(settings, "max_file_size_bytes", 80 * 1024 * 1024)

#         if len(content) > max_size:
#             return self._skipped(document_url, "file_too_large")

#         content_type = response.headers.get("content-type", "").lower()
#         content_disposition = response.headers.get("content-disposition", "")

#         if is_probably_html(content_type, content):
#             return self._rejected(document_url, "html_or_error_page_not_file")

#         file_type = self.detect_file_type(
#             url=str(response.url),
#             content_type=content_type,
#             content_disposition=content_disposition,
#             content=content,
#         )

#         if not file_type:
#             return self._skipped(document_url, "unsupported_file_type")

#         file_type = file_type.lower().lstrip(".")
#         ext = f".{file_type}"

#         if ext in self.block_extensions:
#             return self._skipped(document_url, f"blocked_extension:{ext}")

#         if ext not in self.save_extensions:
#             return self._skipped(document_url, f"unsupported_extension:{ext}")

#         if should_never_save_as_document(document_url, file_type):
#             return self._skipped(document_url, f"blocked_output_file_type:{file_type}")

#         original_filename = (
#             filename_from_content_disposition(content_disposition)
#             or filename_from_url(str(response.url))
#             or filename_from_url(document_url)
#             or f"document.{file_type}"
#         )

#         original_filename = safe_filename(
#             original_filename,
#             fallback=f"document.{file_type}",
#         )

#         if "." not in original_filename:
#             original_filename = f"{original_filename}.{file_type}"

#         if not link_text:
#             link_text = self._label_from_filename(original_filename)

#         document_label = document_label or safe_label(link_text)

#         return await self._save_document(
#             process_id=process_id,
#             run_id=run_id,
#             base_url=base_url,
#             parent_url=parent_url,
#             child_url=normalized_child_url,
#             document_url=str(response.url),
#             link_text=link_text,
#             document_label=document_label,
#             depth=depth,
#             created_by=created_by,
#             filename=original_filename,
#             file_type=file_type,
#             content=content,
#             content_type=content_type,
#             content_disposition=content_disposition,
#         )

#     async def _save_document(
#         self,
#         *,
#         process_id: str,
#         run_id: str,
#         base_url: str,
#         parent_url: str,
#         child_url: str,
#         document_url: str,
#         link_text: str | None,
#         document_label: str | None,
#         depth: int,
#         created_by: str | None,
#         filename: str,
#         file_type: str,
#         content: bytes,
#         content_type: str,
#         content_disposition: str,
#     ) -> dict[str, Any]:
#         output_dir = self.output_root / run_id
#         output_dir.mkdir(parents=True, exist_ok=True)

#         safe_name = safe_filename(filename, fallback=f"document.{file_type}")

#         if "." not in safe_name:
#             safe_name = f"{safe_name}.{file_type}"

#         output_path = self._unique_path(output_dir / safe_name)
#         output_path.write_bytes(content)

#         local_path = str(output_path).replace("\\", "/")
#         file_size_bytes = len(content)

#         is_archive = file_type == "zip"
#         record_type = "archive" if is_archive else "document"

#         extracted_files: list[dict[str, Any]] = []
#         unzipped = False

#         # Important:
#         # Archive parent record must be inserted BEFORE extraction,
#         # so extracted child records can store parentArchiveId.
#         if is_archive and settings.unzip_downloaded_archives:
#             extraction_status = "pending"
#         elif is_archive:
#             extraction_status = "disabled"
#         else:
#             extraction_status = "not_required"

#         mongo_record = mongo_service.build_base_document_record(
#             process_id=process_id,
#             run_id=run_id,
#             base_url=base_url,
#             parent_url=parent_url,
#             child_url=child_url,
#             document_url=document_url,
#             link_text=link_text,
#             document_label=document_label,
#             depth=depth,
#             record_type=record_type,
#             file_name=output_path.name,
#             file_type=file_type,
#             content_type=content_type,
#             file_size_bytes=file_size_bytes,
#             local_path=local_path,
#             is_archive=is_archive,
#             is_extracted_from_archive=False,
#             download_status="success",
#             extraction_status=extraction_status,
#             error_message=None,
#             created_by=created_by,
#             extra_fields={
#                 "contentDisposition": content_disposition or None,
#             },
#         )

#         mongo_record_id = await mongo_service.insert_document_record(mongo_record)

#         await send_enterprise_log_async(
#             message="Document record inserted in WebsiteDocuments.",
#             event_type="archive_parent_inserted" if is_archive else "document_record_inserted",
#             source_module="download_content_agent._save_document",
#             is_success=bool(mongo_record_id),
#             payload={
#                 "processId": process_id,
#                 "runId": run_id,
#                 "websiteDocumentId": mongo_record_id,
#                 "recordType": record_type,
#                 "fileName": output_path.name,
#                 "fileType": file_type,
#                 "localPath": local_path,
#                 "documentUrl": document_url,
#                 "parentUrl": parent_url,
#                 "isArchive": is_archive,
#             },
#             correlation_id=run_id,
#         )

#         if is_archive and settings.unzip_downloaded_archives:
#             await send_enterprise_log_async(
#                 message="Archive extraction started.",
#                 event_type="archive_extraction_started",
#                 source_module="download_content_agent._save_document",
#                 is_success=True,
#                 payload={
#                     "processId": process_id,
#                     "runId": run_id,
#                     "parentArchiveId": mongo_record_id,
#                     "fileName": output_path.name,
#                     "localPath": local_path,
#                     "documentUrl": document_url,
#                 },
#                 correlation_id=run_id,
#             )
#             extracted_files = await self._extract_zip(
#                 zip_path=output_path,
#                 process_id=process_id,
#                 run_id=run_id,
#                 base_url=base_url,
#                 parent_url=parent_url,
#                 child_url=child_url,
#                 document_url=document_url,
#                 link_text=link_text,
#                 document_label=document_label,
#                 depth=depth,
#                 created_by=created_by,
#                 parent_archive_id=mongo_record_id,
#                 parent_archive_file_name=output_path.name,
#                 parent_archive_url=document_url,
#                 parent_archive_local_path=local_path,
#             )

#             unzipped = any(item.get("status") == "extracted" for item in extracted_files)
#             extraction_status = "success" if unzipped else "failed_or_no_valid_files"

#             await self._update_archive_extraction_status(
#                 mongo_record_id=mongo_record_id,
#                 extraction_status=extraction_status,
#             )

#             await send_enterprise_log_async(
#                 message="Archive extraction completed.",
#                 event_type="archive_extraction_completed",
#                 source_module="download_content_agent._save_document",
#                 is_success=unzipped,
#                 payload={
#                     "processId": process_id,
#                     "runId": run_id,
#                     "parentArchiveId": mongo_record_id,
#                     "fileName": output_path.name,
#                     "localPath": local_path,
#                     "documentUrl": document_url,
#                     "extractionStatus": extraction_status,
#                     "extractedCount": len([item for item in extracted_files if item.get("status") == "extracted"]),
#                 },
#                 correlation_id=run_id,
#             )

#         await send_enterprise_log_async(
#             message="Document download completed.",
#             event_type="document_download_success",
#             source_module="download_content_agent._save_document",
#             is_success=True,
#             payload={
#                 "processId": process_id,
#                 "runId": run_id,
#                 "websiteDocumentId": mongo_record_id,
#                 "recordType": record_type,
#                 "fileName": output_path.name,
#                 "fileType": file_type,
#                 "localPath": local_path,
#                 "fileSizeBytes": file_size_bytes,
#                 "documentUrl": document_url,
#                 "isArchive": is_archive,
#                 "extractionStatus": extraction_status,
#             },
#             correlation_id=run_id,
#         )

#         result: dict[str, Any] = {
#             "status": "downloaded",
#             "recordType": record_type,
#             "mongoRecordId": mongo_record_id,
#             "processId": process_id,
#             "runId": run_id,
#             "baseUrl": base_url,
#             "parentUrl": parent_url,
#             "childUrl": child_url,
#             "documentUrl": document_url,
#             "linkText": link_text,
#             "documentLabel": document_label,
#             "depth": depth,
#             "filename": output_path.name,
#             "file_type": file_type,
#             "content_type": content_type,
#             "output_file_path": local_path,
#             "file_size_bytes": file_size_bytes,
#             "isArchive": is_archive,
#             "isExtractedFromArchive": False,
#             "extractionStatus": extraction_status,
#             "unzipped": unzipped,
#             "extracted_files": extracted_files,
#         }

#         logger.info("Saved file: %s", output_path)
#         return result

#     async def _extract_zip(
#         self,
#         *,
#         zip_path: Path,
#         process_id: str,
#         run_id: str,
#         base_url: str,
#         parent_url: str,
#         child_url: str,
#         document_url: str,
#         link_text: str | None,
#         document_label: str | None,
#         depth: int,
#         created_by: str | None,
#         parent_archive_id: str | None,
#         parent_archive_file_name: str,
#         parent_archive_url: str,
#         parent_archive_local_path: str,
#     ) -> list[dict[str, Any]]:
#         extracted: list[dict[str, Any]] = []

#         extract_dir = self.output_root / run_id / f"unzipped_{zip_path.stem[:80]}"
#         extract_dir.mkdir(parents=True, exist_ok=True)

#         try:
#             with zipfile.ZipFile(zip_path, "r") as zf:
#                 members = [member for member in zf.infolist() if not member.is_dir()]
#                 total_size = 0

#                 for member in members[: settings.max_zip_extract_files]:
#                     original_inside_path = member.filename.replace("\\", "/")
#                     inner_name = Path(original_inside_path).name
#                     inner_name = safe_filename(inner_name, fallback="unzipped_file")

#                     file_type = Path(inner_name).suffix.lower().lstrip(".")

#                     if not file_type:
#                         extracted.append(
#                             {
#                                 "status": "skipped",
#                                 "filename": original_inside_path,
#                                 "reason": "missing_extension",
#                             }
#                         )
#                         continue

#                     ext = f".{file_type}"

#                     if ext in self.block_extensions:
#                         extracted.append(
#                             {
#                                 "status": "skipped",
#                                 "filename": original_inside_path,
#                                 "reason": f"blocked_extension:{ext}",
#                             }
#                         )
#                         continue

#                     if ext not in self.save_extensions:
#                         extracted.append(
#                             {
#                                 "status": "skipped",
#                                 "filename": original_inside_path,
#                                 "reason": f"unsupported_extension:{ext}",
#                             }
#                         )
#                         continue

#                     total_size += max(member.file_size, 0)

#                     if total_size > settings.max_zip_extract_total_bytes:
#                         extracted.append(
#                             {
#                                 "status": "skipped",
#                                 "filename": original_inside_path,
#                                 "reason": "zip_total_size_limit",
#                             }
#                         )
#                         break

#                     try:
#                         data = zf.read(member)
#                     except Exception as exc:
#                         extracted.append(
#                             {
#                                 "status": "skipped",
#                                 "filename": original_inside_path,
#                                 "reason": f"zip_read_error:{exc}",
#                             }
#                         )
#                         continue

#                     if not data:
#                         extracted.append(
#                             {
#                                 "status": "skipped",
#                                 "filename": original_inside_path,
#                                 "reason": "empty_file",
#                             }
#                         )
#                         continue

#                     if len(data) > settings.max_file_size_bytes:
#                         extracted.append(
#                             {
#                                 "status": "skipped",
#                                 "filename": original_inside_path,
#                                 "reason": "zip_inner_file_too_large",
#                             }
#                         )
#                         continue

#                     if is_probably_html("", data):
#                         extracted.append(
#                             {
#                                 "status": "rejected",
#                                 "filename": original_inside_path,
#                                 "reason": "zip_inner_html_or_error_page",
#                             }
#                         )
#                         continue

#                     out_path = self._unique_path(extract_dir / inner_name)
#                     out_path.write_bytes(data)

#                     local_path = str(out_path).replace("\\", "/")
#                     content_type = self._content_type_from_extension(file_type)

#                     is_inner_archive = file_type == "zip"
#                     extraction_status = (
#                         "not_extracted_nested_archive"
#                         if is_inner_archive
#                         else "success"
#                     )

#                     child_record = mongo_service.build_base_document_record(
#                         process_id=process_id,
#                         run_id=run_id,
#                         base_url=base_url,
#                         parent_url=parent_url,
#                         child_url=child_url,
#                         document_url=document_url,
#                         link_text=link_text,
#                         document_label=document_label,
#                         depth=depth,
#                         record_type="extracted_file",
#                         file_name=out_path.name,
#                         file_type=file_type,
#                         content_type=content_type,
#                         file_size_bytes=len(data),
#                         local_path=local_path,
#                         is_archive=is_inner_archive,
#                         is_extracted_from_archive=True,
#                         download_status="success",
#                         extraction_status=extraction_status,
#                         error_message=None,
#                         created_by=created_by,
#                         extra_fields={
#                             "parentArchiveId": parent_archive_id,
#                             "parentArchiveFileName": parent_archive_file_name,
#                             "parentArchiveUrl": parent_archive_url,
#                             "parentArchiveLocalPath": parent_archive_local_path,
#                             "originalInsidePath": original_inside_path,
#                         },
#                     )

#                     mongo_record_id = await mongo_service.insert_document_record(child_record)

#                     # WebsiteExtractedFiles collection me only 3 fields jayenge:
#                     # fileName, filePath, websiteDocumentId.
#                     if mongo_record_id:
#                         await send_enterprise_log_async(
#                             message="Extracted file inserted in WebsiteDocuments.",
#                             event_type="extracted_file_inserted",
#                             source_module="download_content_agent._extract_zip",
#                             is_success=True,
#                             payload={
#                                 "processId": process_id,
#                                 "runId": run_id,
#                                 "websiteDocumentId": mongo_record_id,
#                                 "parentArchiveId": parent_archive_id,
#                                 "fileName": out_path.name,
#                                 "filePath": local_path,
#                                 "fileType": file_type,
#                                 "originalInsidePath": original_inside_path,
#                             },
#                             correlation_id=run_id,
#                         )

#                         extracted_reference_id = await mongo_service.insert_extracted_file_reference(
#                             file_name=out_path.name,
#                             file_path=local_path,
#                             website_document_id=mongo_record_id,
#                         )

#                         await send_enterprise_log_async(
#                             message="Extracted file reference inserted in WebsiteExtractedFiles.",
#                             event_type="extracted_file_reference_inserted",
#                             source_module="download_content_agent._extract_zip",
#                             is_success=bool(extracted_reference_id),
#                             payload={
#                                 "fileName": out_path.name,
#                                 "filePath": local_path,
#                                 "websiteDocumentId": mongo_record_id,
#                                 "extractedFileReferenceId": extracted_reference_id,
#                             },
#                             correlation_id=run_id,
#                         )

#                     extracted.append(
#                         {
#                             "status": "extracted",
#                             "recordType": "extracted_file",
#                             "mongoRecordId": mongo_record_id,
#                             "filename": out_path.name,
#                             "originalInsidePath": original_inside_path,
#                             "file_type": file_type,
#                             "content_type": content_type,
#                             "output_file_path": local_path,
#                             "file_size_bytes": len(data),
#                             "parentArchiveId": parent_archive_id,
#                             "parentArchiveFileName": parent_archive_file_name,
#                             "parentArchiveUrl": parent_archive_url,
#                             "parentArchiveLocalPath": parent_archive_local_path,
#                             "isArchive": is_inner_archive,
#                             "isExtractedFromArchive": True,
#                             "extractionStatus": extraction_status,
#                         }
#                     )

#         except zipfile.BadZipFile:
#             extracted.append(
#                 {
#                     "status": "failed",
#                     "filename": zip_path.name,
#                     "reason": "bad_zip_file",
#                 }
#             )

#         except Exception as exc:
#             extracted.append(
#                 {
#                     "status": "failed",
#                     "filename": zip_path.name,
#                     "reason": f"zip_extract_error:{exc}",
#                 }
#             )

#         return extracted

#     async def _update_archive_extraction_status(
#         self,
#         *,
#         mongo_record_id: str | None,
#         extraction_status: str,
#     ) -> None:
#         """
#         Parent archive record is inserted before ZIP extraction.
#         After extraction finishes, update only its extractionStatus.
#         This keeps parentArchiveId available for child records.
#         """
#         if not mongo_record_id:
#             return

#         if not getattr(mongo_service, "enabled", False):
#             return

#         if mongo_service.documents_collection is None:
#             return

#         try:
#             await mongo_service.documents_collection.update_one(
#                 {"_id": ObjectId(mongo_record_id)},
#                 {
#                     "$set": {
#                         "extractionStatus": extraction_status,
#                         "modifiedDate": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
#                     }
#                 },
#             )
#         except Exception as exc:
#             logger.exception(
#                 "Failed to update archive extractionStatus in MongoDB: id=%s error=%s",
#                 mongo_record_id,
#                 exc,
#             )

#     async def _get_with_retries(
#         self,
#         *,
#         client: httpx.AsyncClient,
#         url: str,
#         source_page_url: str,
#     ) -> httpx.Response | None:
#         last: httpx.Response | None = None

#         for attempt in range(1, settings.http_retry_count + 1):
#             try:
#                 response = await client.get(
#                     url,
#                     headers=self._download_headers(source_page_url),
#                     timeout=settings.download_timeout_seconds,
#                     follow_redirects=True,
#                 )

#                 last = response

#                 if response.status_code == 429:
#                     wait = self._retry_after_seconds(response, attempt)
#                     logger.warning(
#                         "429 download rate limit url=%s attempt=%s/%s wait=%ss",
#                         url,
#                         attempt,
#                         settings.http_retry_count,
#                         wait,
#                     )
#                     await asyncio.sleep(wait)
#                     continue

#                 if response.status_code in {500, 502, 503, 504}:
#                     wait = min(
#                         settings.http_retry_backoff_seconds * attempt,
#                         self.MAX_RETRY_WAIT_SECONDS,
#                     )
#                     logger.warning(
#                         "Server error status=%s url=%s attempt=%s wait=%ss",
#                         response.status_code,
#                         url,
#                         attempt,
#                         wait,
#                     )
#                     await asyncio.sleep(wait)
#                     continue

#                 return response

#             except httpx.HTTPError as exc:
#                 wait = min(
#                     settings.http_retry_backoff_seconds * attempt,
#                     self.MAX_RETRY_WAIT_SECONDS,
#                 )
#                 logger.warning(
#                     "Download request failed attempt=%s url=%s error=%s wait=%ss",
#                     attempt,
#                     url,
#                     exc,
#                     wait,
#                 )
#                 await asyncio.sleep(wait)

#         return last

#     @staticmethod
#     def _retry_after_seconds(response: httpx.Response, attempt: int) -> float:
#         retry_after = response.headers.get("retry-after")
#         max_wait = DownloadContentAgent.MAX_RETRY_WAIT_SECONDS

#         if retry_after:
#             try:
#                 return min(float(retry_after), max_wait)
#             except ValueError:
#                 pass

#         return min(
#             settings.rate_limit_sleep_seconds + settings.http_retry_backoff_seconds * attempt,
#             max_wait,
#         )

#     async def _process_discovery_payload(
#         self,
#         *,
#         client: httpx.AsyncClient,
#         url: str,
#         source_page_url: str,
#         notice_id: str | None,
#     ) -> dict[str, Any]:
#         if not getattr(settings, "process_ocds_discovery_payload", False):
#             return self._skipped(url, "discovery_payload_disabled")

#         response = await self._get_with_retries(
#             client=client,
#             url=url,
#             source_page_url=source_page_url,
#         )

#         if response is None:
#             return self._skipped(url, "discovery_payload_request_failed")

#         if response.status_code >= 400:
#             return self._skipped(url, f"discovery_payload_http_{response.status_code}")

#         try:
#             data = response.json()
#         except Exception:
#             try:
#                 data = json.loads(response.text)
#             except Exception:
#                 return self._skipped(url, "invalid_discovery_payload_json")

#         discovered_urls = self._extract_document_urls_from_json(data, base_url=url)

#         return {
#             "status": "discovery_payload_processed",
#             "url": url,
#             "source_page_url": source_page_url,
#             "discovered_urls": discovered_urls,
#             "count": len(discovered_urls),
#         }

#     def _extract_document_urls_from_json(self, data: Any, *, base_url: str) -> list[str]:
#         found: list[str] = []
#         seen: set[str] = set()

#         def add(raw: Any) -> None:
#             if not raw:
#                 return

#             value = str(raw).strip().rstrip(".,);]}")

#             if not value:
#                 return

#             absolute = normalize_url(value, base_url=base_url)

#             if not absolute or absolute in seen:
#                 return

#             if is_schema_or_metadata_url(absolute):
#                 return

#             if should_never_save_as_document(absolute):
#                 return

#             file_type = extension_from_url(absolute)

#             if not file_type:
#                 return

#             if file_type.lower() not in settings.allowed_file_types_list:
#                 return

#             seen.add(absolute)
#             found.append(absolute)

#         def walk(node: Any) -> None:
#             if isinstance(node, dict):
#                 for key, value in node.items():
#                     key_lower = str(key).lower()

#                     if key_lower in {
#                         "extensions",
#                         "dependencies",
#                         "testdependencies",
#                         "schemas",
#                         "codelists",
#                         "documentationurl",
#                         "profile",
#                         "publisher",
#                         "license",
#                     }:
#                         continue

#                     if key_lower in {
#                         "url",
#                         "downloadurl",
#                         "documenturl",
#                         "attachmenturl",
#                         "href",
#                         "src",
#                     }:
#                         add(value)

#                     walk(value)

#             elif isinstance(node, list):
#                 for item in node:
#                     walk(item)

#         walk(data)

#         return found[: getattr(settings, "max_download_candidates", 500)]

#     @staticmethod
#     def detect_file_type(
#         url: str,
#         content_type: str,
#         content_disposition: str | None,
#         content: bytes,
#     ) -> str | None:
#         cd_name = filename_from_content_disposition(content_disposition)

#         if cd_name and "." in cd_name:
#             return cd_name.rsplit(".", 1)[-1].lower()

#         content_type_ext = content_type_to_extension(content_type)

#         if content_type_ext:
#             return content_type_ext.lower()

#         url_ext = extension_from_url(url)

#         if url_ext:
#             return url_ext.lower()

#         head = content[:100].lstrip()

#         if head.startswith(b"%PDF"):
#             return "pdf"

#         if head.startswith(b"PK\x03\x04"):
#             return "zip"

#         if head.startswith(b"\x89PNG\r\n\x1a\n"):
#             return "png"

#         if head.startswith(b"\xff\xd8\xff"):
#             return "jpg"

#         return None

#     @staticmethod
#     def _content_type_from_extension(file_type: str | None) -> str | None:
#         if not file_type:
#             return None

#         ext = file_type.lower().lstrip(".")

#         mapping = {
#             "pdf": "application/pdf",
#             "doc": "application/msword",
#             "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
#             "xls": "application/vnd.ms-excel",
#             "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
#             "csv": "text/csv",
#             "zip": "application/zip",
#             "ppt": "application/vnd.ms-powerpoint",
#             "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
#             "rtf": "application/rtf",
#             "odt": "application/vnd.oasis.opendocument.text",
#             "ods": "application/vnd.oasis.opendocument.spreadsheet",
#             "png": "image/png",
#             "jpg": "image/jpeg",
#             "jpeg": "image/jpeg",
#         }

#         return mapping.get(ext)

#     @staticmethod
#     def _label_from_filename(filename: str | None) -> str:
#         if not filename:
#             return "document"

#         name = Path(filename).stem
#         name = re.sub(r"[_\-]+", " ", name).strip()

#         return name or "document"

#     @staticmethod
#     def _unique_path(path: Path) -> Path:
#         if not path.exists():
#             return path

#         stem = path.stem
#         suffix = path.suffix
#         parent = path.parent
#         counter = 1

#         while True:
#             candidate = parent / f"{stem}_{counter}{suffix}"

#             if not candidate.exists():
#                 return candidate

#             counter += 1

#     @staticmethod
#     def _download_headers(source_page_url: str) -> dict[str, str]:
#         return {
#             "User-Agent": (
#                 "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
#                 "AppleWebKit/537.36 (KHTML, like Gecko) "
#                 "Chrome/124.0 Safari/537.36"
#             ),
#             "Accept": (
#                 "application/pdf,"
#                 "application/octet-stream,"
#                 "application/zip,"
#                 "application/msword,"
#                 "application/vnd.openxmlformats-officedocument.wordprocessingml.document,"
#                 "application/vnd.ms-excel,"
#                 "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,"
#                 "application/vnd.ms-powerpoint,"
#                 "application/vnd.openxmlformats-officedocument.presentationml.presentation,"
#                 "text/csv,"
#                 "image/png,"
#                 "image/jpeg,"
#                 "*/*;q=0.7"
#             ),
#             "Accept-Language": "en-GB,en;q=0.9",
#             "Referer": source_page_url,
#             "Connection": "keep-alive",
#         }

#     @staticmethod
#     def _skipped(url: str | None, reason: str) -> dict[str, Any]:
#         logger.info("Skipped file: %s reason=%s", url, reason)
#         return {
#             "status": "skipped",
#             "url": url,
#             "reason": reason,
#         }

#     @staticmethod
#     def _rejected(url: str | None, reason: str) -> dict[str, Any]:
#         logger.info("Rejected file: %s reason=%s", url, reason)
#         return {
#             "status": "rejected",
#             "url": url,
#             "reason": reason,
#         }
 
        
        
        
        
        
        
        
        
        
        
        
  
        
        
        
                
        
from __future__ import annotations

import asyncio
import json
import os
import re
import zipfile
from pathlib import Path
from typing import Any
from datetime import datetime, timezone

from bson import ObjectId

import httpx

from app.core.config import settings
from app.services.mongo_service import mongo_service
from app.utils.log import setup_logger
from app.utils.enterprise_logger import send_enterprise_log_async
from app.utils.url_utils import (
    content_type_to_extension,
    extension_from_url,
    filename_from_content_disposition,
    filename_from_url,
    is_discovery_payload_url,
    is_probably_html,
    is_schema_or_metadata_url,
    normalize_url,
    safe_filename,
    safe_label,
    should_never_save_as_document,
)

logger = setup_logger(__name__)


class DownloadContentAgent:
    """
    Generic Website File Collector downloader.

    Rules:
    - Tender keyword verification nahi hogi.
    - All valid files download honge.
    - Allowed: pdf, doc, docx, xls, xlsx, csv, ppt, pptx, zip, rtf, odt, ods, png, jpg, jpeg
    - Blocked: json, txt, xml, css, js, font, video, html
    - ZIP parent archive record MongoDB me save hoga.
    - ZIP ke andar wali files child extracted_file record ke form me MongoDB me save hongi.
    - urlHash/fileHash/isDuplicate abhi use nahi kar rahe.
    """

    MAX_RETRY_WAIT_SECONDS = 10.0

    def __init__(self) -> None:
        self.output_root = Path(settings.output_documents_dir)
        self.output_root.mkdir(parents=True, exist_ok=True)

        self.save_extensions = {
            f".{item.lower().lstrip('.')}"
            for item in settings.allowed_file_types_list
        }

        self.block_extensions = {
            ".json",
            ".txt",
            ".xml",
            ".xsd",
            ".xslt",
            ".html",
            ".htm",
            ".css",
            ".js",
            ".mjs",
            ".map",
            ".ico",
            ".gif",
            ".svg",
            ".webp",
            ".woff",
            ".woff2",
            ".ttf",
            ".eot",
            ".otf",
            ".mp4",
            ".mp3",
            ".webm",
            ".avi",
            ".mov",
            ".exe",
            ".dll",
            ".bin",
        }

    async def process_candidate_url(
        self,
        *,
        client: httpx.AsyncClient,
        url: str,
        process_id: str | None = None,
        run_id: str | None = None,
        base_url: str | None = None,
        master_url_id: str | None = None,
        parent_url: str | None = None,
        child_url: str | None = None,
        link_text: str | None = None,
        document_label: str | None = None,
        depth: int = 1,
        created_by: str | None = None,
        crawl_id: str | None = None,
        source_page_url: str | None = None,
        notice_id: str | None = None,
        notice_text: str = "",
    ) -> dict[str, Any]:
        """
        Download one candidate URL and save local file + MongoDB record.

        New hierarchy:
        baseUrl -> parentUrl -> childUrl
        """

        run_id = run_id or crawl_id or "RUN-UNKNOWN"
        process_id = process_id or "PROCESS-UNKNOWN"

        parent_url = parent_url or source_page_url or base_url or ""
        base_url = base_url or parent_url
        child_url = child_url or url

        normalized_child_url = normalize_url(child_url, base_url=parent_url)

        if not normalized_child_url:
            return self._skipped(child_url, "empty_or_invalid_url")

        document_url = normalized_child_url

        if is_schema_or_metadata_url(document_url):
            return self._skipped(document_url, "schema_or_metadata_blocked")

        if should_never_save_as_document(document_url):
            if not is_discovery_payload_url(document_url, notice_id=notice_id):
                return self._skipped(document_url, "blocked_output_type")

        if is_discovery_payload_url(document_url, notice_id=notice_id):
            return await self._process_discovery_payload(
                client=client,
                url=document_url,
                source_page_url=parent_url,
                notice_id=notice_id,
            )

        await send_enterprise_log_async(
            message="Document download started.",
            event_type="document_download_started",
            source_module="download_content_agent.process_candidate_url",
            is_success=True,
            payload={
                "processId": process_id,
                "runId": run_id,
                "baseUrl": base_url,
                "masterUrlId": master_url_id,
                "parentUrl": parent_url,
                "childUrl": normalized_child_url,
                "documentUrl": document_url,
                "linkText": link_text,
                "documentLabel": document_label,
                "depth": depth,
            },
            correlation_id=run_id,
        )

        await asyncio.sleep(getattr(settings, "download_delay_seconds", 0))

        max_size = self._max_file_size_bytes()

        download_result = await self._get_with_size_limit(
            client=client,
            url=document_url,
            source_page_url=parent_url,
            max_size_bytes=max_size,
        )

        skip_reason = download_result.get("skip_reason")
        if skip_reason:
            await send_enterprise_log_async(
                message="Document download skipped.",
                event_type="document_download_skipped",
                source_module="download_content_agent.process_candidate_url",
                is_success=False,
                payload={
                    "processId": process_id,
                    "runId": run_id,
                    "masterUrlId": master_url_id,
                    "documentUrl": document_url,
                    "reason": skip_reason,
                    "maxFileSizeBytes": max_size,
                    "maxFileSizeMb": round(max_size / (1024 * 1024), 2),
                    "contentLengthBytes": download_result.get("content_length"),
                },
                correlation_id=run_id,
            )
            return self._skipped(document_url, skip_reason)

        response = download_result.get("response")
        content = download_result.get("content") or b""

        if response is None:
            return self._skipped(document_url, "request_failed")

        if response.status_code >= 400:
            return self._skipped(document_url, f"http_{response.status_code}")

        if not content:
            return self._skipped(document_url, "empty_response")

        content_type = response.headers.get("content-type", "").lower()
        content_disposition = response.headers.get("content-disposition", "")

        if is_probably_html(content_type, content):
            return self._rejected(document_url, "html_or_error_page_not_file")

        file_type = self.detect_file_type(
            url=str(response.url),
            content_type=content_type,
            content_disposition=content_disposition,
            content=content,
        )

        if not file_type:
            return self._skipped(document_url, "unsupported_file_type")

        file_type = file_type.lower().lstrip(".")
        ext = f".{file_type}"

        if ext in self.block_extensions:
            return self._skipped(document_url, f"blocked_extension:{ext}")

        if ext not in self.save_extensions:
            return self._skipped(document_url, f"unsupported_extension:{ext}")

        if should_never_save_as_document(document_url, file_type):
            return self._skipped(document_url, f"blocked_output_file_type:{file_type}")

        original_filename = (
            filename_from_content_disposition(content_disposition)
            or filename_from_url(str(response.url))
            or filename_from_url(document_url)
            or f"document.{file_type}"
        )

        original_filename = safe_filename(
            original_filename,
            fallback=f"document.{file_type}",
        )

        if "." not in original_filename:
            original_filename = f"{original_filename}.{file_type}"

        if not link_text:
            link_text = self._label_from_filename(original_filename)

        document_label = document_label or safe_label(link_text)

        return await self._save_document(
            process_id=process_id,
            run_id=run_id,
            base_url=base_url,
            master_url_id=master_url_id,
            parent_url=parent_url,
            child_url=normalized_child_url,
            document_url=str(response.url),
            link_text=link_text,
            document_label=document_label,
            depth=depth,
            created_by=created_by,
            filename=original_filename,
            file_type=file_type,
            content=content,
            content_type=content_type,
            content_disposition=content_disposition,
        )

    async def _save_document(
        self,
        *,
        process_id: str,
        run_id: str,
        base_url: str,
        master_url_id: str | None,
        parent_url: str,
        child_url: str,
        document_url: str,
        link_text: str | None,
        document_label: str | None,
        depth: int,
        created_by: str | None,
        filename: str,
        file_type: str,
        content: bytes,
        content_type: str,
        content_disposition: str,
    ) -> dict[str, Any]:
        output_dir = self.output_root / run_id
        output_dir.mkdir(parents=True, exist_ok=True)

        safe_name = safe_filename(filename, fallback=f"document.{file_type}")

        if "." not in safe_name:
            safe_name = f"{safe_name}.{file_type}"

        output_path = self._unique_path(output_dir / safe_name)
        output_path.write_bytes(content)

        local_path = str(output_path).replace("\\", "/")
        file_size_bytes = len(content)

        is_archive = file_type == "zip"
        record_type = "archive" if is_archive else "document"

        extracted_files: list[dict[str, Any]] = []
        unzipped = False

        # Important:
        # Archive parent record must be inserted BEFORE extraction,
        # so extracted child records can store parentArchiveId.
        if is_archive and settings.unzip_downloaded_archives:
            extraction_status = "pending"
        elif is_archive:
            extraction_status = "disabled"
        else:
            extraction_status = "not_required"

        mongo_record = mongo_service.build_base_document_record(
            process_id=process_id,
            run_id=run_id,
            base_url=base_url,
            master_url_id=master_url_id,
            parent_url=parent_url,
            child_url=child_url,
            document_url=document_url,
            link_text=link_text,
            document_label=document_label,
            depth=depth,
            record_type=record_type,
            file_name=output_path.name,
            file_type=file_type,
            content_type=content_type,
            file_size_bytes=file_size_bytes,
            local_path=local_path,
            is_archive=is_archive,
            is_extracted_from_archive=False,
            download_status="success",
            extraction_status=extraction_status,
            error_message=None,
            created_by=created_by,
            extra_fields={
                "contentDisposition": content_disposition or None,
            },
        )

        mongo_record_id = await mongo_service.insert_document_record(mongo_record)

        await send_enterprise_log_async(
            message="Document record inserted in WebsiteDocuments.",
            event_type="archive_parent_inserted" if is_archive else "document_record_inserted",
            source_module="download_content_agent._save_document",
            is_success=bool(mongo_record_id),
            payload={
                "processId": process_id,
                "runId": run_id,
                "websiteDocumentId": mongo_record_id,
                "masterUrlId": master_url_id,
                "recordType": record_type,
                "fileName": output_path.name,
                "fileType": file_type,
                "localPath": local_path,
                "documentUrl": document_url,
                "parentUrl": parent_url,
                "isArchive": is_archive,
            },
            correlation_id=run_id,
        )

        if is_archive and settings.unzip_downloaded_archives:
            await send_enterprise_log_async(
                message="Archive extraction started.",
                event_type="archive_extraction_started",
                source_module="download_content_agent._save_document",
                is_success=True,
                payload={
                    "processId": process_id,
                    "runId": run_id,
                    "masterUrlId": master_url_id,
                    "masterUrlId": master_url_id,
                    "parentArchiveId": mongo_record_id,
                    "fileName": output_path.name,
                    "localPath": local_path,
                    "documentUrl": document_url,
                },
                correlation_id=run_id,
            )
            extracted_files = await self._extract_zip(
                zip_path=output_path,
                process_id=process_id,
                run_id=run_id,
                base_url=base_url,
                master_url_id=master_url_id,
                parent_url=parent_url,
                child_url=child_url,
                document_url=document_url,
                link_text=link_text,
                document_label=document_label,
                depth=depth,
                created_by=created_by,
                parent_archive_id=mongo_record_id,
                parent_archive_file_name=output_path.name,
                parent_archive_url=document_url,
                parent_archive_local_path=local_path,
            )

            unzipped = any(item.get("status") == "extracted" for item in extracted_files)
            extraction_status = "success" if unzipped else "failed_or_no_valid_files"

            await self._update_archive_extraction_status(
                mongo_record_id=mongo_record_id,
                extraction_status=extraction_status,
            )

            await send_enterprise_log_async(
                message="Archive extraction completed.",
                event_type="archive_extraction_completed",
                source_module="download_content_agent._save_document",
                is_success=unzipped,
                payload={
                    "processId": process_id,
                    "runId": run_id,
                    "parentArchiveId": mongo_record_id,
                    "fileName": output_path.name,
                    "localPath": local_path,
                    "documentUrl": document_url,
                    "extractionStatus": extraction_status,
                    "extractedCount": len([item for item in extracted_files if item.get("status") == "extracted"]),
                },
                correlation_id=run_id,
            )

        await send_enterprise_log_async(
            message="Document download completed.",
            event_type="document_download_success",
            source_module="download_content_agent._save_document",
            is_success=True,
            payload={
                "processId": process_id,
                "runId": run_id,
                "websiteDocumentId": mongo_record_id,
                "masterUrlId": master_url_id,
                "recordType": record_type,
                "fileName": output_path.name,
                "fileType": file_type,
                "localPath": local_path,
                "fileSizeBytes": file_size_bytes,
                "documentUrl": document_url,
                "isArchive": is_archive,
                "extractionStatus": extraction_status,
            },
            correlation_id=run_id,
        )

        result: dict[str, Any] = {
            "status": "downloaded",
            "recordType": record_type,
            "mongoRecordId": mongo_record_id,
            "processId": process_id,
            "runId": run_id,
            "masterUrlId": master_url_id,
            "baseUrl": base_url,
            "parentUrl": parent_url,
            "childUrl": child_url,
            "documentUrl": document_url,
            "linkText": link_text,
            "documentLabel": document_label,
            "depth": depth,
            "filename": output_path.name,
            "file_type": file_type,
            "content_type": content_type,
            "output_file_path": local_path,
            "file_size_bytes": file_size_bytes,
            "isArchive": is_archive,
            "isExtractedFromArchive": False,
            "extractionStatus": extraction_status,
            "unzipped": unzipped,
            "extracted_files": extracted_files,
        }

        logger.info("Saved file: %s", output_path)
        return result

    async def _extract_zip(
        self,
        *,
        zip_path: Path,
        process_id: str,
        run_id: str,
        base_url: str,
        master_url_id: str | None,
        parent_url: str,
        child_url: str,
        document_url: str,
        link_text: str | None,
        document_label: str | None,
        depth: int,
        created_by: str | None,
        parent_archive_id: str | None,
        parent_archive_file_name: str,
        parent_archive_url: str,
        parent_archive_local_path: str,
    ) -> list[dict[str, Any]]:
        extracted: list[dict[str, Any]] = []

        extract_dir = self.output_root / run_id / f"unzipped_{zip_path.stem[:80]}"
        extract_dir.mkdir(parents=True, exist_ok=True)

        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                members = [member for member in zf.infolist() if not member.is_dir()]
                total_size = 0

                for member in members[: settings.max_zip_extract_files]:
                    original_inside_path = member.filename.replace("\\", "/")
                    inner_name = Path(original_inside_path).name
                    inner_name = safe_filename(inner_name, fallback="unzipped_file")

                    file_type = Path(inner_name).suffix.lower().lstrip(".")

                    if not file_type:
                        extracted.append(
                            {
                                "status": "skipped",
                                "filename": original_inside_path,
                                "reason": "missing_extension",
                            }
                        )
                        continue

                    ext = f".{file_type}"

                    if ext in self.block_extensions:
                        extracted.append(
                            {
                                "status": "skipped",
                                "filename": original_inside_path,
                                "reason": f"blocked_extension:{ext}",
                            }
                        )
                        continue

                    if ext not in self.save_extensions:
                        extracted.append(
                            {
                                "status": "skipped",
                                "filename": original_inside_path,
                                "reason": f"unsupported_extension:{ext}",
                            }
                        )
                        continue

                    total_size += max(member.file_size, 0)

                    if total_size > settings.max_zip_extract_total_bytes:
                        extracted.append(
                            {
                                "status": "skipped",
                                "filename": original_inside_path,
                                "reason": "zip_total_size_limit",
                            }
                        )
                        break

                    try:
                        data = zf.read(member)
                    except Exception as exc:
                        extracted.append(
                            {
                                "status": "skipped",
                                "filename": original_inside_path,
                                "reason": f"zip_read_error:{exc}",
                            }
                        )
                        continue

                    if not data:
                        extracted.append(
                            {
                                "status": "skipped",
                                "filename": original_inside_path,
                                "reason": "empty_file",
                            }
                        )
                        continue

                    if len(data) > settings.max_file_size_bytes:
                        extracted.append(
                            {
                                "status": "skipped",
                                "filename": original_inside_path,
                                "reason": "zip_inner_file_too_large",
                            }
                        )
                        continue

                    if is_probably_html("", data):
                        extracted.append(
                            {
                                "status": "rejected",
                                "filename": original_inside_path,
                                "reason": "zip_inner_html_or_error_page",
                            }
                        )
                        continue

                    out_path = self._unique_path(extract_dir / inner_name)
                    out_path.write_bytes(data)

                    local_path = str(out_path).replace("\\", "/")
                    content_type = self._content_type_from_extension(file_type)

                    is_inner_archive = file_type == "zip"
                    extraction_status = (
                        "not_extracted_nested_archive"
                        if is_inner_archive
                        else "success"
                    )

                    child_record = mongo_service.build_base_document_record(
                        process_id=process_id,
                        run_id=run_id,
                        base_url=base_url,
                        master_url_id=master_url_id,
                        parent_url=parent_url,
                        child_url=child_url,
                        document_url=document_url,
                        link_text=link_text,
                        document_label=document_label,
                        depth=depth,
                        record_type="extracted_file",
                        file_name=out_path.name,
                        file_type=file_type,
                        content_type=content_type,
                        file_size_bytes=len(data),
                        local_path=local_path,
                        is_archive=is_inner_archive,
                        is_extracted_from_archive=True,
                        download_status="success",
                        extraction_status=extraction_status,
                        error_message=None,
                        created_by=created_by,
                        extra_fields={
                            "parentArchiveId": parent_archive_id,
                            "parentArchiveFileName": parent_archive_file_name,
                            "parentArchiveUrl": parent_archive_url,
                            "parentArchiveLocalPath": parent_archive_local_path,
                            "originalInsidePath": original_inside_path,
                        },
                    )

                    mongo_record_id = await mongo_service.insert_document_record(child_record)

                    # WebsiteExtractedFiles collection me only 3 fields jayenge:
                    # fileName, filePath, websiteDocumentId.
                    if mongo_record_id:
                        await send_enterprise_log_async(
                            message="Extracted file inserted in WebsiteDocuments.",
                            event_type="extracted_file_inserted",
                            source_module="download_content_agent._extract_zip",
                            is_success=True,
                            payload={
                                "processId": process_id,
                                "runId": run_id,
                                "websiteDocumentId": mongo_record_id,
                                "masterUrlId": master_url_id,
                                "parentArchiveId": parent_archive_id,
                                "fileName": out_path.name,
                                "filePath": local_path,
                                "fileType": file_type,
                                "originalInsidePath": original_inside_path,
                            },
                            correlation_id=run_id,
                        )

                        extracted_reference_id = await mongo_service.insert_extracted_file_reference(
                            file_name=out_path.name,
                            file_path=local_path,
                            website_document_id=mongo_record_id,
                        )

                        await send_enterprise_log_async(
                            message="Extracted file reference inserted in WebsiteExtractedFiles.",
                            event_type="extracted_file_reference_inserted",
                            source_module="download_content_agent._extract_zip",
                            is_success=bool(extracted_reference_id),
                            payload={
                                "fileName": out_path.name,
                                "filePath": local_path,
                                "masterUrlId": master_url_id,
                                "websiteDocumentId": mongo_record_id,
                                "extractedFileReferenceId": extracted_reference_id,
                            },
                            correlation_id=run_id,
                        )

                    extracted.append(
                        {
                            "status": "extracted",
                            "recordType": "extracted_file",
                            "mongoRecordId": mongo_record_id,
                            "masterUrlId": master_url_id,
                            "filename": out_path.name,
                            "originalInsidePath": original_inside_path,
                            "file_type": file_type,
                            "content_type": content_type,
                            "output_file_path": local_path,
                            "file_size_bytes": len(data),
                            "parentArchiveId": parent_archive_id,
                            "parentArchiveFileName": parent_archive_file_name,
                            "parentArchiveUrl": parent_archive_url,
                            "parentArchiveLocalPath": parent_archive_local_path,
                            "isArchive": is_inner_archive,
                            "isExtractedFromArchive": True,
                            "extractionStatus": extraction_status,
                        }
                    )

        except zipfile.BadZipFile:
            extracted.append(
                {
                    "status": "failed",
                    "filename": zip_path.name,
                    "reason": "bad_zip_file",
                }
            )

        except Exception as exc:
            extracted.append(
                {
                    "status": "failed",
                    "filename": zip_path.name,
                    "reason": f"zip_extract_error:{exc}",
                }
            )

        return extracted

    async def _update_archive_extraction_status(
        self,
        *,
        mongo_record_id: str | None,
        extraction_status: str,
    ) -> None:
        """
        Parent archive record is inserted before ZIP extraction.
        After extraction finishes, update only its extractionStatus.
        This keeps parentArchiveId available for child records.
        """
        if not mongo_record_id:
            return

        if not getattr(mongo_service, "enabled", False):
            return

        if mongo_service.documents_collection is None:
            return

        try:
            await mongo_service.documents_collection.update_one(
                {"_id": ObjectId(mongo_record_id)},
                {
                    "$set": {
                        "extractionStatus": extraction_status,
                        "modifiedDate": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
                    }
                },
            )
        except Exception as exc:
            logger.exception(
                "Failed to update archive extractionStatus in MongoDB: id=%s error=%s",
                mongo_record_id,
                exc,
            )

    def _max_file_size_bytes(self) -> int:
        """
        File size limit priority:
        1. settings.max_file_size_bytes
        2. env MAX_FILE_SIZE_BYTES
        3. env MAX_FILE_SIZE_MB
        4. default 20 MB
        """
        value = getattr(settings, "max_file_size_bytes", None)

        if value is not None:
            try:
                return int(value)
            except Exception:
                pass

        env_bytes = os.getenv("MAX_FILE_SIZE_BYTES")
        if env_bytes:
            try:
                return int(env_bytes)
            except Exception:
                pass

        env_mb = os.getenv("MAX_FILE_SIZE_MB", "20")
        try:
            return int(float(env_mb) * 1024 * 1024)
        except Exception:
            return 20 * 1024 * 1024

    async def _get_file_size_before_download(
        self,
        *,
        client: httpx.AsyncClient,
        url: str,
        source_page_url: str,
    ) -> int | None:
        """
        HEAD request se Content-Length check karta hai.
        Agar server Content-Length nahi deta ya HEAD allow nahi karta, None return karega.
        """
        try:
            response = await client.head(
                url,
                headers=self._download_headers(source_page_url),
                timeout=getattr(settings, "download_timeout_seconds", 30),
                follow_redirects=True,
            )

            content_length = response.headers.get("content-length")
            if content_length:
                return int(content_length)

            return None

        except Exception as exc:
            logger.warning("File size HEAD check failed url=%s error=%s", url, exc)
            return None

    async def _get_with_size_limit(
        self,
        *,
        client: httpx.AsyncClient,
        url: str,
        source_page_url: str,
        max_size_bytes: int,
    ) -> dict[str, Any]:
        """
        Download se pehle HEAD Content-Length check karta hai.
        Agar Content-Length unavailable ho, streaming download me size limit enforce karta hai.
        Content memory me collect hota hai only if <= max_size_bytes.
        """
        head_size = await self._get_file_size_before_download(
            client=client,
            url=url,
            source_page_url=source_page_url,
        )

        if head_size is not None:
            logger.info(
                "File size before download: url=%s size=%.2f MB limit=%.2f MB",
                url,
                head_size / (1024 * 1024),
                max_size_bytes / (1024 * 1024),
            )

            if head_size > max_size_bytes:
                return {
                    "response": None,
                    "content": b"",
                    "skip_reason": "file_too_large_before_download",
                    "content_length": head_size,
                }

        last_response: httpx.Response | None = None

        for attempt in range(1, settings.http_retry_count + 1):
            downloaded = 0
            chunks: list[bytes] = []

            try:
                async with client.stream(
                    "GET",
                    url,
                    headers=self._download_headers(source_page_url),
                    timeout=getattr(settings, "download_timeout_seconds", 30),
                    follow_redirects=True,
                ) as response:
                    last_response = response

                    if response.status_code == 429:
                        wait = self._retry_after_seconds(response, attempt)
                        logger.warning(
                            "429 download rate limit url=%s attempt=%s/%s wait=%ss",
                            url,
                            attempt,
                            settings.http_retry_count,
                            wait,
                        )
                        await asyncio.sleep(wait)
                        continue

                    if response.status_code in {500, 502, 503, 504}:
                        wait = min(
                            settings.http_retry_backoff_seconds * attempt,
                            self.MAX_RETRY_WAIT_SECONDS,
                        )
                        logger.warning(
                            "Server error status=%s url=%s attempt=%s wait=%ss",
                            response.status_code,
                            url,
                            attempt,
                            wait,
                        )
                        await asyncio.sleep(wait)
                        continue

                    get_content_length = response.headers.get("content-length")
                    if get_content_length:
                        try:
                            get_size = int(get_content_length)
                            if get_size > max_size_bytes:
                                return {
                                    "response": response,
                                    "content": b"",
                                    "skip_reason": "file_too_large_before_download",
                                    "content_length": get_size,
                                }
                        except Exception:
                            pass

                    async for chunk in response.aiter_bytes(chunk_size=8192):
                        if not chunk:
                            continue

                        downloaded += len(chunk)

                        if downloaded > max_size_bytes:
                            logger.info(
                                "Stopped download because file crossed limit: url=%s downloaded=%.2f MB limit=%.2f MB",
                                url,
                                downloaded / (1024 * 1024),
                                max_size_bytes / (1024 * 1024),
                            )
                            return {
                                "response": response,
                                "content": b"",
                                "skip_reason": "file_too_large_stream",
                                "content_length": downloaded,
                            }

                        chunks.append(chunk)

                    return {
                        "response": response,
                        "content": b"".join(chunks),
                        "skip_reason": None,
                        "content_length": downloaded,
                    }

            except httpx.HTTPError as exc:
                wait = min(
                    settings.http_retry_backoff_seconds * attempt,
                    self.MAX_RETRY_WAIT_SECONDS,
                )
                logger.warning(
                    "Download request failed attempt=%s url=%s error=%s wait=%ss",
                    attempt,
                    url,
                    exc,
                    wait,
                )
                await asyncio.sleep(wait)

        return {
            "response": last_response,
            "content": b"",
            "skip_reason": "request_failed",
            "content_length": None,
        }

    async def _get_with_retries(
        self,
        *,
        client: httpx.AsyncClient,
        url: str,
        source_page_url: str,
    ) -> httpx.Response | None:
        last: httpx.Response | None = None

        for attempt in range(1, settings.http_retry_count + 1):
            try:
                response = await client.get(
                    url,
                    headers=self._download_headers(source_page_url),
                    timeout=settings.download_timeout_seconds,
                    follow_redirects=True,
                )

                last = response

                if response.status_code == 429:
                    wait = self._retry_after_seconds(response, attempt)
                    logger.warning(
                        "429 download rate limit url=%s attempt=%s/%s wait=%ss",
                        url,
                        attempt,
                        settings.http_retry_count,
                        wait,
                    )
                    await asyncio.sleep(wait)
                    continue

                if response.status_code in {500, 502, 503, 504}:
                    wait = min(
                        settings.http_retry_backoff_seconds * attempt,
                        self.MAX_RETRY_WAIT_SECONDS,
                    )
                    logger.warning(
                        "Server error status=%s url=%s attempt=%s wait=%ss",
                        response.status_code,
                        url,
                        attempt,
                        wait,
                    )
                    await asyncio.sleep(wait)
                    continue

                return response

            except httpx.HTTPError as exc:
                wait = min(
                    settings.http_retry_backoff_seconds * attempt,
                    self.MAX_RETRY_WAIT_SECONDS,
                )
                logger.warning(
                    "Download request failed attempt=%s url=%s error=%s wait=%ss",
                    attempt,
                    url,
                    exc,
                    wait,
                )
                await asyncio.sleep(wait)

        return last

    @staticmethod
    def _retry_after_seconds(response: httpx.Response, attempt: int) -> float:
        retry_after = response.headers.get("retry-after")
        max_wait = DownloadContentAgent.MAX_RETRY_WAIT_SECONDS

        if retry_after:
            try:
                return min(float(retry_after), max_wait)
            except ValueError:
                pass

        return min(
            settings.rate_limit_sleep_seconds + settings.http_retry_backoff_seconds * attempt,
            max_wait,
        )

    async def _process_discovery_payload(
        self,
        *,
        client: httpx.AsyncClient,
        url: str,
        source_page_url: str,
        notice_id: str | None,
    ) -> dict[str, Any]:
        if not getattr(settings, "process_ocds_discovery_payload", False):
            return self._skipped(url, "discovery_payload_disabled")

        response = await self._get_with_retries(
            client=client,
            url=url,
            source_page_url=source_page_url,
        )

        if response is None:
            return self._skipped(url, "discovery_payload_request_failed")

        if response.status_code >= 400:
            return self._skipped(url, f"discovery_payload_http_{response.status_code}")

        try:
            data = response.json()
        except Exception:
            try:
                data = json.loads(response.text)
            except Exception:
                return self._skipped(url, "invalid_discovery_payload_json")

        discovered_urls = self._extract_document_urls_from_json(data, base_url=url)

        return {
            "status": "discovery_payload_processed",
            "url": url,
            "source_page_url": source_page_url,
            "discovered_urls": discovered_urls,
            "count": len(discovered_urls),
        }

    def _extract_document_urls_from_json(self, data: Any, *, base_url: str) -> list[str]:
        found: list[str] = []
        seen: set[str] = set()

        def add(raw: Any) -> None:
            if not raw:
                return

            value = str(raw).strip().rstrip(".,);]}")

            if not value:
                return

            absolute = normalize_url(value, base_url=base_url)

            if not absolute or absolute in seen:
                return

            if is_schema_or_metadata_url(absolute):
                return

            if should_never_save_as_document(absolute):
                return

            file_type = extension_from_url(absolute)

            if not file_type:
                return

            if file_type.lower() not in settings.allowed_file_types_list:
                return

            seen.add(absolute)
            found.append(absolute)

        def walk(node: Any) -> None:
            if isinstance(node, dict):
                for key, value in node.items():
                    key_lower = str(key).lower()

                    if key_lower in {
                        "extensions",
                        "dependencies",
                        "testdependencies",
                        "schemas",
                        "codelists",
                        "documentationurl",
                        "profile",
                        "publisher",
                        "license",
                    }:
                        continue

                    if key_lower in {
                        "url",
                        "downloadurl",
                        "documenturl",
                        "attachmenturl",
                        "href",
                        "src",
                    }:
                        add(value)

                    walk(value)

            elif isinstance(node, list):
                for item in node:
                    walk(item)

        walk(data)

        return found[: getattr(settings, "max_download_candidates", 500)]

    @staticmethod
    def detect_file_type(
        url: str,
        content_type: str,
        content_disposition: str | None,
        content: bytes,
    ) -> str | None:
        cd_name = filename_from_content_disposition(content_disposition)

        if cd_name and "." in cd_name:
            return cd_name.rsplit(".", 1)[-1].lower()

        content_type_ext = content_type_to_extension(content_type)

        if content_type_ext:
            return content_type_ext.lower()

        url_ext = extension_from_url(url)

        if url_ext:
            return url_ext.lower()

        head = content[:100].lstrip()

        if head.startswith(b"%PDF"):
            return "pdf"

        if head.startswith(b"PK\x03\x04"):
            return "zip"

        if head.startswith(b"\x89PNG\r\n\x1a\n"):
            return "png"

        if head.startswith(b"\xff\xd8\xff"):
            return "jpg"

        return None

    @staticmethod
    def _content_type_from_extension(file_type: str | None) -> str | None:
        if not file_type:
            return None

        ext = file_type.lower().lstrip(".")

        mapping = {
            "pdf": "application/pdf",
            "doc": "application/msword",
            "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "xls": "application/vnd.ms-excel",
            "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "csv": "text/csv",
            "zip": "application/zip",
            "ppt": "application/vnd.ms-powerpoint",
            "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "rtf": "application/rtf",
            "odt": "application/vnd.oasis.opendocument.text",
            "ods": "application/vnd.oasis.opendocument.spreadsheet",
            "png": "image/png",
            "jpg": "image/jpeg",
            "jpeg": "image/jpeg",
        }

        return mapping.get(ext)

    @staticmethod
    def _label_from_filename(filename: str | None) -> str:
        if not filename:
            return "document"

        name = Path(filename).stem
        name = re.sub(r"[_\-]+", " ", name).strip()

        return name or "document"

    @staticmethod
    def _unique_path(path: Path) -> Path:
        if not path.exists():
            return path

        stem = path.stem
        suffix = path.suffix
        parent = path.parent
        counter = 1

        while True:
            candidate = parent / f"{stem}_{counter}{suffix}"

            if not candidate.exists():
                return candidate

            counter += 1

    @staticmethod
    def _download_headers(source_page_url: str) -> dict[str, str]:
        return {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0 Safari/537.36"
            ),
            "Accept": (
                "application/pdf,"
                "application/octet-stream,"
                "application/zip,"
                "application/msword,"
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document,"
                "application/vnd.ms-excel,"
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,"
                "application/vnd.ms-powerpoint,"
                "application/vnd.openxmlformats-officedocument.presentationml.presentation,"
                "text/csv,"
                "image/png,"
                "image/jpeg,"
                "*/*;q=0.7"
            ),
            "Accept-Language": "en-GB,en;q=0.9",
            "Referer": source_page_url,
            "Connection": "keep-alive",
        }

    @staticmethod
    def _skipped(url: str | None, reason: str) -> dict[str, Any]:
        logger.info("Skipped file: %s reason=%s", url, reason)
        return {
            "status": "skipped",
            "url": url,
            "reason": reason,
        }

    @staticmethod
    def _rejected(url: str | None, reason: str) -> dict[str, Any]:
        logger.info("Rejected file: %s reason=%s", url, reason)
        return {
            "status": "rejected",
            "url": url,
            "reason": reason,
        }
 