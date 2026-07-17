from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs, unquote, urljoin, urlparse, urlunparse

from app.core.config import settings


@dataclass(frozen=True)
class UrlInfo:
    url: str
    scheme: str
    domain: str
    path: str
    query: str
    origin: str


DOCUMENT_EXTENSIONS = {
    "pdf",
    "doc",
    "docx",
    "xls",
    "xlsx",
    "csv",
    "ppt",
    "pptx",
    "zip",
    "rtf",
    "odt",
    "ods",
}

ARCHIVE_EXTENSIONS = {"zip"}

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

BLOCKED_OUTPUT_EXTENSIONS = {
    "json",
    "txt",
    "xml",
    "xsd",
    "xslt",
    *IMAGE_EXTENSIONS,
}

STATIC_EXTENSIONS = {
    "css",
    "js",
    "mjs",
    "map",
    "woff",
    "woff2",
    "ttf",
    "eot",
    "otf",
    "mp4",
    "mp3",
    "webm",
    "avi",
    "mov",
    "mkv",
    "exe",
    "dll",
    "bin",
    *IMAGE_EXTENSIONS,
}

# Strict extensionless download words.
# Hardcoded domain or website-specific keyword is not used.
EXTENSIONLESS_DOWNLOAD_KEYWORDS = {
    "download",
    "downloadfile",
    "attachment",
    "attachments",
    "export",
}


def normalize_url(url: str | None, base_url: str | None = None) -> str:
    if not url:
        return ""

    url = str(url).strip().strip("\"'")

    if not url:
        return ""

    if url.startswith("#"):
        return ""

    if url.lower().startswith(
        (
            "mailto:",
            "tel:",
            "javascript:",
            "data:",
            "blob:",
        )
    ):
        return ""

    if base_url:
        url = urljoin(base_url, url)

    parsed = urlparse(url)

    if not parsed.scheme or not parsed.netloc:
        return ""

    if parsed.scheme.lower() not in {"http", "https"}:
        return ""

    path = re.sub(r"/+", "/", parsed.path or "/")

    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            path,
            "",
            parsed.query,
            "",
        )
    )


def get_url_info(url: str) -> UrlInfo:
    parsed = urlparse(url)
    origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else ""

    return UrlInfo(
        url=url,
        scheme=parsed.scheme,
        domain=parsed.netloc.lower(),
        path=parsed.path or "/",
        query=parsed.query or "",
        origin=origin,
    )


def same_domain(a: str, b: str) -> bool:
    da = urlparse(a).netloc.lower()
    db = urlparse(b).netloc.lower()

    if not da or not db:
        return False

    return da == db or da.endswith("." + db) or db.endswith("." + da)


def extract_notice_id(url: str) -> str | None:
    match = re.search(
        r"/Notice/(\d{6}-\d{4}|\d+-\d+)",
        url,
        flags=re.IGNORECASE,
    )

    return match.group(1) if match else None


def extract_any_notice_id(url: str) -> str | None:
    return extract_notice_id(url)


def extract_attachment_id(url: str) -> str | None:
    match = re.search(
        r"/Notice/Attachment/([^/?#]+)",
        url,
        flags=re.IGNORECASE,
    )

    return match.group(1) if match else None


def safe_filename(name: str | None, fallback: str = "document") -> str:
    name = unquote(name or "").strip() or fallback
    name = name.replace("\\", "_").replace("/", "_").replace(":", "_")
    name = re.sub(r"[^A-Za-z0-9._\- ()]+", "_", name)
    name = re.sub(r"_+", "_", name).strip("._ ")

    return name or fallback


def safe_label(text: str | None, fallback: str = "document") -> str:
    text = unquote(text or "").strip().lower() or fallback
    text = re.sub(r"[^a-z0-9]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_")

    return text or fallback


def extension_from_url(url: str) -> str | None:
    path = urlparse(url).path
    suffix = Path(path).suffix.lower().lstrip(".")

    return suffix or None


