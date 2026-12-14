"""Static file server for mockups (local development).

Serves mockup HTML files from ./static/mockups at /p/<slug>
"""
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, HTMLResponse
from pathlib import Path
import os

app = FastAPI(title="DaimoArc Mockup Preview Server")

# Mount static files
STATIC_DIR = Path(__file__).parent.parent.parent / "static" / "mockups"
STATIC_DIR.mkdir(parents=True, exist_ok=True)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/p/{slug}", response_class=HTMLResponse)
async def serve_mockup(slug: str):
    """Serve mockup HTML at /p/<slug>"""
    # Security: only allow alphanumeric + dash/underscore slugs
    if not all(c.isalnum() or c in "-_" for c in slug):
        return HTMLResponse("<h1>404 Not Found</h1>", status_code=404)

    # Path structure: STATIC_DIR/slug/index.html
    file_path = STATIC_DIR / slug / "index.html"
    if not file_path.exists():
        return HTMLResponse("<h1>404 Mockup Not Found</h1>", status_code=404)

    return FileResponse(file_path, media_type="text/html")


@app.get("/health")
async def health():
    return {"status": "ok", "service": "mockup-static-server"}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8002)