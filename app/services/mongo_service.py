# from __future__ import annotations

# from datetime import datetime, timezone
# from typing import Any, Dict, Iterable, List, Optional

# from bson import ObjectId
# from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorCollection, AsyncIOMotorDatabase

# from app.core.config import settings
# from app.utils.log import setup_logger

# logger = setup_logger(__name__)


# def utc_now_iso() -> str:
#     """
#     MongoDB me JSON-friendly date store karne ke liye ISO string.
#     """
#     return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# def json_safe(value: Any) -> Any:
#     """
#     MongoDB insert ke liye data ko safe banata hai.
#     ObjectId/datetime/pydantic HttpUrl jaisi values ko string me convert karta hai.
#     """
#     if isinstance(value, ObjectId):
#         return str(value)

#     if isinstance(value, datetime):
#         return value.replace(microsecond=0).isoformat()

#     if isinstance(value, dict):
#         return {str(k): json_safe(v) for k, v in value.items()}

#     if isinstance(value, list):
#         return [json_safe(v) for v in value]

#     if isinstance(value, tuple):
#         return [json_safe(v) for v in value]

#     return value


# class MongoService:
#     """
#     Generic Website File Collector ke liye MongoDB service.

#     Collections:
#     1. WebsiteScrapingRuns
#     2. WebsiteDocuments
#     """

#     def __init__(self) -> None:
#         self.enabled = settings.enable_mongo_storage

#         self.client: AsyncIOMotorClient | None = None
#         self.db: AsyncIOMotorDatabase | None = None
#         self.runs_collection: AsyncIOMotorCollection | None = None
#         self.documents_collection: AsyncIOMotorCollection | None = None

#         if self.enabled:
#             self.client = AsyncIOMotorClient(settings.mongo_uri)
#             self.db = self.client[settings.mongo_db_name]
#             self.runs_collection = self.db[settings.mongo_runs_collection]
#             self.documents_collection = self.db[settings.mongo_documents_collection]

#     async def ping(self) -> bool:
#         """
#         MongoDB connection test.
#         """
#         if not self.enabled:
#             logger.warning("MongoDB storage is disabled.")
#             return False

#         if self.client is None:
#             logger.error("MongoDB client is not initialized.")
#             return False

#         try:
#             await self.client.admin.command("ping")
#             logger.info("MongoDB connected successfully.")
#             return True
#         except Exception as exc:
#             logger.exception("MongoDB ping failed: %s", exc)
#             return False

#     async def close(self) -> None:
#         """
#         App shutdown par connection close karne ke liye.
#         """
#         if self.client is not None:
#             self.client.close()

#     def get_audit_fields(self, created_by: str | None = None) -> Dict[str, Any]:
#         """
#         Har document/archive/extracted file me ye common fields rahenge.
#         Unknown values ko None rakhenge.
#         """
#         return {
#             "createdDate": utc_now_iso(),
#             "modifiedDate": None,
#             "createdBy": created_by,
#             "modifiedBy": None,
#             "reviewedBy": None,
#             "reviewType": None,
#             "reviewStatus": settings.default_review_status,
#             "reviewedDate": None,
#             "validated": settings.default_validated,
#         }

#     async def create_run(
#         self,
#         *,
#         process_id: str,
#         run_id: str,
#         base_url: str,
#         request_payload: Dict[str, Any] | None = None,
#         created_by: str | None = None,
#     ) -> str | None:
#         """
#         Scraping run start hone par run record save karega.
#         """
#         if not self.enabled or self.runs_collection is None:
#             return None

#         now = utc_now_iso()

#         run_record = {
#             "processId": process_id,
#             "runId": run_id,
#             "baseUrl": base_url,
#             "status": "running",
#             "message": "Website file collection started.",
#             "requestPayload": json_safe(request_payload or {}),
#             "summary": {
#                 "totalPagesVisited": 0,
#                 "totalLinksFound": 0,
#                 "totalDownloadCandidates": 0,
#                 "totalFilesDownloaded": 0,
#                 "totalArchiveFiles": 0,
#                 "totalExtractedFiles": 0,
#                 "totalFailedDownloads": 0,
#                 "totalMongoRecordsInserted": 0,
#             },
#             "createdDate": now,
#             "modifiedDate": None,
#             "createdBy": created_by,
#             "modifiedBy": None,
#             "errorMessage": None,
#         }

#         try:
#             result = await self.runs_collection.insert_one(run_record)
#             return str(result.inserted_id)
#         except Exception as exc:
#             logger.exception("Failed to create run record in MongoDB: %s", exc)
#             return None

#     async def update_run(
#         self,
#         *,
#         run_id: str,
#         status: str,
#         summary: Dict[str, Any] | None = None,
#         message: str | None = None,
#         error_message: str | None = None,
#         modified_by: str | None = None,
#     ) -> bool:
#         """
#         Run complete/failed hone par summary update karega.
#         """
#         if not self.enabled or self.runs_collection is None:
#             return False

#         update_doc: Dict[str, Any] = {
#             "status": status,
#             "modifiedDate": utc_now_iso(),
#             "modifiedBy": modified_by,
#         }

#         if summary is not None:
#             update_doc["summary"] = json_safe(summary)

#         if message is not None:
#             update_doc["message"] = message

#         if error_message is not None:
#             update_doc["errorMessage"] = error_message

#         try:
#             result = await self.runs_collection.update_one(
#                 {"runId": run_id},
#                 {"$set": update_doc},
#             )
#             return result.modified_count > 0
#         except Exception as exc:
#             logger.exception("Failed to update run record in MongoDB: %s", exc)
#             return False

#     async def insert_document_record(self, record: Dict[str, Any]) -> str | None:
#         """
#         Normal document, image, archive, extracted_file sab isi se save honge.

#         recordType values:
#         - document
#         - archive
#         - extracted_file
#         """
#         if not self.enabled or self.documents_collection is None:
#             return None

#         try:
#             safe_record = json_safe(record)
#             result = await self.documents_collection.insert_one(safe_record)
#             return str(result.inserted_id)
#         except Exception as exc:
#             logger.exception("Failed to insert document record in MongoDB: %s", exc)
#             return None