def filename_from_url(url: str) -> str | None:
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)

    for key in ("filename", "fileName", "name", "file", "download"):
        if key in qs and qs[key]:
            candidate = safe_filename(qs[key][0])

            if candidate:
                return candidate

    name = Path(parsed.path).name

    return safe_filename(name) if name else None


def filename_from_content_disposition(value: str | None) -> str | None:
    if not value:
        return None

    match = re.search(
        r"filename\*=(?:UTF-8'')?([^;]+)",
        value,
        flags=re.IGNORECASE,
    )

    if not match:
        match = re.search(
            r'filename="?([^";]+)"?',
            value,
            flags=re.IGNORECASE,
        )

    if not match:
        return None

    return safe_filename(unquote(match.group(1).strip().strip('"')))


def content_type_to_extension(content_type: str | None) -> str | None:
    ct = (content_type or "").lower().split(";")[0].strip()

    if ct.startswith("image/") or ct in IMAGE_CONTENT_TYPES:
        return "blocked_image"

    mapping = {
        "application/pdf": "pdf",
        "application/msword": "doc",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
        "application/vnd.ms-excel": "xls",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx",
        "text/csv": "csv",
        "application/csv": "csv",
        "application/zip": "zip",
        "application/x-zip-compressed": "zip",
        "application/vnd.ms-powerpoint": "ppt",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
        "application/rtf": "rtf",
        "application/vnd.oasis.opendocument.text": "odt",
        "application/vnd.oasis.opendocument.spreadsheet": "ods",
        "application/xml": "xml",
        "text/xml": "xml",
        "application/json": "json",
        "text/plain": "txt",
        "application/octet-stream": None,
        "binary/octet-stream": None,
    }

    return mapping.get(ct)


def is_probably_html(content_type: str | None, content: bytes | None = None) -> bool:
    ct = (content_type or "").lower()

    if "text/html" in ct:
        return True

    if content:
        start = content[:1200].lstrip().lower()

        return (
            start.startswith(b"<!doctype html")
            or start.startswith(b"<html")
            or b"<html" in start[:400]
        )

    return False


def is_image_file_type(file_type: str | None) -> bool:
    if not file_type:
        return False

    return file_type.lower().lstrip(".") in IMAGE_EXTENSIONS


def is_image_content_type(content_type: str | None) -> bool:
    ct = (content_type or "").lower().split(";")[0].strip()

    return ct.startswith("image/") or ct in IMAGE_CONTENT_TYPES


def is_image_url(url: str) -> bool:
    ext = extension_from_url(url.lower())

    return ext in IMAGE_EXTENSIONS


def is_allowed_file_type(file_type: str | None) -> bool:
    if not file_type:
        return False

    ext = file_type.lower().lstrip(".")

    if ext in IMAGE_EXTENSIONS:
        return False

    return ext in settings.allowed_file_types_list


def is_archive_file_type(file_type: str | None) -> bool:
    if not file_type:
        return False

    return file_type.lower().lstrip(".") in ARCHIVE_EXTENSIONS


def is_static_asset_url(url: str) -> bool:
    lower = url.lower().split("?")[0]
    ext = extension_from_url(lower)

    if ext in STATIC_EXTENSIONS:
        return True

    blocked_parts = [
        "/stylesheets/",
        "/stylesheet/",
        "/assets/",
        "/asset/",
        "/images/",
        "/image/",
        "/img/",
        "/icons/",
        "/icon/",
        "/favicon",
        "/fonts/",
        "/scripts/",
        "/javascript/",
        "/libraries/",
        "/static/",
        "/css/",
        "/js/",
    ]

    return any(part in lower for part in blocked_parts)


