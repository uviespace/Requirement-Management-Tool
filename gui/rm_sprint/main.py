from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.responses import PlainTextResponse, RedirectResponse

from .database import init_db
from .routers import documents, exports, glossary, projects, requirements

app = FastAPI(title="RM-SPRINT Requirements Management")

init_db()


@app.middleware("http")
async def same_origin_writes(request: Request, call_next):
    """There is no login, so any page open in the browser could otherwise POST
    here (e.g. /projects/<slug>/delete on localhost). A write must come from
    this host; one without Origin and Referer (curl, scripts) is no browser
    being steered by another site, and passes."""
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        source = request.headers.get("origin") or request.headers.get("referer")
        if source and urlsplit(source).netloc != request.headers.get("host"):
            return PlainTextResponse("Cross-site request refused", status_code=403)
    return await call_next(request)

app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")
app.mount("/img", StaticFiles(directory=str(Path(__file__).parent.parent / "img")), name="img")

app.include_router(projects.router)
app.include_router(documents.router)
app.include_router(requirements.router)
app.include_router(exports.router)
app.include_router(glossary.router)


@app.get("/")
def root():
    return RedirectResponse("/projects")
