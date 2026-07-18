# from __future__ import annotations

# from typing import Literal

# from pydantic import BaseModel, Field, HttpUrl


# class WebsiteRunRequest(BaseModel):
#     website_url: HttpUrl = Field(..., description='Root website or tender notice URL to crawl')
#     max_pages: int | None = Field(default=None, ge=1, le=2000)
#     max_depth: int | None = Field(default=None, ge=0, le=30)
#     max_downloads: int | None = Field(default=None, ge=1, le=1000)
#     crawl_mode: Literal['auto', 'smart', 'notice', 'site'] | None = Field(
#         default=None,
#         description='auto/smart: same-domain tender-recursive crawl; notice: strict current notice scope; site: same-domain tender crawl',
#     )


# class WebsiteRunResponse(BaseModel):
#     status: str
#     crawl_id: str
#     message: str
#     summary: dict


# from __future__ import annotations

# from typing import Any, Literal

# from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator


# class WebsiteRunRequest(BaseModel):
#     """
#     Generic Website File Collector request.

#     URL hierarchy:
#     baseUrl -> parentUrl -> childUrl/documentUrl

#     baseUrl = entry point URL.
#     """

#     model_config = ConfigDict(
#         populate_by_name=True,
#         extra="ignore",
#     )

#     process_id: str = Field(
#         ...,
#         alias="processId",
#         min_length=1,
#         description="Unique process ID for this scraping/file collection run.",
#     )

#     base_url: HttpUrl | None = Field(
#         default=None,
#         alias="baseUrl",
#         description="Entry point URL. This remains fixed for the full run.",
#     )

#     # Backward compatibility for old request body.
#     website_url: HttpUrl | None = Field(
#         default=None,
#         description="Old field name. Prefer baseUrl.",
#     )

#     # Important:
#     # These are None by default so app/agents/website_crawler_agent.py
#     # can use values from .env/settings when the API body does not send them.
#     max_pages: int | None = Field(
#         default=None,
#         alias="maxPages",
#         ge=1,
#         le=5000,
#         description="Maximum HTML pages to crawl. If null, MAX_TOTAL_PAGES from .env is used.",
#     )

#     max_depth: int | None = Field(
#         default=None,
#         alias="maxDepth",
#         ge=0,
#         le=5,
#         description="Maximum crawl depth. If null, MAX_PAGE_DEPTH from .env is used.",
#     )

#     max_downloads: int | None = Field(
#         default=None,
#         alias="maxDownloads",
#         ge=1,
#         le=5000,
#         description="Maximum documents to download. If null, MAX_DOWNLOAD_FILES from .env is used.",
#     )

#     created_by: str | None = Field(
#         default=None,
#         alias="createdBy",
#         description="User/system who started the run. Can be null.",
#     )

#     # Kept for compatibility. Generic collector does not use tender keyword filtering.
#     crawl_mode: Literal["auto", "smart", "notice", "site"] | None = Field(
#         default=None,
#         alias="crawlMode",
#         description="Kept for backward compatibility.",
#     )

#     @model_validator(mode="after")
#     def normalize_base_url(self):
#         """
#         Supports both:
#         {
#           "baseUrl": "..."
#         }

#         and old:
#         {
#           "website_url": "..."
#         }
#         """

#         if self.base_url is None and self.website_url is not None:
#             self.base_url = self.website_url

#         if self.website_url is None and self.base_url is not None:
#             self.website_url = self.base_url

#         if self.base_url is None:
#             raise ValueError("baseUrl is required. You can also send old field website_url.")

#         return self

#     @property
#     def base_url_str(self) -> str:
#         return str(self.base_url)

#     @property
#     def website_url_str(self) -> str:
#         return str(self.base_url)


# class WebsiteRunResponse(BaseModel):
#     model_config = ConfigDict(
#         populate_by_name=True,
#         extra="ignore",
#     )

#     status: str
#     process_id: str | None = Field(default=None, alias="processId")
#     run_id: str | None = Field(default=None, alias="runId")

#     # Old response compatibility.
#     crawl_id: str | None = Field(default=None, alias="crawlId")

#     message: str
#     summary: dict[str, Any]




from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator


class WebsiteRunRequest(BaseModel):
    """
    Generic Website File Collector request.

    URL hierarchy:
    baseUrl -> parentUrl -> childUrl/documentUrl

    baseUrl = entry point URL.
    reloadFlag = one-run reload switch. Default false.
    """

    model_config = ConfigDict(
        populate_by_name=True,
        extra="ignore",
    )

    process_id: str = Field(
        ...,
        alias="processId",
        min_length=1,
        description="Unique process ID for this scraping/file collection run.",
    )

    base_url: HttpUrl | None = Field(
        default=None,
        alias="baseUrl",
        description="Entry point URL. This remains fixed for the full run.",
    )

    # Backward compatibility for old request body.
    # website_url: HttpUrl | None = Field(
    #     default=None,
    #     description="Old field name. Prefer baseUrl.",
    # )

    reload_flag: bool = Field(
        default=False,
        alias="reloadFlag",
        description=(
            "Default false. If true, this one request reloads the existing baseUrl: "
            "old records for the same masterUrlId are deleted and fresh scraping starts. "
            "This flag is not persisted as a permanent setting."
        ),
    )

    # Important:
    # These are None by default so app/agents/website_crawler_agent.py
    # can use values from .env/settings when the API body does not send them.
    max_pages: int | None = Field(
        default=None,
        alias="maxPages",
        ge=1,
        le=5000,
        description="Maximum HTML pages to crawl. If null, MAX_TOTAL_PAGES from .env is used.",
    )

    max_depth: int | None = Field(
        default=None,
        alias="maxDepth",
        ge=0,
        le=2,
        description="Maximum crawl depth. If null, MAX_PAGE_DEPTH from .env is used.",
    )

    max_downloads: int | None = Field(
        default=None,
        alias="maxDownloads",
        ge=1,
        le=5000,
        description="Maximum documents to download. If null, MAX_DOWNLOAD_FILES from .env is used.",
    )

    created_by: str | None = Field(
        default=None,
        alias="createdBy",
        description="User/system who started the run. Can be null.",
    )

    # Kept for compatibility. Generic collector does not use tender keyword filtering.
    crawl_mode: Literal["auto", "smart", "notice", "site"] | None = Field(
        default=None,
        alias="crawlMode",
        description="Kept for backward compatibility.",
    )

    @model_validator(mode="after")
    def normalize_base_url(self):
        """
        Supports both:
        {
          "baseUrl": "..."
        }

        and old:
        {
          "website_url": "..."
        }
        """

        # if self.base_url is None and self.website_url is not None:
        #     self.base_url = self.website_url

        # if self.website_url is None and self.base_url is not None:
        #     self.website_url = self.base_url

        if self.base_url is None:
            raise ValueError("baseUrl is required. You can also send old field website_url.")

        return self

    @property
    def base_url_str(self) -> str:
        return str(self.base_url)

    # @property
    # def website_url_str(self) -> str:
    #     return str(self.base_url)


class WebsiteRunResponse(BaseModel):
    model_config = ConfigDict(
        populate_by_name=True,
        extra="ignore",
    )

    status: str
    process_id: str | None = Field(default=None, alias="processId")
    run_id: str | None = Field(default=None, alias="runId")

    # Old response compatibility.
    crawl_id: str | None = Field(default=None, alias="crawlId")

    message: str
    summary: dict[str, Any]