import logging
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.routes import admin, auth, chat, health, whatsapp

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
settings = get_settings()
if len(settings.secret_key) < 32 or settings.secret_key.startswith("dev-secret"):
    logging.getLogger(__name__).warning("SECRET_KEY is short/default. Set a long random value in production.")
app = FastAPI(title="BizBot Platform", version="1.0.0")

PUBLIC_PREFIXES = ("/api/chat", "/api/widget-config", "/api/demo-config", "/health")
ALLOW_HEADERS = "Authorization, Content-Type, X-API-Key"


def _is_allowed_origin(origin: str | None) -> bool:
    return bool(origin and origin in settings.dashboard_origin_list and origin != "*")


@app.middleware("http")
async def cors(request: Request, call_next):
    """Widget routes are open to any website (auth = tenant API key). Admin routes allow configured dashboard origins."""
    origin = request.headers.get("origin")
    public = request.url.path.startswith(PUBLIC_PREFIXES)
    allowed = "*" if public else (origin if _is_allowed_origin(origin) else None)
    if request.method == "OPTIONS" and origin and "access-control-request-method" in request.headers:
        resp = Response(status_code=204)
    else:
        resp = await call_next(request)
    if allowed:
        resp.headers["Access-Control-Allow-Origin"] = allowed
        resp.headers["Access-Control-Allow-Headers"] = ALLOW_HEADERS
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PATCH, DELETE, OPTIONS"
        resp.headers["Access-Control-Max-Age"] = "600"
        resp.headers["Vary"] = "Origin"
    # Security headers (OWASP guidelines)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if not public:
        resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    return resp


for r in (health.router, auth.router, chat.router, admin.router, whatsapp.router):
    app.include_router(r)

@app.get("/", include_in_schema=False)
def root_redirect():
    return RedirectResponse(url="/dashboard/")

@app.get("/widget.js", include_in_schema=False)
def widget_script():
    widget_file = Path(__file__).resolve().parent.parent / "widget" / "widget.js"
    return FileResponse(widget_file, media_type="application/javascript")


@app.get("/demo", include_in_schema=False)
@app.get("/demo.html", include_in_schema=False)
def demo_page():
    demo_file = Path(__file__).resolve().parent.parent / "widget" / "demo.html"
    return FileResponse(demo_file, media_type="text/html")


@app.get("/robots.txt", include_in_schema=False)
def robots_txt():
    return Response("User-agent: *\nAllow: /\n", media_type="text/plain")

# Convenience for local dev / single-host deploys: http://localhost:8000/dashboard/ and /widget/widget.js
root = Path(__file__).resolve().parent.parent
for name in ("dashboard", "widget"):
    if (root / name).is_dir():
        app.mount(f"/{name}", StaticFiles(directory=root / name, html=True), name=name)