#     async def insert_document_records(self, records: Iterable[Dict[str, Any]]) -> List[str]:
#         """
#         Multiple extracted ZIP child files ek saath insert karne ke liye.
#         """
#         if not self.enabled or self.documents_collection is None:
#             return []

#         safe_records = [json_safe(record) for record in records]

#         if not safe_records:
#             return []

#         try:
#             result = await self.documents_collection.insert_many(safe_records)
#             return [str(inserted_id) for inserted_id in result.inserted_ids]
#         except Exception as exc:
#             logger.exception("Failed to insert multiple document records in MongoDB: %s", exc)
#             return []

#     def build_base_document_record(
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
#         record_type: str,
#         file_name: str | None,
#         file_type: str | None,
#         content_type: str | None,
#         file_size_bytes: int | None,
#         local_path: str | None,
#         is_archive: bool,
#         is_extracted_from_archive: bool,
#         download_status: str,
#         extraction_status: str,
#         error_message: str | None = None,
#         created_by: str | None = None,
#         extra_fields: Dict[str, Any] | None = None,
#     ) -> Dict[str, Any]:
#         """
#         Common MongoDB document schema builder.

#         Isse normal document, image, ZIP archive, aur extracted child file record banega.
#         """

#         record: Dict[str, Any] = {
#             "processId": process_id,
#             "runId": run_id,

#             "baseUrl": base_url,
#             "parentUrl": parent_url,
#             "childUrl": child_url,

#             "documentUrl": document_url,
#             "linkText": link_text,
#             "documentLabel": document_label,

#             "depth": depth,
#             "recordType": record_type,

#             "fileName": file_name,
#             "fileType": file_type,
#             "contentType": content_type,
#             "fileSizeBytes": file_size_bytes,
#             "localPath": local_path,

#             "isArchive": is_archive,
#             "isExtractedFromArchive": is_extracted_from_archive,

#             "downloadStatus": download_status,
#             "extractionStatus": extraction_status,
#             "errorMessage": error_message,
#         }

#         record.update(self.get_audit_fields(created_by=created_by))

#         if extra_fields:
#             record.update(extra_fields)

#         return record


# mongo_service = MongoService()



# from __future__ import annotations

# from datetime import datetime, timezone
# from typing import Any, Dict, Iterable, List

# from bson import ObjectId
# from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorCollection, AsyncIOMotorDatabase

# from app.core.config import settings
# from app.utils.log import setup_logger

# logger = setup_logger(__name__)


# def utc_now_iso() -> str:
#     return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# def json_safe(value: Any) -> Any:
#     if isinstance(value, ObjectId):
#         return str(value)

#     if isinstance(value, datetime):
#         return value.replace(microsecond=0).isoformat()

#     if isinstance(value, dict):
#         return {str(k): json_safe(v) for k, v in value.items()}

#     if isinstance(value, list):
#         return [json_safe(v) for v in value]

#     if isinstance(value, tuple):
#         return [json_safe(v) for v in value]

#     return value


# class MongoService:
#     """
#     Collections:
#     1. WebsiteScrapingRuns
#     2. WebsiteDocuments
#     3. WebsiteExtractedFiles

#     WebsiteExtractedFiles collection me only 3 fields :
#     - fileName
#     - filePath
#     - websiteDocumentId
#     """

#     def __init__(self) -> None:
#         self.enabled = settings.enable_mongo_storage

#         self.client: AsyncIOMotorClient | None = None
#         self.db: AsyncIOMotorDatabase | None = None
#         self.runs_collection: AsyncIOMotorCollection | None = None
#         self.documents_collection: AsyncIOMotorCollection | None = None
#         self.extracted_files_collection: AsyncIOMotorCollection | None = None

#         if self.enabled:
#             self.client = AsyncIOMotorClient(settings.mongo_uri)
#             self.db = self.client[settings.mongo_db_name]
#             self.runs_collection = self.db[settings.mongo_runs_collection]
#             self.documents_collection = self.db[settings.mongo_documents_collection]

#             extracted_collection_name = getattr(
#                 settings,
#                 "mongo_extracted_files_collection",
#                 "WebsiteExtractedFiles",
#             )
#             self.extracted_files_collection = self.db[extracted_collection_name]

#     async def ping(self) -> bool:
#         if not self.enabled:
#             logger.warning("MongoDB storage is disabled.")
#             return False

#         if self.client is None:
#             logger.error("MongoDB client is not initialized.")
#             return False

#         try:
#             await self.client.admin.command("ping")
#             logger.info("MongoDB connected successfully.")
#             return True
#         except Exception as exc:
#             logger.exception("MongoDB ping failed: %s", exc)
#             return False

#     async def close(self) -> None:
#         if self.client is not None:
#             self.client.close()

#     def get_audit_fields(self, created_by: str | None = None) -> Dict[str, Any]:
#         return {
#             "createdDate": utc_now_iso(),
#             "modifiedDate": None,
#             "createdBy": created_by,
#             "modifiedBy": None,
#             "reviewedBy": None,
#             "reviewType": None,
#             "reviewStatus": settings.default_review_status,
#             "reviewedDate": None,
#             "validated": settings.default_validated,
#         }

#     async def create_run(
#         self,
#         *,
#         process_id: str,
#         run_id: str,
#         base_url: str,
#         request_payload: Dict[str, Any] | None = None,
#         created_by: str | None = None,
#     ) -> str | None:
#         if not self.enabled or self.runs_collection is None:
#             return None

#         now = utc_now_iso()

#         run_record = {
#             "processId": process_id,
#             "runId": run_id,
#             "baseUrl": base_url,
#             "status": "running",
#             "message": "Website file collection started.",
#             "requestPayload": json_safe(request_payload or {}),
#             "summary": {
#                 "totalPagesVisited": 0,
#                 "totalLinksFound": 0,
#                 "totalDownloadCandidates": 0,
#                 "totalFilesDownloaded": 0,
#                 "totalArchiveFiles": 0,
#                 "totalExtractedFiles": 0,
#                 "totalFailedDownloads": 0,
#                 "totalMongoRecordsInserted": 0,
#             },
#             "createdDate": now,
#             "modifiedDate": None,
#             "createdBy": created_by,
#             "modifiedBy": None,
#             "errorMessage": None,
#         }

