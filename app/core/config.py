# from __future__ import annotations

# from functools import lru_cache
# from typing import List

# from pydantic import Field
# from pydantic_settings import BaseSettings, SettingsConfigDict


# class Settings(BaseSettings):
#     model_config = SettingsConfigDict(env_file='.env', env_file_encoding='utf-8', extra='ignore')

#     output_documents_dir: str = Field(default='output_documents', alias='OUTPUT_DOCUMENTS_DIR')
#     log_file: str = Field(default='app_logs/agent.log', alias='LOG_FILE')
#     log_level: str = Field(default='INFO', alias='LOG_LEVEL')

#     # Crawling
#     max_total_pages: int = Field(default=120, alias='MAX_TOTAL_PAGES')
#     max_page_depth: int = Field(default=5, alias='MAX_PAGE_DEPTH')
#     max_download_candidates: int = Field(default=500, alias='MAX_DOWNLOAD_CANDIDATES')
#     max_download_files: int = Field(default=150, alias='MAX_DOWNLOAD_FILES')
#     request_timeout_seconds: float = Field(default=45, alias='REQUEST_TIMEOUT_SECONDS')
#     download_timeout_seconds: float = Field(default=120, alias='DOWNLOAD_TIMEOUT_SECONDS')
#     http_retry_count: int = Field(default=6, alias='HTTP_RETRY_COUNT')
#     http_retry_backoff_seconds: float = Field(default=3, alias='HTTP_RETRY_BACKOFF_SECONDS')
#     rate_limit_sleep_seconds: float = Field(default=15, alias='RATE_LIMIT_SLEEP_SECONDS')
#     crawl_delay_seconds: float = Field(default=1.25, alias='CRAWL_DELAY_SECONDS')
#     download_delay_seconds: float = Field(default=1.75, alias='DOWNLOAD_DELAY_SECONDS')
#     follow_external_domains: bool = Field(default=False, alias='FOLLOW_EXTERNAL_DOMAINS')

#     # Modes:
#     # auto/smart => same-domain recursive crawl, but only tender/procurement/document-related pages.
#     # notice     => strict current notice scope only.
#     # site       => same-domain recursive crawl with the same tender filters.
#     default_crawl_mode: str = Field(default='auto', alias='DEFAULT_CRAWL_MODE')
#     block_generic_search_pages: bool = Field(default=True, alias='BLOCK_GENERIC_SEARCH_PAGES')

#     # Document behavior: intentionally excludes json/txt/xml so schema/API payloads are not saved as documents.
#     save_only_verified_tender_documents: bool = Field(default=True, alias='SAVE_ONLY_VERIFIED_TENDER_DOCUMENTS')
#     save_page_content_to_output: bool = Field(default=False, alias='SAVE_PAGE_CONTENT_TO_OUTPUT')
#     save_extracted_text_to_output: bool = Field(default=False, alias='SAVE_EXTRACTED_TEXT_TO_OUTPUT')
#     save_metadata_json_files: bool = Field(default=False, alias='SAVE_METADATA_JSON_FILES')
#     save_crawl_summary_json: bool = Field(default=True, alias='SAVE_CRAWL_SUMMARY_JSON')
#     process_ocds_discovery_payload: bool = Field(default=True, alias='PROCESS_OCDS_DISCOVERY_PAYLOAD')
#     download_notice_pdf_endpoint: bool = Field(default=True, alias='DOWNLOAD_NOTICE_PDF_ENDPOINT')
#     generate_notice_pdf_if_original_pdf_blocked: bool = Field(default=True, alias='GENERATE_NOTICE_PDF_IF_ORIGINAL_PDF_BLOCKED')
#     allowed_file_types: str = Field(default='pdf,doc,docx,xls,xlsx,csv,ppt,pptx,zip,rtf,odt,ods', alias='ALLOWED_FILE_TYPES')
#     max_file_size_bytes: int = Field(default=80_000_000, alias='MAX_FILE_SIZE_BYTES')

