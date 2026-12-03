"""v2.0 生产存活与就绪探针 (change-07)。"""
import asyncio
import logging

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from sqlalchemy import text

import app.db.base as db
from app.graph import runtime

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])


async def _check_mysql() -> tuple[bool, str]:
    try:
        async with db.async_session() as s:
            await asyncio.wait_for(s.execute(text("SELECT 1")), timeout=2.0)
        return True, "ok"
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"


async def _check_graph() -> tuple[bool, str]:
    try:
        runtime.get_graph()
        return True, "ok"
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"


@router.get("/healthz", include_in_schema=False)
async def healthz() -> dict:
    """存活探针 (K8s livenessProbe)：进程存活即返回 200。"""
    return {"status": "ok"}


@router.get("/readyz", include_in_schema=False)
async def readyz():
    """就绪探针 (K8s readinessProbe)：检查核心依赖连通性，异常返回 503。"""
    (db_ok, db_msg), (graph_ok, graph_msg) = await asyncio.gather(
        _check_mysql(), _check_graph()
    )
    checks = {
        "mysql": {"ok": db_ok, "detail": db_msg},
        "graph": {"ok": graph_ok, "detail": graph_msg},
    }
    all_ok = db_ok and graph_ok
    return JSONResponse(
        status_code=200 if all_ok else 503,
        content={"status": "ready" if all_ok else "degraded", "checks": checks},
    )