#         try:
#             result = await self.runs_collection.insert_one(run_record)
#             return str(result.inserted_id)
#         except Exception as exc:
#             logger.exception("Failed to create run record in MongoDB: %s", exc)
#             return None

#     async def update_run(
#         self,
#         *,
#         run_id: str,
#         status: str,
#         summary: Dict[str, Any] | None = None,
#         message: str | None = None,
#         error_message: str | None = None,
#         modified_by: str | None = None,
#     ) -> bool:
#         if not self.enabled or self.runs_collection is None:
#             return False

#         update_doc: Dict[str, Any] = {
#             "status": status,
#             "modifiedDate": utc_now_iso(),
#             "modifiedBy": modified_by,
#         }

#         if summary is not None:
#             update_doc["summary"] = json_safe(summary)

#         if message is not None:
#             update_doc["message"] = message

#         if error_message is not None:
#             update_doc["errorMessage"] = error_message

#         try:
#             result = await self.runs_collection.update_one(
#                 {"runId": run_id},
#                 {"$set": update_doc},
#             )
#             return result.modified_count > 0
#         except Exception as exc:
#             logger.exception("Failed to update run record in MongoDB: %s", exc)
#             return False

#     async def insert_document_record(self, record: Dict[str, Any]) -> str | None:
#         if not self.enabled or self.documents_collection is None:
#             return None

#         try:
#             safe_record = json_safe(record)
#             result = await self.documents_collection.insert_one(safe_record)
#             return str(result.inserted_id)
#         except Exception as exc:
#             logger.exception("Failed to insert document record in MongoDB: %s", exc)
#             return None

#     async def insert_document_records(self, records: Iterable[Dict[str, Any]]) -> List[str]:
#         if not self.enabled or self.documents_collection is None:
#             return []

#         safe_records = [json_safe(record) for record in records]

#         if not safe_records:
#             return []

#         try:
#             result = await self.documents_collection.insert_many(safe_records)
#             return [str(inserted_id) for inserted_id in result.inserted_ids]
#         except Exception as exc:
#             logger.exception("Failed to insert multiple document records in MongoDB: %s", exc)
#             return []

#     async def insert_extracted_file_reference(
#         self,
#         *,
#         file_name: str,
#         file_path: str,
#         website_document_id: str,
#     ) -> str | None:
#         """
#         WebsiteExtractedFiles collection me only 3 fields insert karega:
#         1. fileName
#         2. filePath
#         3. websiteDocumentId
#         """
#         if not self.enabled or self.extracted_files_collection is None:
#             return None

#         try:
#             if ObjectId.is_valid(website_document_id):
#                 website_document_object_id: Any = ObjectId(website_document_id)
#             else:
#                 website_document_object_id = website_document_id

#             record = {
#                 "fileName": file_name,
#                 "filePath": file_path,
#                 "websiteDocumentId": website_document_object_id,
#             }

#             result = await self.extracted_files_collection.insert_one(record)
#             return str(result.inserted_id)

#         except Exception as exc:
#             logger.exception("Failed to insert extracted file reference in MongoDB: %s", exc)
#             return None

#     def build_base_document_record(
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
#         record_type: str,
#         file_name: str | None,
#         file_type: str | None,
#         content_type: str | None,
#         file_size_bytes: int | None,
#         local_path: str | None,
#         is_archive: bool,
#         is_extracted_from_archive: bool,
#         download_status: str,
#         extraction_status: str,
#         error_message: str | None = None,
#         created_by: str | None = None,
#         extra_fields: Dict[str, Any] | None = None,
#     ) -> Dict[str, Any]:
#         record: Dict[str, Any] = {
#             "processId": process_id,
#             "runId": run_id,
#             "baseUrl": base_url,
#             "parentUrl": parent_url,
#             "childUrl": child_url,
#             "documentUrl": document_url,
#             "linkText": link_text,
#             "documentLabel": document_label,
#             "depth": depth,
#             "recordType": record_type,
#             "fileName": file_name,
#             "fileType": file_type,
#             "contentType": content_type,
#             "fileSizeBytes": file_size_bytes,
#             "localPath": local_path,
#             "isArchive": is_archive,
#             "isExtractedFromArchive": is_extracted_from_archive,
#             "downloadStatus": download_status,
#             "extractionStatus": extraction_status,
#             "errorMessage": error_message,
#         }

#         record.update(self.get_audit_fields(created_by=created_by))

#         if extra_fields:
#             record.update(extra_fields)

#         return record


# mongo_service = MongoService()








# from __future__ import annotations

# import os
# from datetime import datetime, timezone
# from typing import Any, Dict, Iterable, List

# from bson import ObjectId
# from pymongo.errors import DuplicateKeyError
# from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorCollection, AsyncIOMotorDatabase

# from app.core.config import settings
# from app.utils.log import setup_logger

# logger = setup_logger(__name__)


# def utc_now_iso() -> str:
#     return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# def json_safe(value: Any) -> Any:
#     if isinstance(value, ObjectId):
#         return str(value)

#     if isinstance(value, datetime):
#         return value.replace(microsecond=0).isoformat()

#     if isinstance(value, dict):
#         return {str(k): json_safe(v) for k, v in value.items()}

#     if isinstance(value, list):
#         return [json_safe(v) for v in value]

#     if isinstance(value, tuple):
#         return [json_safe(v) for v in value]

#     return value


# class MongoService:
#     """
#     Collections:
#     1. WebsiteScrapingRuns
#     2. WebsiteDocuments
#     3. WebsiteExtractedFiles

#     WebsiteExtractedFiles collection me only 3 fields :
#     - fileName
#     - filePath
#     - websiteDocumentId
#     """

#     def __init__(self) -> None:
#         self.enabled = settings.enable_mongo_storage

