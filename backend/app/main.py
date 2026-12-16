import asyncio
import logging
from pathlib import Path
from contextlib import asynccontextmanager
import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from app import mock_enterprise as mocks
from app.api import auth_routes, workflow_routes, chat_routes, action_routes, voice_routes, ops_routes
from app.config import settings
from app.platform_core import connector_runtime, llm_client, workflow_pack
from app.platform_core.state_store import sessions
from app.voice import read_model

# Also protect direct uvicorn launches. Its HTTP and WS handshake logs include path IDs.
logging.getLogger("uvicorn.access").disabled = True


class PrivatePathFilter(logging.Filter):
    def filter(self, record):
        return not any(
            path in record.getMessage() for path in ("/ws/voice/", "/api/actions/", "/api/sessions/")
        )


logging.getLogger("uvicorn.error").addFilter(PrivatePathFilter())

# Application diagnostics (voice setup failures and interruption sources) carry
# no transcripts or identifiers. Emit them to stderr so Cloud Logging keeps them.
_app_log = logging.getLogger("meridian")
if not _app_log.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
    _app_log.addHandler(_handler)
    _app_log.setLevel(logging.INFO)
    _app_log.propagate = False

# Some libraries include inbound text or upstream URLs in debug and failure logs.
for logger in ("httpx", "httpcore", "openai", "google_genai", "google.genai", "websockets"):
    logging.getLogger(logger).setLevel(logging.CRITICAL)


@asynccontextmanager
async def lifespan(app):
    app.state.packs = workflow_pack.load_packs()
    if settings.gemini_api_key:
        # Pay local decoder setup once at service startup, before the first microphone opens.
        await asyncio.to_thread(read_model.warm_up)
    await mocks.startup()
    llm_client.setup()
    text_client = llm_client.client
    async with httpx.AsyncClient(
        base_url=settings.internal_base_url,
        trust_env=False,
        timeout=httpx.Timeout(2.5, connect=0.75),
        # Large idle sets induce repeated HTTPcore scans during loopback bursts.
        limits=httpx.Limits(max_connections=320, max_keepalive_connections=10),
    ) as client:
        connector_runtime.client = client
        try:
            yield
        finally:
            sessions.clear()
            if text_client:
                await text_client.close()
            await mocks.shutdown()


app = FastAPI(
    title="Meridian servicing", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.middleware("http")
async def protect(request: Request, call_next):
    if request.method == "POST" and request.headers.get("origin") not in [None, *settings.origins]:
        resp = JSONResponse({"detail": "Origin denied"}, 403)
    else:
        resp = await call_next(request)
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; "
        "form-action 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:"
    )
    resp.headers["X-Frame-Options"] = "DENY"
    if request.url.scheme == "https" or settings.preview_limits:
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Permissions-Policy"] = "microphone=(self), camera=()"
    return resp


@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    return JSONResponse({"detail": "Check your request fields and try again."}, 422)


for module in (
    mocks,
    auth_routes,
    workflow_routes,
    chat_routes,
    action_routes,
    voice_routes,
    ops_routes,
):
    app.include_router(module.router)

dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="workspace")
