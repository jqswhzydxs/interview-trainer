import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.backup.api import router as backup
from backend.catalog.api import router as catalog
from backend.config import ROOT
from backend.db import make_engine
from backend.learning.api import router as learning
from backend.review.api import router as review
from backend.sync.api import router as sync
from backend.sync.api import version_router
from backend.sync.service import SyncConflict, SyncService
from backend.ai.api import router as ai_imports
from backend.ai.service import ImportService
from backend.resume.api import router as resumes
from backend.resume.service import ResumeService
from backend.images.api import router as images
from backend.images.service import ImageService
from backend.review.online import ReviewError
from backend.knowledge.api import router as knowledge
from backend.knowledge.rules import KnowledgeError
from backend.knowledge.path_errors import PathError
from backend.knowledge.path_api import router as learning_paths


def create_app(db=None, sync_settings=None, ai_provider=None, resume_provider=None):
    @asynccontextmanager
    async def lifespan(app):
        # A previous process may have died mid-scan or mid-recompute. Requeue
        # pending preview work or fail the orphaned runs instead of leaving them
        # stuck in an active state forever.
        from backend.review.restore import is_pending
        restore_pending = is_pending(app.state.engine)
        if not restore_pending:
            try:
                app.state.sync.recover()
            except Exception:
                pass
            app.state.resumes.recover()
        # Build the import candidate index in the background: it costs a few
        # seconds on a 1250-question bank and only the review screen needs it.
        try:
            if not restore_pending:
                threading.Thread(
                    target=app.state.imports.warm, name="import-warm", daemon=True
                ).start()
        except Exception:
            pass
        yield
        app.state.resumes.close()
        app.state.imports.close()
        app.state.sync.close()
        if db is None:
            app.state.engine.dispose()

    app = FastAPI(
        title="面试学习手记",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.engine = db or make_engine()
    app.state.sync = SyncService(app.state.engine, sync_settings)
    app.state.images = ImageService(app.state.engine, app.state.sync.settings)
    app.state.imports = ImportService(app.state.engine, app.state.sync, ai_provider)
    app.state.resumes = ResumeService(app.state.engine, resume_provider or app.state.imports.provider)
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=[
            "127.0.0.1",
            "localhost",
            *(["testserver"] if db is not None else []),
        ],
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )
    # Anomaly pages still carry excerpt text; gzip keeps the transfer small
    # without changing the JSON contract the frontend parses.
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    @app.exception_handler(ValueError)
    async def invalid(_, error):
        return JSONResponse({"detail": str(error)}, status_code=422)

    @app.exception_handler(SyncConflict)
    async def conflict(_, error):
        return JSONResponse({"detail": str(error)}, status_code=409)

    @app.exception_handler(ReviewError)
    async def review_error(_, error):
        return JSONResponse(dict(detail=error.message, code=error.code, message=error.message,
            details={}, retryable=error.status == 503), status_code=error.status)

    @app.exception_handler(KnowledgeError)
    async def knowledge_error(_, error):
        return JSONResponse(dict(detail=error.code, code=error.code), status_code=error.status)

    @app.exception_handler(PathError)
    async def path_error(_, error):
        return JSONResponse(dict(detail=error.code, code=error.code), status_code=error.status)

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        path = request.url.path.rstrip('/')
        # These legacy GETs persist lazy image references or refresh import drafts.
        # HTTP method alone cannot establish that a restored database stays read-only.
        writes_on_read = path == '/api/images/resolve' or (
            path.startswith('/api/imports/') and path != '/api/imports/documents')
        if (request.method not in ('GET', 'HEAD', 'OPTIONS') or writes_on_read) and path != '/api/review/restore/confirm':
            from backend.review.restore import is_pending
            if is_pending(app.state.engine):
                return JSONResponse(dict(detail='恢复待确认，当前只读', code='RESTORE_PENDING',
                    message='恢复待确认，当前只读', details={}, retryable=False), status_code=409)
        origin = request.headers.get("origin")
        allowed = {
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            str(request.base_url).rstrip("/"),
        }
        if (
            request.method not in ("GET", "HEAD", "OPTIONS")
            and origin
            and origin not in allowed
        ):
            return JSONResponse(
                {"detail": "不允许从其他网站修改本机学习数据"}, status_code=403
            )
        response = await call_next(request)
        if path.startswith('/api/learning-path'):
            response.headers['Cache-Control'] = 'no-store'
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'"
        )
        return response

    @app.get("/api/health")
    def health():
        try:
            with app.state.engine.connect() as connection:
                revision = connection.scalar(
                    text("SELECT version_num FROM alembic_version")
                )
            return dict(app="interview-study", status="ok", revision=revision)
        except Exception:
            return JSONResponse(
                dict(
                    app="interview-study",
                    status="uninitialized",
                    detail="请先执行 Alembic 迁移",
                ),
                status_code=503,
            )

    for router in (catalog, learning, review, backup, sync, version_router, ai_imports, resumes, images, knowledge, learning_paths):
        app.include_router(router)
    dist = ROOT / "frontend/dist"
    if dist.exists():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app


app = create_app()