def is_schema_or_metadata_url(url: str) -> bool:
    lower = url.lower()

    blocked = [
        "/home/schema/",
        "/schemadocumentation/",
        "/developer/",
        "/apidocumentation/",
        "github.com",
        "raw.githubusercontent.com",
        "open-contracting-extensions",
        "standard.open-contracting.org",
        "open-contracting.org/profiles",
        "extension.json",
        "release-schema.json",
        "record-schema.json",
        "package-schema.json",
        "documenttype.csv",
        "codelist",
        "codelists",
        "/schema/",
        "/schemas/",
        "sample-xml",
        "sample-base64",
        "/sample",
        "/xsd/",
        "/xslt/",
        "swagger",
        "openapi",
    ]

    return any(item in lower for item in blocked)


def is_useless_page_url(url: str) -> bool:
    """
    Generic noise-page blocker.

    No domain-specific logic.
    These are common non-content pages that waste crawl budget.
    You can also control this from .env later by adding
    BLOCK_PAGE_URL_CONTAINS if config.py supports it.
    """

    lower = url.lower()

    default_blocked = [
        "signin",
        "sign-in",
        "signedout",
        "login",
        "logout",
        "account",
        "password",
        "profile",
        "register",
        "signup",
        "sign-up",
        "user-testing",
        "cookie",
        "cookies",
        "privacy",
        "terms",
        "accessibility",
        "contact",
        "feedback",
        "help",
        "support",
        "about",
        "notice-types",
        "noticetypes",
        "publishednotice/changes",
        "language?",
    ]

    custom_value = getattr(settings, "block_page_url_contains", "")
    custom_blocked = [
        item.strip().lower()
        for item in str(custom_value).split(",")
        if item.strip()
    ]

    blocked = custom_blocked or default_blocked

    return any(item in lower for item in blocked)



def is_search_or_listing_url(url: str) -> bool:
    parsed = urlparse(url)
    path = parsed.path.lower()
    query = parsed.query.lower()

    if path.startswith("/search"):
        return True

    if "/search/results" in path:
        return True

    if "origin=searchresults" in query:
        return True

    if re.search(r"(^|&)page=\d+", query):
        return True

    return False


def is_find_tender_root_or_search_noise(url: str, *, start_url: str) -> bool:
    if not same_domain(url, start_url):
        return False

    parsed = urlparse(url)
    path = parsed.path.lower().rstrip("/")
    query = parsed.query.lower()

    if path in {"", "/"}:
        return True

    if path.startswith("/search"):
        return True

    if path.startswith("/dashboard/notices/form/control/hierarchy/popup"):
        return True

    if "origin=searchresults" in query:
        return True

    if re.search(r"(^|&)page=\d+", query):
        return True

    return False


def has_document_extension(url: str) -> bool:
    ext = extension_from_url(url.lower())

    if ext in IMAGE_EXTENSIONS:
        return False

    return ext in settings.allowed_file_types_list


def has_blocked_output_extension(url: str) -> bool:
    ext = extension_from_url(url.lower())

    return ext in BLOCKED_OUTPUT_EXTENSIONS


def has_download_keyword(url: str) -> bool:
    lower = unquote(url.lower())

    return any(keyword in lower for keyword in EXTENSIONLESS_DOWNLOAD_KEYWORDS)


def is_document_candidate_url(url: str, notice_id: str | None = None) -> bool:
    """
    Generic document/download candidate detection.

    No domain-specific logic.
    Images are fully blocked.

    Accept:
    1. Direct document extension like .pdf, .docx, .xlsx, .zip.
    2. Strict extensionless download endpoints containing download/attachment/export.

    Reject:
    - HTML pages that only contain broad words like document/documents/file/open.
    """

    if not url:
        return False

    lower = url.lower().split("#")[0]

    if is_image_url(lower):
        return False

    if is_schema_or_metadata_url(lower):
        return False

    if has_blocked_output_extension(lower):
        return False

    if is_static_asset_url(lower):
        return False

    if has_document_extension(lower):
        return True

    if has_download_keyword(lower):
        return True

    return False


def is_download_candidate_url(url: str) -> bool:
    return is_document_candidate_url(url)