#     # ZIP behavior
#     unzip_downloaded_archives: bool = Field(default=True, alias='UNZIP_DOWNLOADED_ARCHIVES')
#     max_zip_extract_files: int = Field(default=200, alias='MAX_ZIP_EXTRACT_FILES')
#     max_zip_extract_total_bytes: int = Field(default=250_000_000, alias='MAX_ZIP_EXTRACT_TOTAL_BYTES')

#     # Optional Mistral verification. Empty key means deterministic fallback only.
#     mistral_api_key: str = Field(default='', alias='MISTRAL_API_KEY')
#     mistral_model: str = Field(default='mistral-small-latest', alias='MISTRAL_MODEL')
#     verify_with_mistral: bool = Field(default=False, alias='VERIFY_WITH_MISTRAL')

#     @property
#     def allowed_file_types_list(self) -> List[str]:
#         return [x.strip().lower().lstrip('.') for x in self.allowed_file_types.split(',') if x.strip()]


# @lru_cache
# def get_settings() -> Settings:
#     return Settings()


# settings = get_settings()




from __future__ import annotations

from functools import lru_cache
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    output_documents_dir: str = Field(default="output_documents", alias="OUTPUT_DOCUMENTS_DIR")
    log_file: str = Field(default="app_logs/agent.log", alias="LOG_FILE")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    # Crawling
    max_total_pages: int = Field(default=120, alias="MAX_TOTAL_PAGES")

    # IMPORTANT:
    # Abhi requirement ke hisaab se max depth 2 rakhenge.
    max_page_depth: int = Field(default=2, alias="MAX_PAGE_DEPTH")

    max_download_candidates: int = Field(default=500, alias="MAX_DOWNLOAD_CANDIDATES")
    max_download_files: int = Field(default=150, alias="MAX_DOWNLOAD_FILES")
    request_timeout_seconds: float = Field(default=45, alias="REQUEST_TIMEOUT_SECONDS")
    download_timeout_seconds: float = Field(default=120, alias="DOWNLOAD_TIMEOUT_SECONDS")
    http_retry_count: int = Field(default=6, alias="HTTP_RETRY_COUNT")
    http_retry_backoff_seconds: float = Field(default=3, alias="HTTP_RETRY_BACKOFF_SECONDS")
    rate_limit_sleep_seconds: float = Field(default=15, alias="RATE_LIMIT_SLEEP_SECONDS")
    crawl_delay_seconds: float = Field(default=1.25, alias="CRAWL_DELAY_SECONDS")
    download_delay_seconds: float = Field(default=1.75, alias="DOWNLOAD_DELAY_SECONDS")
    follow_external_domains: bool = Field(default=False, alias="FOLLOW_EXTERNAL_DOMAINS")
    
    follow_external_domains: bool = Field(default=False, alias='FOLLOW_EXTERNAL_DOMAINS')
     
