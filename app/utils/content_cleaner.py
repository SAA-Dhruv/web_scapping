# from __future__ import annotations

# import re

# from bs4 import BeautifulSoup

# from app.utils.url_utils import normalize_url


# RAW_LINK_PATTERNS = [
#     r'https?://[^\s"\'<>\\)\]}]+',
#     r'/Notice/Attachment/[A-Za-z0-9_\-]+',
#     r'/Notice/\d{6}-\d{4}(?:/[A-Za-z0-9_\-/]+)?',
#     r'/procurement/[A-Za-z0-9_\-/.]+',
#     r'/download/[A-Za-z0-9_\-/.?=&%]+',
#     r'/Download/[A-Za-z0-9_\-/.?=&%]+',
#     r'/documents?/[A-Za-z0-9_\-/.?=&%]+',
#     r'/attachments?/[A-Za-z0-9_\-/.?=&%]+',
#     r'/files?/[A-Za-z0-9_\-/.?=&%]+',
# ]


# def parse_html(html: str, base_url: str) -> tuple[str, list[str]]:
#     raw_html = html or ''
#     soup = BeautifulSoup(raw_html, 'lxml')

#     links: list[str] = []
#     seen: set[str] = set()

#     def add(raw: str | None) -> None:
#         if not raw:
#             return
#         raw = str(raw).strip().strip('"\'')
#         if not raw or raw.startswith('#'):
#             return
#         if raw.lower().startswith(('mailto:', 'tel:', 'javascript:', 'data:', 'blob:')):
#             return
#         url = normalize_url(raw, base_url=base_url)
#         if url and url not in seen:
#             seen.add(url)
#             links.append(url)

#     # Standard user-visible links.
#     for tag in soup.find_all(['a', 'area']):
#         add(tag.get('href'))

#     # Form actions sometimes point to download endpoints.
#     for tag in soup.find_all('form'):
#         add(tag.get('action'))

#     # Embedded document sources.
#     for tag in soup.find_all(['iframe', 'embed', 'object']):
#         add(tag.get('src') or tag.get('data'))

#     # Common data attributes used by modern sites.
#     for tag in soup.find_all(True):
#         for attr in ('data-url', 'data-href', 'data-download-url', 'data-file-url', 'data-src'):
#             add(tag.get(attr))

#     # Raw HTML / JS links. Do this before removing script tags so hidden attachment URLs are captured.
#     for pattern in RAW_LINK_PATTERNS:
#         for match in re.findall(pattern, raw_html, flags=re.IGNORECASE):
#             add(match.rstrip('.,;'))

#     # Remove non-content elements before extracting text.
#     for tag in soup(['script', 'style', 'noscript', 'svg']):
#         tag.decompose()

#     text = soup.get_text('\n', strip=True)
#     lines = [line.strip() for line in text.splitlines() if line.strip()]
#     clean_text = '\n'.join(lines)
#     return clean_text, links





from __future__ import annotations

import re
from typing import Any

from bs4 import BeautifulSoup, Tag

from app.utils.url_utils import (
    filename_from_url,
    normalize_url,
    safe_label,
)


RAW_LINK_PATTERNS = [
    r'https?://[^\s"\'<>\\)\]}]+',
    r'/Notice/Attachment/[A-Za-z0-9_\-]+',
    r'/Notice/\d{6}-\d{4}(?:/[A-Za-z0-9_\-/]+)?',
    r'/procurement/[A-Za-z0-9_\-/.]+',
    r'/download/[A-Za-z0-9_\-/.?=&%]+',
    r'/Download/[A-Za-z0-9_\-/.?=&%]+',
    r'/documents?/[A-Za-z0-9_\-/.?=&%]+',
    r'/attachments?/[A-Za-z0-9_\-/.?=&%]+',
    r'/files?/[A-Za-z0-9_\-/.?=&%]+',

    # Images direct path support
    r'/images?/[A-Za-z0-9_\-/.?=&%]+\.(?:png|jpg|jpeg)',
    r'/assets?/[A-Za-z0-9_\-/.?=&%]+\.(?:png|jpg|jpeg)',
    r'/media/[A-Za-z0-9_\-/.?=&%]+\.(?:png|jpg|jpeg)',
]


def _clean_text(value: str | None) -> str | None:
    if not value:
        return None

    text = re.sub(r"\s+", " ", str(value)).strip()
    return text or None


def _filename_label_from_url(url: str) -> str | None:
    file_name = filename_from_url(url)
    if not file_name:
        return None

    # extension remove karke label text banao
    text = re.sub(r"\.[A-Za-z0-9]+$", "", file_name).strip()
    return text or file_name


def _extract_srcset_urls(srcset: str | None) -> list[str]:
    """
    srcset example:
    image-320.jpg 320w, image-640.jpg 640w
    """
    if not srcset:
        return []

    urls: list[str] = []

    for part in srcset.split(","):
        candidate = part.strip().split(" ")[0].strip()
        if candidate:
            urls.append(candidate)

    return urls