#         self.client: AsyncIOMotorClient | None = None
#         self.db: AsyncIOMotorDatabase | None = None
#         self.runs_collection: AsyncIOMotorCollection | None = None
#         self.documents_collection: AsyncIOMotorCollection | None = None
#         self.extracted_files_collection: AsyncIOMotorCollection | None = None
#         self.master_urls_collection: AsyncIOMotorCollection | None = None

#         if self.enabled:
#             self.client = AsyncIOMotorClient(settings.mongo_uri)
#             self.db = self.client[settings.mongo_db_name]
#             self.runs_collection = self.db[settings.mongo_runs_collection]
#             self.documents_collection = self.db[settings.mongo_documents_collection]

#             extracted_collection_name = getattr(
#                 settings,
#                 "mongo_extracted_files_collection",
#                 "WebsiteExtractedFiles",
#             )
#             self.extracted_files_collection = self.db[extracted_collection_name]

#             master_urls_collection_name = os.getenv(
#                 "MONGO_MASTER_URLS_COLLECTION",
#                 getattr(settings, "mongo_master_urls_collection", "WebsiteMasterUrls"),
#             )
#             self.master_urls_collection = self.db[master_urls_collection_name]

#     async def ping(self) -> bool:
#         if not self.enabled:
#             logger.warning("MongoDB storage is disabled.")
#             return False

#         if self.client is None:
#             logger.error("MongoDB client is not initialized.")
#             return False

#         try:
#             await self.client.admin.command("ping")
#             await self.ensure_indexes()
#             logger.info("MongoDB connected successfully.")
#             return True
#         except Exception as exc:
#             logger.exception("MongoDB ping failed: %s", exc)
#             return False

#     async def close(self) -> None:
#         if self.client is not None:
#             self.client.close()

#     async def ensure_indexes(self) -> None:
#         """
#         WebsiteMasterUrls collection me normalizedBaseUrl par unique index banata hai.
#         """
#         if not self.enabled or self.master_urls_collection is None:
#             return

#         try:
#             await self.master_urls_collection.create_index(
#                 "normalizedBaseUrl",
#                 unique=True,
#                 name="uniq_normalizedBaseUrl",
#             )
#         except Exception as exc:
#             logger.exception("Failed to create master URL unique index: %s", exc)

#     async def reserve_master_url(
#         self,
#         *,
#         base_url: str,
#         normalized_base_url: str,
#         process_id: str,
#         run_id: str,
#         created_by: str | None = None,
#     ) -> Dict[str, Any]:
#         """
#         Base URL ko WebsiteMasterUrls collection me reserve karta hai.

#         allowed=True  => URL new hai, crawl continue karo.
#         allowed=False => URL pehle se exists hai, crawl skip karo.
#         """
#         if not self.enabled or self.master_urls_collection is None:
#             return {
#                 "allowed": True,
#                 "masterUrlId": None,
#                 "existingRecord": None,
#                 "reason": "mongo_disabled",
#             }

#         try:
#             existing = await self.master_urls_collection.find_one(
#                 {"normalizedBaseUrl": normalized_base_url}
#             )

#             if existing:
#                 return {
#                     "allowed": False,
#                     "masterUrlId": str(existing.get("_id")),
#                     "existingRecord": json_safe(existing),
#                     "reason": "already_exists",
#                 }

#             now = utc_now_iso()

#             record = {
#                 "baseUrl": base_url,
#                 "normalizedBaseUrl": normalized_base_url,
#                 "status": "running",
#                 "processId": process_id,
#                 "runId": run_id,
#                 "createdDate": now,
#                 "modifiedDate": None,
#                 "createdBy": created_by,
#                 "modifiedBy": None,
#                 "message": "Base URL reserved for crawling.",
#             }

#             result = await self.master_urls_collection.insert_one(record)

#             return {
#                 "allowed": True,
#                 "masterUrlId": str(result.inserted_id),
#                 "existingRecord": None,
#                 "reason": "new_url_reserved",
#             }

#         except DuplicateKeyError:
#             existing = await self.master_urls_collection.find_one(
#                 {"normalizedBaseUrl": normalized_base_url}
#             )
#             return {
#                 "allowed": False,
#                 "masterUrlId": str(existing.get("_id")) if existing else None,
#                 "existingRecord": json_safe(existing) if existing else None,
#                 "reason": "duplicate_key",
#             }

#         except Exception as exc:
#             logger.exception("Master URL reservation failed, crawl will continue: %s", exc)
#             return {
#                 "allowed": True,
#                 "masterUrlId": None,
#                 "existingRecord": None,
#                 "reason": "reservation_error_continue",
#             }

#     async def update_master_url_status(
#         self,
#         *,
#         normalized_base_url: str,
#         status: str,
#         message: str | None = None,
#         process_id: str | None = None,
#         run_id: str | None = None,
#         modified_by: str | None = None,
#     ) -> bool:
#         """
#         Crawl complete/failed hone par WebsiteMasterUrls status update karta hai.
#         """
#         if not self.enabled or self.master_urls_collection is None:
#             return False

#         update_doc: Dict[str, Any] = {
#             "status": status,
#             "modifiedDate": utc_now_iso(),
#             "modifiedBy": modified_by,
#         }

#         if message is not None:
#             update_doc["message"] = message

#         if process_id is not None:
#             update_doc["processId"] = process_id

#         if run_id is not None:
#             update_doc["runId"] = run_id

#         try:
#             result = await self.master_urls_collection.update_one(
#                 {"normalizedBaseUrl": normalized_base_url},
#                 {"$set": update_doc},
#             )
#             return result.modified_count > 0
#         except Exception as exc:
#             logger.exception("Failed to update master URL status in MongoDB: %s", exc)
#             return False

#     def get_audit_fields(self, created_by: str | None = None) -> Dict[str, Any]:
#         return {
#             "createdDate": utc_now_iso(),
#             "modifiedDate": None,
#             "createdBy": created_by,
#             "modifiedBy": None,
#             "reviewedBy": None,
#             "reviewType": None,
#             "reviewStatus": settings.default_review_status,
#             "reviewedDate": None,
#             "validated": settings.default_validated,
#         }

