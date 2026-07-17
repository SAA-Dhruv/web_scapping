# from __future__ import annotations

# import traceback

# from fastapi import APIRouter, HTTPException

# from app.agents.website_crawler_agent import WebsiteCrawlerAgent
# from app.schemas.website_schema import WebsiteRunRequest

# router = APIRouter(prefix="/website", tags=["Website Tender Documents"])


# @router.post("/run")
# async def run_website_agent(request: WebsiteRunRequest):
#     try:
#         agent = WebsiteCrawlerAgent()
#         return await agent.run(
#             str(request.website_url),
#             max_pages=request.max_pages,
#             max_depth=request.max_depth,
#             max_downloads=request.max_downloads,
#             crawl_mode=request.crawl_mode,
#         )

#     except Exception as exc:
#         traceback.print_exc()
#         raise HTTPException(
#             status_code=500,
#             detail=f"{type(exc).__name__}: {exc}",
#         ) from exc



# from __future__ import annotations

# import traceback

# from fastapi import APIRouter, HTTPException

# from app.agents.website_crawler_agent import WebsiteCrawlerAgent
# from app.schemas.website_schema import WebsiteRunRequest, WebsiteRunResponse

# router = APIRouter(
#     prefix="/website",
#     tags=["Website File Collector"],
# )


# @router.post("/run", response_model=WebsiteRunResponse)
# async def run_website_agent(request: WebsiteRunRequest):
#     try:
#         agent = WebsiteCrawlerAgent()

#         result = await agent.run(
#             process_id=request.process_id,
#             base_url=request.base_url_str,
#             created_by=request.created_by,
#             max_pages=request.max_pages,
#             max_depth=request.max_depth,
#             max_downloads=request.max_downloads,
#             crawl_mode=request.crawl_mode,
#         )

#         return {
#             "status": result.get("status", "success"),
#             "processId": result.get("processId"),
#             "runId": result.get("runId"),
#             "crawlId": result.get("crawl_id") or result.get("runId"),
#             "message": result.get("message", "Website file collection completed."),
#             "summary": result.get("summary", {}),
#         }

#     except Exception as exc:
#         traceback.print_exc()
#         raise HTTPException(
#             status_code=500,
#             detail=f"{type(exc).__name__}: {exc}",
#         ) from exc




from __future__ import annotations

import traceback

from fastapi import APIRouter, HTTPException

from app.agents.website_crawler_agent import WebsiteCrawlerAgent
from app.schemas.website_schema import WebsiteRunRequest, WebsiteRunResponse

router = APIRouter(
    prefix="/website",
    tags=["Website File Collector"],
)


@router.post("/run", response_model=WebsiteRunResponse)
async def run_website_agent(request: WebsiteRunRequest):
    try:
        # reloadFlag false hai to process yahin stop ho jayegi
        if not request.reload_flag:
            return {
                "status": "skipped",
                "processId": request.process_id,
                "runId": None,
                "crawlId": None,
                "message": (
                    "reloadFlag is false, so the website collection "
                    "process was not started."
                ),
                "summary": {},
            }

        # Sirf reloadFlag=true hone par agent create aur run hoga
        agent = WebsiteCrawlerAgent()

        result = await agent.run(
            process_id=request.process_id,
            base_url=request.base_url_str,
            reload_flag=request.reload_flag,
            created_by=request.created_by,
            max_pages=request.max_pages,
            max_depth=request.max_depth,
            max_downloads=request.max_downloads,
            crawl_mode=request.crawl_mode,
        )

        return {
            "status": result.get("status", "success"),
            "processId": result.get("processId"),
            "runId": result.get("runId"),
            "crawlId": result.get("crawl_id") or result.get("runId"),
            "message": result.get(
                "message",
                "Website file collection completed.",
            ),
            "summary": result.get("summary", {}),
        }

    except Exception as exc:
        traceback.print_exc()
        raise HTTPException(
            status_code=500,
            detail=f"{type(exc).__name__}: {exc}",
        ) from exc  
        
        
        