def _tag_link_text(tag: Tag, fallback_url: str | None = None) -> str | None:
    """
    Link text nikalta hai.

    Priority:
    1. visible text
    2. aria-label
    3. title
    4. alt
    5. child image alt/title
    6. filename from URL
    """

    candidates: list[str | None] = [
        tag.get_text(" ", strip=True),
        tag.get("aria-label"),
        tag.get("title"),
        tag.get("alt"),
    ]

    for img in tag.find_all("img"):
        candidates.append(img.get("alt"))
        candidates.append(img.get("title"))
        candidates.append(img.get("aria-label"))

    for value in candidates:
        text = _clean_text(value)
        if text:
            return text

    if fallback_url:
        return _filename_label_from_url(fallback_url)

    return None


def parse_html(html: str, base_url: str) -> tuple[str, list[dict[str, Any]]]:
    """
    HTML parse karta hai aur clean text + link metadata return karta hai.

    Old version:
        links: list[str]

    New version:
        links: list[dict]

    Example link item:
    {
        "url": "...",
        "linkText": "Bid pack",
        "documentLabel": "bid_pack",
        "tag": "a",
        "attr": "href"
    }
    """

    raw_html = html or ""
    soup = BeautifulSoup(raw_html, "lxml")

    links: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add(
        raw: str | None,
        *,
        link_text: str | None = None,
        tag_name: str | None = None,
        attr_name: str | None = None,
    ) -> None:
        if not raw:
            return

        raw = str(raw).strip().strip("\"'")

        if not raw or raw.startswith("#"):
            return

        if raw.lower().startswith(
            (
                "mailto:",
                "tel:",
                "javascript:",
                "data:",
                "blob:",
            )
        ):
            return

        url = normalize_url(raw, base_url=base_url)

        if not url or url in seen:
            return

        seen.add(url)

        final_link_text = _clean_text(link_text) or _filename_label_from_url(url) or "document"

        links.append(
            {
                "url": url,
                "linkText": final_link_text,
                "documentLabel": safe_label(final_link_text),
                "tag": tag_name,
                "attr": attr_name,
            }
        )

    # Standard user-visible links.
    for tag in soup.find_all(["a", "area"]):
        href = tag.get("href")
        text = _tag_link_text(tag, fallback_url=href)
        add(
            href,
            link_text=text,
            tag_name=tag.name,
            attr_name="href",
        )

    # Form actions sometimes point to download endpoints.
    for tag in soup.find_all("form"):
        action = tag.get("action")
        text = _tag_link_text(tag, fallback_url=action) or "form action"
        add(
            action,
            link_text=text,
            tag_name=tag.name,
            attr_name="action",
        )

    # Embedded document sources.
    for tag in soup.find_all(["iframe", "embed", "object"]):
        src = tag.get("src") or tag.get("data")
        text = _tag_link_text(tag, fallback_url=src)
        add(
            src,
            link_text=text,
            tag_name=tag.name,
            attr_name="src/data",
        )

    # Images direct support: png/jpg/jpeg can be important attachments.
    for tag in soup.find_all("img"):
        text = _tag_link_text(tag, fallback_url=tag.get("src"))

        for attr in ("src", "data-src", "data-original", "data-lazy-src"):
            add(
                tag.get(attr),
                link_text=text,
                tag_name=tag.name,
                attr_name=attr,
            )

        for raw_src in _extract_srcset_urls(tag.get("srcset")):
            add(
                raw_src,
                link_text=text,
                tag_name=tag.name,
                attr_name="srcset",
            )

    # Source/picture tag image support.
    for tag in soup.find_all(["source"]):
        text = _tag_link_text(tag, fallback_url=tag.get("src") or tag.get("srcset"))

        add(
            tag.get("src"),
            link_text=text,
            tag_name=tag.name,
            attr_name="src",
        )

        for raw_src in _extract_srcset_urls(tag.get("srcset")):
            add(
                raw_src,
                link_text=text,
                tag_name=tag.name,
                attr_name="srcset",
            )

    # Common data attributes used by modern sites.
    for tag in soup.find_all(True):
        text = _tag_link_text(tag)

        for attr in (
            "data-url",
            "data-href",
            "data-download-url",
            "data-file-url",
            "data-src",
            "data-original",
            "data-document-url",
            "data-attachment-url",
        ):
            add(
                tag.get(attr),
                link_text=text,
                tag_name=tag.name,
                attr_name=attr,
            )

    # Raw HTML / JS links.
    # Script remove karne se pehle hidden download URLs capture karenge.
    for pattern in RAW_LINK_PATTERNS:
        for match in re.findall(pattern, raw_html, flags=re.IGNORECASE):
            raw_link = match.rstrip(".,;")
            add(
                raw_link,
                link_text=_filename_label_from_url(raw_link) or "raw link",
                tag_name="raw",
                attr_name="html",
            )

    # Remove non-content elements before extracting clean visible text.
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()

    text = soup.get_text("\n", strip=True)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    clean_text = "\n".join(lines)

    return clean_text, links


def parse_html_urls(html: str, base_url: str) -> tuple[str, list[str]]:
    """
    Backward compatibility helper.

    Agar kisi old code ko sirf list[str] links chahiye,
    toh ye function use ho sakta hai.
    """
    clean_text, link_items = parse_html(html, base_url)
    return clean_text, [item["url"] for item in link_items if item.get("url")]