#     async def create_run(
#         self,
#         *,
#         process_id: str,
#         run_id: str,
#         base_url: str,
#         request_payload: Dict[str, Any] | None = None,
#         created_by: str | None = None,
#     ) -> str | None:
#         if not self.enabled or self.runs_collection is None:
#             return None

#         now = utc_now_iso()

#         run_record = {
#             "processId": process_id,
#             "runId": run_id,
#             "baseUrl": base_url,
#             "status": "running",
#             "message": "Website file collection started.",
#             "requestPayload": json_safe(request_payload or {}),
#             "summary": {
#                 "totalPagesVisited": 0,
#                 "totalLinksFound": 0,
#                 "totalDownloadCandidates": 0,
#                 "totalFilesDownloaded": 0,
#                 "totalArchiveFiles": 0,
#                 "totalExtractedFiles": 0,
#                 "totalFailedDownloads": 0,
#                 "totalMongoRecordsInserted": 0,
#             },
#             "createdDate": now,
#             "modifiedDate": None,
#             "createdBy": created_by,
#             "modifiedBy": None,
#             "errorMessage": None,
#         }

#         try:
#             result = await self.runs_collection.insert_one(run_record)
#             return str(result.inserted_id)
#         except Exception as exc:
#             logger.exception("Failed to create run record in MongoDB: %s", exc)
#             return None

#     async def update_run(
#         self,
#         *,
#         run_id: str,
#         status: str,
#         summary: Dict[str, Any] | None = None,
#         message: str | None = None,
#         error_message: str | None = None,
#         modified_by: str | None = None,
#     ) -> bool:
#         if not self.enabled or self.runs_collection is None:
#             return False

#         update_doc: Dict[str, Any] = {
#             "status": status,
#             "modifiedDate": utc_now_iso(),
#             "modifiedBy": modified_by,
#         }

#         if summary is not None:
#             update_doc["summary"] = json_safe(summary)

#         if message is not None:
#             update_doc["message"] = message

#         if error_message is not None:
#             update_doc["errorMessage"] = error_message

#         try:
#             result = await self.runs_collection.update_one(
#                 {"runId": run_id},
#                 {"$set": update_doc},
#             )
#             return result.modified_count > 0
#         except Exception as exc:
#             logger.exception("Failed to update run record in MongoDB: %s", exc)
#             return False

#     async def insert_document_record(self, record: Dict[str, Any]) -> str | None:
#         if not self.enabled or self.documents_collection is None:
#             return None

#         try:
#             safe_record = json_safe(record)
#             result = await self.documents_collection.insert_one(safe_record)
#             return str(result.inserted_id)
#         except Exception as exc:
#             logger.exception("Failed to insert document record in MongoDB: %s", exc)
#             return None

#     async def insert_document_records(self, records: Iterable[Dict[str, Any]]) -> List[str]:
#         if not self.enabled or self.documents_collection is None:
#             return []

#         safe_records = [json_safe(record) for record in records]

#         if not safe_records:
#             return []

#         try:
#             result = await self.documents_collection.insert_many(safe_records)
#             return [str(inserted_id) for inserted_id in result.inserted_ids]
#         except Exception as exc:
#             logger.exception("Failed to insert multiple document records in MongoDB: %s", exc)
#             return []

#     async def insert_extracted_file_reference(
#         self,
#         *,
#         file_name: str,
#         file_path: str,
#         website_document_id: str,
#     ) -> str | None:
#         """
#         WebsiteExtractedFiles collection me only 3 fields insert karega:
#         1. fileName
#         2. filePath
#         3. websiteDocumentId
#         """
#         if not self.enabled or self.extracted_files_collection is None:
#             return None

#         try:
#             if ObjectId.is_valid(website_document_id):
#                 website_document_object_id: Any = ObjectId(website_document_id)
#             else:
#                 website_document_object_id = website_document_id

#             record = {
#                 "fileName": file_name,
#                 "filePath": file_path,
#                 "websiteDocumentId": website_document_object_id,
#             }

#             result = await self.extracted_files_collection.insert_one(record)
#             return str(result.inserted_id)

#         except Exception as exc:
#             logger.exception("Failed to insert extracted file reference in MongoDB: %s", exc)
#             return None

#     def build_base_document_record(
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
#         record_type: str,
#         file_name: str | None,
#         file_type: str | None,
#         content_type: str | None,
#         file_size_bytes: int | None,
#         local_path: str | None,
#         is_archive: bool,
#         is_extracted_from_archive: bool,
#         download_status: str,
#         extraction_status: str,
#         error_message: str | None = None,
#         created_by: str | None = None,
#         extra_fields: Dict[str, Any] | None = None,
#     ) -> Dict[str, Any]:
#         record: Dict[str, Any] = {
#             "processId": process_id,
#             "runId": run_id,
#             "baseUrl": base_url,
#             "parentUrl": parent_url,
#             "childUrl": child_url,
#             "documentUrl": document_url,
#             "linkText": link_text,
#             "documentLabel": document_label,
#             "depth": depth,
#             "recordType": record_type,
#             "fileName": file_name,
#             "fileType": file_type,
#             "contentType": content_type,
#             "fileSizeBytes": file_size_bytes,
#             "localPath": local_path,
#             "isArchive": is_archive,
#             "isExtractedFromArchive": is_extracted_from_archive,
#             "downloadStatus": download_status,
#             "extractionStatus": extraction_status,
#             "errorMessage": error_message,
#         }

#         record.update(self.get_audit_fields(created_by=created_by))

#         if extra_fields:
#             record.update(extra_fields)

#         return record


# mongo_service = MongoService()





from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorCollection, AsyncIOMotorDatabase
from pymongo.errors import DuplicateKeyError

from app.core.config import settings
from app.utils.log import setup_logger

logger = setup_logger(__name__)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def json_safe(value: Any) -> Any:
    if isinstance(value, ObjectId):
        return str(value)

    if isinstance(value, datetime):
        return value.replace(microsecond=0).isoformat()

    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}

    if isinstance(value, list):
        return [json_safe(v) for v in value]

    if isinstance(value, tuple):
        return [json_safe(v) for v in value]

    return value


