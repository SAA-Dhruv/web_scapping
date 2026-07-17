# from __future__ import annotations

# from fastapi import FastAPI
# from fastapi.middleware.cors import CORSMiddleware

# from app.api.website_routes import router as website_router

# app = FastAPI(
#     title='Tender Document Downloader Agent',
#     description='Recursively crawls a website, discovers real downloadable tender documents, verifies them, and saves only original verified files.',
#     version='1.0.0',
# )

# app.add_middleware(
#     CORSMiddleware,
#     allow_origins=['*'],
#     allow_credentials=True,
#     allow_methods=['*'],
#     allow_headers=['*'],
# )

# app.include_router(website_router)


# @app.get('/')
# def root():
#     return {
#         'status': 'ok',
#         'docs': '/docs',
#         'run_endpoint': '/website/run',
#     }


from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.website_routes import router as website_router
from app.core.config import settings
from app.services.mongo_service import mongo_service

app = FastAPI(
    title="Generic Website File Collector Agent",
    description=(
        "Crawls a website from a dynamic baseUrl, collects valid documents and images, "
        "preserves baseUrl -> parentUrl -> childUrl relation, saves files locally, "
        "and stores metadata in MongoDB."
    ),
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(website_router)


@app.on_event("startup")
async def startup_event():
    if settings.enable_mongo_storage:
        await mongo_service.ping()


@app.on_event("shutdown")
async def shutdown_event():
    await mongo_service.close()


@app.get("/")
def root():
    return {
        "status": "ok",
        "app": "Generic Website File Collector Agent",
        "docs": "/docs",
        "run_endpoint": "/website/run",
        "mongo_enabled": settings.enable_mongo_storage,
        "allowed_file_types": settings.allowed_file_types_list,
        "max_depth": settings.max_page_depth,
    }