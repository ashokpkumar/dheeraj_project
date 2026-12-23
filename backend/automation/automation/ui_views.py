"""Serve the prebuilt React (Vite) bundle from Django, with SPA fallback."""
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404, HttpResponseNotAllowed


def spa(request, path=""):
    if request.method not in ("GET", "HEAD"):
        return HttpResponseNotAllowed(["GET", "HEAD"])
    dist = Path(settings.REACT_BUILD_DIR).resolve()
    target = (dist / path).resolve()
    # block path traversal; unknown paths / directories fall back to index.html
    if dist not in target.parents or not target.is_file():
        target = dist / "index.html"
    if not target.is_file():
        raise Http404(f"Frontend build not found at {dist}. Run build-ui.bat first.")
    return FileResponse(open(target, "rb"))