# External HTML pages crawl not
# but external valid file/download/image links dynamically 
    allow_external_download_links: bool = Field(default=True, alias="ALLOW_EXTERNAL_DOWNLOAD_LINKS")
    max_external_page_depth: int = Field(default=2, alias="MAX_EXTERNAL_PAGE_DEPTH")

    # Modes:
    # Ab project generic website file collector hai.
    # Tender keyword based filtering use nahi hogi.
    default_crawl_mode: str = Field(default="auto", alias="DEFAULT_CRAWL_MODE")
    block_generic_search_pages: bool = Field(default=True, alias="BLOCK_GENERIC_SEARCH_PAGES")

    # Document behavior:
    # IMPORTANT:
    # Ab tender verification false rahegi because hume all valid files collect karni hain.
    save_only_verified_tender_documents: bool = Field(
        default=False,
        alias="SAVE_ONLY_VERIFIED_TENDER_DOCUMENTS"
    )

    save_page_content_to_output: bool = Field(default=False, alias="SAVE_PAGE_CONTENT_TO_OUTPUT")
    save_extracted_text_to_output: bool = Field(default=False, alias="SAVE_EXTRACTED_TEXT_TO_OUTPUT")
    save_metadata_json_files: bool = Field(default=False, alias="SAVE_METADATA_JSON_FILES")
    save_crawl_summary_json: bool = Field(default=True, alias="SAVE_CRAWL_SUMMARY_JSON")

    # Old options keep kar rahe hain, but generic collector me ye primary logic nahi honge.
    process_ocds_discovery_payload: bool = Field(default=False, alias="PROCESS_OCDS_DISCOVERY_PAYLOAD")
    download_notice_pdf_endpoint: bool = Field(default=False, alias="DOWNLOAD_NOTICE_PDF_ENDPOINT")
    generate_notice_pdf_if_original_pdf_blocked: bool = Field(
        default=False,
        alias="GENERATE_NOTICE_PDF_IF_ORIGINAL_PDF_BLOCKED"
    )

    # IMPORTANT:
    # Documents + images both allowed.
    allowed_file_types: str = Field(
        default="pdf,doc,docx,xls,xlsx,csv,ppt,pptx,zip,rtf,odt,ods,png,jpg,jpeg",
        alias="ALLOWED_FILE_TYPES"
    )

    max_file_size_bytes: int = Field(default=80_000_000, alias="MAX_FILE_SIZE_BYTES")

    # Generic downloadable endpoint keywords.
    # Example: /download/open?fr=...
    download_url_keywords: str = Field(
        default="download,attachment,file,document,open",
        alias="DOWNLOAD_URL_KEYWORDS"
    )

    # External download domains.
    # Page crawl same-domain rahega, but file download external domain se ho sakta hai.
    # Example: find-tender page se supplierregistration download link.
    allowed_external_download_domains: str = Field(
        default="supplierregistration.cabinetoffice.gov.uk",
        alias="ALLOWED_EXTERNAL_DOWNLOAD_DOMAINS"
    )

    # ZIP behavior
    unzip_downloaded_archives: bool = Field(default=True, alias="UNZIP_DOWNLOADED_ARCHIVES")
    max_zip_extract_files: int = Field(default=200, alias="MAX_ZIP_EXTRACT_FILES")
    max_zip_extract_total_bytes: int = Field(default=250_000_000, alias="MAX_ZIP_EXTRACT_TOTAL_BYTES")

    # MongoDB
    mongo_uri: str = Field(default="mongodb://localhost:27017", alias="MONGO_URI")
    mongo_db_name: str = Field(default="WebsiteFileCollectorDB", alias="MONGO_DB_NAME")
    mongo_runs_collection: str = Field(default="WebsiteScrapingRuns", alias="MONGO_RUNS_COLLECTION")
    mongo_documents_collection: str = Field(default="WebsiteDocuments", alias="MONGO_DOCUMENTS_COLLECTION")
    enable_mongo_storage: bool = Field(default=True, alias="ENABLE_MONGO_STORAGE")

    # Default audit/review fields
    default_review_status: str = Field(default="pending", alias="DEFAULT_REVIEW_STATUS")
    default_validated: bool = Field(default=False, alias="DEFAULT_VALIDATED")

    # Optional Mistral verification.
    # Abhi generic collector me use nahi karenge.
    mistral_api_key: str = Field(default="", alias="MISTRAL_API_KEY")
    mistral_model: str = Field(default="mistral-small-latest", alias="MISTRAL_MODEL")
    verify_with_mistral: bool = Field(default=False, alias="VERIFY_WITH_MISTRAL")

    @property
    def allowed_file_types_list(self) -> List[str]:
        return [
            x.strip().lower().lstrip(".")
            for x in self.allowed_file_types.split(",")
            if x.strip()
        ]

    @property
    def allowed_file_extensions_list(self) -> List[str]:
        return [f".{x}" for x in self.allowed_file_types_list]

    @property
    def download_url_keywords_list(self) -> List[str]:
        return [
            x.strip().lower()
            for x in self.download_url_keywords.split(",")
            if x.strip()
        ]

    @property
    def allowed_external_download_domains_list(self) -> List[str]:
        return [
            x.strip().lower()
            for x in self.allowed_external_download_domains.split(",")
            if x.strip()
        ]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()



allow_external_download_links: bool = Field(
    default=True,
    alias="ALLOW_EXTERNAL_DOWNLOAD_LINKS"
)



allowed_external_download_domains: str = Field(
    default="",
    alias="ALLOWED_EXTERNAL_DOWNLOAD_DOMAINS"
)