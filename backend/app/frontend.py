"""Serve the built frontend from the FastAPI app (single-origin local run).

The React app uses history-style routes (``/memories``, ``/reports/4``), which
only exist in the browser. Serving ``dist`` with a plain static mount answers
those paths with a 404 (audit finding M-6), so every path that is not a real
file falls back to ``index.html`` and React Router takes over.

API paths are excluded: an unmatched ``/api/...`` request must keep a JSON 404
rather than receive the app shell, and errors raised by real API routes are
handled by the app's exception handlers before they ever reach this fallback.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

INDEX_FILE = "index.html"


def mount_frontend(app: FastAPI, dist_dir: Path) -> None:
    """Serve ``dist_dir`` at ``/`` with a history fallback for client routes.

    Call this after the routers are registered so ``/api/...`` keeps winning.
    """
    dist = Path(dist_dir).resolve()
    index_file = dist / INDEX_FILE

    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="frontend-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa_fallback(full_path: str) -> FileResponse:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        if full_path:
            candidate = (dist / full_path).resolve()
            if candidate.is_file() and dist in candidate.parents:
                return FileResponse(candidate)
        return FileResponse(index_file, media_type="text/html")
