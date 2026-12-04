"""DocAgent API entry point. Serves the REST API under /api and, when present, the built frontend."""
from __future__ import annotations

import asyncio
import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import conversations, demo, documents, knowledge, reports, resume, system
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.database.db import init_engine
from app.knowledge.store import get_kb
from app.services.documents import purge_expired, reindex_all
from app.services.rag import get_index

log = logging.getLogger("docagent")


async def _retention_loop() -> None:
    while True:
        await asyncio.sleep(3600)
        try:
            await asyncio.to_thread(purge_expired)
        except Exception as exc:  # noqa: BLE001
            log.warning("Retention purge failed: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    setup_logging(settings.log_level)
    init_engine()
    purge_expired()
    get_kb()
    reindex_all()  # BM25 available immediately
    # Dense embeddings load in the background (first start may download the ONNX model).
    threading.Thread(target=get_index().init_embeddings, name="embeddings", daemon=True).start()
    task = asyncio.create_task(_retention_loop())
    log.info("DocAgent ready")
    yield
    task.cancel()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="DocAgent API", version=settings.app_version, lifespan=lifespan,
                  description="Multi-agent document assistant: analysis, correction, verification, research, reports.")
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=False,
                       allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Content-Type"])

    frame_ancestors = " ".join(settings.frame_ancestor_list)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if frame_ancestors:
            # An allow-list cannot be expressed with X-Frame-Options: CSP frame-ancestors replaces it.
            response.headers.setdefault("Content-Security-Policy", f"frame-ancestors 'self' {frame_ancestors}")
        else:
            response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        return response

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):  # noqa: ARG001
        log.exception("Unhandled error on %s", request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Internal error. Details are in the server logs."})

    for module in (system, conversations, documents, knowledge, reports, demo, resume):
        app.include_router(module.router)

    static = settings.static_dir
    if static.exists() and (static / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str):
            if path.startswith("api/"):
                return JSONResponse(status_code=404, content={"detail": "Not found"})
            candidate = (static / path).resolve()
            if path and candidate.is_file() and static.resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(static / "index.html")

    return app


app = create_app()
