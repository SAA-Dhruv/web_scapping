from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from typing import Any, Optional

import requests
from dotenv import load_dotenv

from app.utils.log import setup_logger

load_dotenv()

logger = setup_logger(__name__)

ENTERPRISE_LOG_ENABLED = os.getenv("ENTERPRISE_LOG_ENABLED", "false").lower() == "true"
ENTERPRISE_LOG_URL = os.getenv("ENTERPRISE_LOG_URL", "")
ENTERPRISE_LOG_METHOD = os.getenv("ENTERPRISE_LOG_METHOD", "POST").upper()
ENTERPRISE_LOG_TIMEOUT = int(os.getenv("ENTERPRISE_LOG_TIMEOUT", "5"))

AGENT_NAME = os.getenv("AGENT_NAME", "Website File Collector Agent")


def create_correlation_id() -> str:
    return str(uuid.uuid4())


def now_ms() -> int:
    return int(time.time() * 1000)


def safe_json_dump(data: Any) -> str:
    try:
        return json.dumps(data, default=str, ensure_ascii=False)
    except Exception:
        return "{}"


def send_enterprise_log(
    *,
    message: str,
    event_type: str,
    source_module: str,
    is_success: bool = True,
    duration_ms: int = 0,
    payload: Optional[Any] = None,
    correlation_id: str = "",
) -> bool:
    """
    Enterprise logging API ko hit karta hai.

    API fail, timeout, 401, 500 se main crawler fail nahi hoga.
    """

    if not ENTERPRISE_LOG_ENABLED:
        return False

    if not ENTERPRISE_LOG_URL:
        logger.warning("Enterprise log URL is missing.")
        return False

    log_payload = {
        "agentName": AGENT_NAME,
        "message": message,
        "eventType": event_type,
        "sourceModule": source_module,
        "isSuccess": is_success,
        "durationMs": duration_ms,
        "payloadJson": safe_json_dump(payload or {}),
        "correlationId": correlation_id,
    }

    try:
        if ENTERPRISE_LOG_METHOD == "GET":
            response = requests.get(
                ENTERPRISE_LOG_URL,
                params=log_payload,
                timeout=ENTERPRISE_LOG_TIMEOUT,
            )
        else:
            response = requests.post(
                ENTERPRISE_LOG_URL,
                json=log_payload,
                timeout=ENTERPRISE_LOG_TIMEOUT,
            )

        if 200 <= response.status_code < 300:
            return True

        logger.warning(
            "Enterprise log API failed | Status=%s | Response=%s",
            response.status_code,
            response.text,
        )
        return False

    except Exception as exc:
        logger.warning("Enterprise log API exception: %s", exc)
        return False


async def send_enterprise_log_async(
    *,
    message: str,
    event_type: str,
    source_module: str,
    is_success: bool = True,
    duration_ms: int = 0,
    payload: Optional[Any] = None,
    correlation_id: str = "",
) -> bool:
    """
    Async crawler ko block na karne ke liye requests call ko thread me run karta hai.
    """

    return await asyncio.to_thread(
        send_enterprise_log,
        message=message,
        event_type=event_type,
        source_module=source_module,
        is_success=is_success,
        duration_ms=duration_ms,
        payload=payload,
        correlation_id=correlation_id,
    )