class MongoService:
    """
    Collections:
    1. WebsiteScrapingRuns
    2. WebsiteDocuments
    3. WebsiteExtractedFiles
    4. WebsiteMasterUrls

    reloadFlag rule:
    - Default false.
    - true only applies to the current request.
    - reload true keeps the same masterUrlId, deletes old related document records,
      then allows fresh scraping.
    """

    def __init__(self) -> None:
        self.enabled = settings.enable_mongo_storage

        self.client: AsyncIOMotorClient | None = None
        self.db: AsyncIOMotorDatabase | None = None
        self.runs_collection: AsyncIOMotorCollection | None = None
        self.documents_collection: AsyncIOMotorCollection | None = None
        self.extracted_files_collection: AsyncIOMotorCollection | None = None
        self.master_urls_collection: AsyncIOMotorCollection | None = None

        if self.enabled:
            self.client = AsyncIOMotorClient(settings.mongo_uri)
            self.db = self.client[settings.mongo_db_name]
            self.runs_collection = self.db[settings.mongo_runs_collection]
            self.documents_collection = self.db[settings.mongo_documents_collection]

            extracted_collection_name = getattr(
                settings,
                "mongo_extracted_files_collection",
                "WebsiteExtractedFiles",
            )
            self.extracted_files_collection = self.db[extracted_collection_name]

            master_urls_collection_name = os.getenv(
                "MONGO_MASTER_URLS_COLLECTION",
                getattr(settings, "mongo_master_urls_collection", "WebsiteMasterUrls"),
            )
            self.master_urls_collection = self.db[master_urls_collection_name]

    async def ping(self) -> bool:
        if not self.enabled:
            logger.warning("MongoDB storage is disabled.")
            return False

        if self.client is None:
            logger.error("MongoDB client is not initialized.")
            return False

        try:
            await self.client.admin.command("ping")
            await self.ensure_indexes()
            logger.info("MongoDB connected successfully.")
            return True
        except Exception as exc:
            logger.exception("MongoDB ping failed: %s", exc)
            return False

    async def close(self) -> None:
        if self.client is not None:
            self.client.close()

    async def ensure_indexes(self) -> None:
        """
        Required indexes:
        - WebsiteMasterUrls.normalizedBaseUrl unique
        - WebsiteDocuments.masterUrlId for reload cleanup
        - WebsiteExtractedFiles.websiteDocumentId for reload cleanup
        """
        if not self.enabled:
            return

        try:
            if self.master_urls_collection is not None:
                await self.master_urls_collection.create_index(
                    "normalizedBaseUrl",
                    unique=True,
                    name="uniq_normalizedBaseUrl",
                )

            if self.documents_collection is not None:
                await self.documents_collection.create_index(
                    "masterUrlId",
                    name="idx_masterUrlId",
                )

            if self.extracted_files_collection is not None:
                await self.extracted_files_collection.create_index(
                    "websiteDocumentId",
                    name="idx_websiteDocumentId",
                )

        except Exception as exc:
            logger.exception("Failed to create MongoDB indexes: %s", exc)

    async def prepare_master_url_for_run(
        self,
        *,
        base_url: str,
        normalized_base_url: str,
        process_id: str,
        run_id: str,
        reload_flag: bool = False,
        created_by: str | None = None,
    ) -> Dict[str, Any]:
        """
        Final master URL decision method.

        Case 1:
        New baseUrl
        -> create WebsiteMasterUrls entry
        -> allowed=True

        Case 2:
        Existing baseUrl + reloadFlag=false
        -> allowed=False
        -> caller should skip crawl

        Case 3:
        Existing baseUrl + reloadFlag=true
        -> same masterUrlId use
        -> delete only old WebsiteDocuments + related WebsiteExtractedFiles
        -> allowed=True
        """
        if not self.enabled or self.master_urls_collection is None:
            return {
                "allowed": True,
                "masterUrlId": None,
                "existingRecord": None,
                "reason": "mongo_disabled",
                "reloadFlag": reload_flag,
                "cleanupSummary": {},
            }

        try:
            existing = await self.master_urls_collection.find_one(
                {"normalizedBaseUrl": normalized_base_url}
            )

            if existing:
                master_url_id = str(existing.get("_id"))

                if not reload_flag:
                    return {
                        "allowed": False,
                        "masterUrlId": master_url_id,
                        "existingRecord": json_safe(existing),
                        "reason": "already_exists_reload_false",
                        "reloadFlag": False,
                        "cleanupSummary": {},
                    }

                cleanup_summary = await self.cleanup_master_url_documents(
                    master_url_id=master_url_id,
                )

                now = utc_now_iso()

                await self.master_urls_collection.update_one(
                    {"_id": existing["_id"]},
                    {
                        "$set": {
                            "status": "reloading",
                            "processId": process_id,
                            "runId": run_id,
                            "lastRunId": run_id,
                            "lastReloadStartedDate": now,
                            "modifiedDate": now,
                            "modifiedBy": created_by,
                            "message": "Reload requested. Old related documents deleted. Fresh scraping started.",
                        }
                    },
                )

                return {
                    "allowed": True,
                    "masterUrlId": master_url_id,
                    "existingRecord": json_safe(existing),
                    "reason": "reload_true_cleanup_done",
                    "reloadFlag": True,
                    "cleanupSummary": cleanup_summary,
                }

            now = utc_now_iso()

            record = {
                "baseUrl": base_url,
                "normalizedBaseUrl": normalized_base_url,
                "status": "running",
                "processId": process_id,
                "runId": run_id,
                "lastRunId": run_id,
                "createdDate": now,
                "modifiedDate": None,
                "createdBy": created_by,
                "modifiedBy": None,
                "lastCompletedDate": None,
                "lastReloadDate": None,
                "lastReloadStartedDate": None,
                "reloadCount": 0,
                "message": "Base URL reserved for crawling.",
            }

            result = await self.master_urls_collection.insert_one(record)

            return {
                "allowed": True,
                "masterUrlId": str(result.inserted_id),
                "existingRecord": None,
                "reason": "new_url_reserved",
                "reloadFlag": False,
                "cleanupSummary": {},
            }

        except DuplicateKeyError:
            existing = await self.master_urls_collection.find_one(
                {"normalizedBaseUrl": normalized_base_url}
            )

            if existing and reload_flag:
                master_url_id = str(existing.get("_id"))
                cleanup_summary = await self.cleanup_master_url_documents(
                    master_url_id=master_url_id,
                )

                now = utc_now_iso()

                await self.master_urls_collection.update_one(
                    {"_id": existing["_id"]},
                    {
                        "$set": {
                            "status": "reloading",
                            "processId": process_id,
                            "runId": run_id,
                            "lastRunId": run_id,
                            "lastReloadStartedDate": now,
                            "modifiedDate": now,
                            "modifiedBy": created_by,
                            "message": "Reload requested after duplicate race. Fresh scraping started.",
                        }
                    },
                )

                return {
                    "allowed": True,
                    "masterUrlId": master_url_id,
                    "existingRecord": json_safe(existing),
                    "reason": "duplicate_key_reload_true_cleanup_done",
                    "reloadFlag": True,
                    "cleanupSummary": cleanup_summary,
                }

            return {
                "allowed": False,
                "masterUrlId": str(existing.get("_id")) if existing else None,
                "existingRecord": json_safe(existing) if existing else None,
                "reason": "duplicate_key_reload_false",
                "reloadFlag": False,
                "cleanupSummary": {},
            }

        except Exception as exc:
            logger.exception("Master URL preparation failed, crawl will continue: %s", exc)
            return {
                "allowed": True,
                "masterUrlId": None,
                "existingRecord": None,
                "reason": "master_url_error_continue",
                "reloadFlag": reload_flag,
                "cleanupSummary": {},
            }

    async def reserve_master_url(
        self,
        *,
        base_url: str,
        normalized_base_url: str,
        process_id: str,
        run_id: str,
        created_by: str | None = None,
    ) -> Dict[str, Any]:
        """
        Backward compatibility wrapper.
        Old behavior means reloadFlag=false.
        """
        return await self.prepare_master_url_for_run(
            base_url=base_url,
            normalized_base_url=normalized_base_url,
            process_id=process_id,
            run_id=run_id,
            reload_flag=False,
            created_by=created_by,
        )

    async def cleanup_master_url_documents(
        self,
        *,
        master_url_id: str,
    ) -> Dict[str, Any]:
        """
        reloadFlag=true par sirf same masterUrlId ke old records delete karta hai.

        Important:
        - WebsiteMasterUrls record delete nahi hota.
        - Full collections truncate nahi hoti.
        - WebsiteExtractedFiles me websiteDocumentId ke basis par related references delete hote hain.
        """
        summary: Dict[str, Any] = {
            "masterUrlId": master_url_id,
            "websiteDocumentsDeleted": 0,
            "websiteExtractedFilesDeleted": 0,
            "oldRunIds": [],
            "oldLocalPaths": [],
        }

        if not self.enabled or self.documents_collection is None:
            return summary

        try:
            old_docs = await self.documents_collection.find(
                {"masterUrlId": master_url_id},
                {"_id": 1, "runId": 1, "localPath": 1},
            ).to_list(length=None)

            document_object_ids = [
                doc["_id"]
                for doc in old_docs
                if doc.get("_id") is not None
            ]

            document_string_ids = [
                str(doc_id)
                for doc_id in document_object_ids
            ]

            summary["oldRunIds"] = sorted(
                {
                    str(doc.get("runId"))
                    for doc in old_docs
                    if doc.get("runId")
                }
            )

            summary["oldLocalPaths"] = [
                str(doc.get("localPath"))
                for doc in old_docs
                if doc.get("localPath")
            ]

            if self.extracted_files_collection is not None and document_object_ids:
                extracted_delete_result = await self.extracted_files_collection.delete_many(
                    {
                        "websiteDocumentId": {
                            "$in": document_object_ids + document_string_ids,
                        }
                    }
                )
                summary["websiteExtractedFilesDeleted"] = extracted_delete_result.deleted_count

            documents_delete_result = await self.documents_collection.delete_many(
                {"masterUrlId": master_url_id}
            )
            summary["websiteDocumentsDeleted"] = documents_delete_result.deleted_count

            return summary

        except Exception as exc:
            logger.exception("Failed to cleanup old records for masterUrlId=%s: %s", master_url_id, exc)
            summary["error"] = str(exc)
            return summary

    async def update_master_url_status(
        self,
        *,
        status: str,
        normalized_base_url: str | None = None,
        master_url_id: str | None = None,
        message: str | None = None,
        process_id: str | None = None,
        run_id: str | None = None,
        modified_by: str | None = None,
        is_reload: bool = False,
    ) -> bool:
        """
        Crawl complete/failed hone par WebsiteMasterUrls status update karta hai.

        is_reload=True and status=completed:
        - reloadCount increment
        - lastReloadDate set
        """
        if not self.enabled or self.master_urls_collection is None:
            return False

        if master_url_id and ObjectId.is_valid(master_url_id):
            query: Dict[str, Any] = {"_id": ObjectId(master_url_id)}
        elif normalized_base_url:
            query = {"normalizedBaseUrl": normalized_base_url}
        else:
            logger.warning("update_master_url_status skipped: master_url_id/normalized_base_url missing.")
            return False

        now = utc_now_iso()

        update_doc: Dict[str, Any] = {
            "status": status,
            "modifiedDate": now,
            "modifiedBy": modified_by,
        }

        if message is not None:
            update_doc["message"] = message

        if process_id is not None:
            update_doc["processId"] = process_id

        if run_id is not None:
            update_doc["runId"] = run_id
            update_doc["lastRunId"] = run_id

        if status == "completed":
            update_doc["lastCompletedDate"] = now

        update_operation: Dict[str, Any] = {
            "$set": update_doc,
        }

        if is_reload and status == "completed":
            update_doc["lastReloadDate"] = now
            update_operation["$inc"] = {"reloadCount": 1}

        try:
            result = await self.master_urls_collection.update_one(
                query,
                update_operation,
            )
            return result.modified_count > 0
        except Exception as exc:
            logger.exception("Failed to update master URL status in MongoDB: %s", exc)
            return False

    def get_audit_fields(self, created_by: str | None = None) -> Dict[str, Any]:
        return {
            "createdDate": utc_now_iso(),
            "modifiedDate": None,
            "createdBy": created_by,
            "modifiedBy": None,
            "reviewedBy": None,
            "reviewType": None,
            "reviewStatus": settings.default_review_status,
            "reviewedDate": None,
            "validated": settings.default_validated,
        }

    async def create_run(
        self,
        *,
        process_id: str,
        run_id: str,
        base_url: str,
        master_url_id: str | None = None,
        normalized_base_url: str | None = None,
        reload_flag: bool = False,
        request_payload: Dict[str, Any] | None = None,
        created_by: str | None = None,
    ) -> str | None:
        if not self.enabled or self.runs_collection is None:
            return None

        now = utc_now_iso()

        run_record = {
            "processId": process_id,
            "runId": run_id,
            "baseUrl": base_url,
            "masterUrlId": master_url_id,
            "normalizedBaseUrl": normalized_base_url,
            "reloadFlag": reload_flag,
            "status": "running",
            "message": "Website file collection started.",
            "requestPayload": json_safe(request_payload or {}),
            "summary": {
                "totalPagesVisited": 0,
                "totalLinksFound": 0,
                "totalDownloadCandidates": 0,
                "totalFilesDownloaded": 0,
                "totalArchiveFiles": 0,
                "totalExtractedFiles": 0,
                "totalFailedDownloads": 0,
                "totalMongoRecordsInserted": 0,
            },
            "createdDate": now,
            "modifiedDate": None,
            "createdBy": created_by,
            "modifiedBy": None,
            "errorMessage": None,
        }

        try:
            result = await self.runs_collection.insert_one(json_safe(run_record))
            return str(result.inserted_id)
        except Exception as exc:
            logger.exception("Failed to create run record in MongoDB: %s", exc)
            return None

    async def update_run(
        self,
        *,
        run_id: str,
        status: str,
        summary: Dict[str, Any] | None = None,
        message: str | None = None,
        error_message: str | None = None,
        modified_by: str | None = None,
    ) -> bool:
        if not self.enabled or self.runs_collection is None:
            return False

        update_doc: Dict[str, Any] = {
            "status": status,
            "modifiedDate": utc_now_iso(),
            "modifiedBy": modified_by,
        }

        if summary is not None:
            update_doc["summary"] = json_safe(summary)

        if message is not None:
            update_doc["message"] = message

        if error_message is not None:
            update_doc["errorMessage"] = error_message

        try:
            result = await self.runs_collection.update_one(
                {"runId": run_id},
                {"$set": update_doc},
            )
            return result.modified_count > 0
        except Exception as exc:
            logger.exception("Failed to update run record in MongoDB: %s", exc)
            return False

    async def insert_document_record(self, record: Dict[str, Any]) -> str | None:
        if not self.enabled or self.documents_collection is None:
            return None

        try:
            safe_record = json_safe(record)
            result = await self.documents_collection.insert_one(safe_record)
            return str(result.inserted_id)
        except Exception as exc:
            logger.exception("Failed to insert document record in MongoDB: %s", exc)
            return None

    async def insert_document_records(self, records: Iterable[Dict[str, Any]]) -> List[str]:
        if not self.enabled or self.documents_collection is None:
            return []

        safe_records = [json_safe(record) for record in records]

        if not safe_records:
            return []

        try:
            result = await self.documents_collection.insert_many(safe_records)
            return [str(inserted_id) for inserted_id in result.inserted_ids]
        except Exception as exc:
            logger.exception("Failed to insert multiple document records in MongoDB: %s", exc)
            return []

    async def insert_extracted_file_reference(
        self,
        *,
        file_name: str,
        file_path: str,
        website_document_id: str,
    ) -> str | None:
        """
        WebsiteExtractedFiles collection me only 3 fields insert karega:
        1. fileName
        2. filePath
        3. websiteDocumentId

        Cleanup reload ke time websiteDocumentId ke basis par hota hai.
        """
        if not self.enabled or self.extracted_files_collection is None:
            return None

        try:
            if ObjectId.is_valid(website_document_id):
                website_document_object_id: Any = ObjectId(website_document_id)
            else:
                website_document_object_id = website_document_id

            record = {
                "fileName": file_name,
                "filePath": file_path,
                "websiteDocumentId": website_document_object_id,
            }

            result = await self.extracted_files_collection.insert_one(record)
            return str(result.inserted_id)

        except Exception as exc:
            logger.exception("Failed to insert extracted file reference in MongoDB: %s", exc)
            return None

    def build_base_document_record(
        self,
        *,
        process_id: str,
        run_id: str,
        base_url: str,
        parent_url: str,
        child_url: str,
        document_url: str,
        link_text: str | None,
        document_label: str | None,
        depth: int,
        record_type: str,
        file_name: str | None,
        file_type: str | None,
        content_type: str | None,
        file_size_bytes: int | None,
        local_path: str | None,
        is_archive: bool,
        is_extracted_from_archive: bool,
        download_status: str,
        extraction_status: str,
        master_url_id: str | None = None,
        error_message: str | None = None,
        created_by: str | None = None,
        extra_fields: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        record: Dict[str, Any] = {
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
            "recordType": record_type,
            "fileName": file_name,
            "fileType": file_type,
            "contentType": content_type,
            "fileSizeBytes": file_size_bytes,
            "localPath": local_path,
            "isArchive": is_archive,
            "isExtractedFromArchive": is_extracted_from_archive,
            "downloadStatus": download_status,
            "extractionStatus": extraction_status,
            "errorMessage": error_message,
        }

        record.update(self.get_audit_fields(created_by=created_by))

        if extra_fields:
            record.update(extra_fields)

        return record


mongo_service = MongoService()