def is_external_page_allowed(
    url: str,
    *,
    base_url: str,
    next_depth: int,
) -> bool:
    """
    Generic external page rule.

    No hardcoded website/domain keyword.

    External HTML page is allowed only when:
    - FOLLOW_EXTERNAL_DOMAINS=true
    - next_depth <= MAX_EXTERNAL_PAGE_DEPTH
    - URL is not image/static/schema/login/contact/privacy/etc.
    - URL is not direct document/download candidate
    """

    if same_domain(url, base_url):
        return True

    if not settings.follow_external_domains:
        return False

    max_external_depth = getattr(settings, "max_external_page_depth", 2)

    if next_depth > max_external_depth:
        return False

    if is_image_url(url):
        return False

    if is_static_asset_url(url):
        return False

    if is_schema_or_metadata_url(url):
        return False

    if is_useless_page_url(url):
        return False

    if is_document_candidate_url(url):
        return False

    return True


def should_follow_page_url(
    url: str,
    *,
    base_url: str,
    max_depth: int,
    next_depth: int,
    block_search_pages: bool = True,
) -> bool:
    if not url:
        return False

    if next_depth > max_depth:
        return False

    if not is_external_page_allowed(
        url,
        base_url=base_url,
        next_depth=next_depth,
    ):
        return False

    if is_image_url(url):
        return False

    if is_static_asset_url(url):
        return False

    if is_schema_or_metadata_url(url):
        return False

    if is_useless_page_url(url):
        return False

    if is_document_candidate_url(url):
        return False

    if block_search_pages and is_search_or_listing_url(url):
        return False

    return True


def is_external_download_allowed(url: str, *, base_url: str) -> bool:
    if same_domain(url, base_url):
        return True

    if not settings.allow_external_download_links:
        return False

    return is_document_candidate_url(url)


def should_never_save_as_document(url: str, file_type: str | None = None) -> bool:
    ext = (file_type or extension_from_url(url) or "").lower().lstrip(".")

    if ext in IMAGE_EXTENSIONS:
        return True

    if ext in BLOCKED_OUTPUT_EXTENSIONS:
        return True

    if ext in STATIC_EXTENSIONS:
        return True

    if is_schema_or_metadata_url(url):
        return True

    return False


# ---------------------------------------------------------------------
# Backward compatibility functions
# ---------------------------------------------------------------------

def is_tender_related_url(url: str) -> bool:
    return bool(url) and not is_useless_page_url(url) and not is_schema_or_metadata_url(url)


def is_other_notice_url(url: str, notice_id: str | None) -> bool:
    return False


def is_trusted_external_tender_domain(url: str) -> bool:
    return True


def is_tender_related_page_url(
    url: str,
    *,
    start_url: str,
    notice_id: str | None,
    mode: str,
) -> bool:
    return should_follow_page_url(
        url,
        base_url=start_url,
        max_depth=settings.max_page_depth,
        next_depth=1,
        block_search_pages=settings.block_generic_search_pages,
    )


def is_current_notice_scope_url(
    url: str,
    *,
    start_url: str,
    notice_id: str | None,
) -> bool:
    return same_domain(url, start_url)


def is_current_notice_related_procurement_url(
    url: str,
    *,
    start_url: str,
    notice_id: str | None,
) -> bool:
    return False


def is_discovery_payload_url(url: str, notice_id: str | None = None) -> bool:
    lower = url.lower().rstrip("/")

    if not lower:
        return False

    return (
        "/ocds/releasepackage" in lower
        or "/ocds/recordpackage" in lower
        or "/ocds/record" in lower
        or "releasepackage" in lower
        or "recordpackage" in lower
    )


def is_probably_document_holder_page_url(url: str) -> bool:
    lower = unquote(url.lower())

    if is_image_url(lower):
        return False

    if is_document_candidate_url(lower):
        return False

    if is_static_asset_url(lower) or is_schema_or_metadata_url(lower) or is_useless_page_url(lower):
        return False

    return True
