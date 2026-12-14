"""Serverless-friendly PDF rendering.

Vercel's Python runtime does not ship the native libraries that WeasyPrint
needs (Pango / Cairo / GObject), so production PDFs are rendered with
``xhtml2pdf`` — a pure-Python renderer built on ReportLab that installs cleanly
in a serverless function.

Every PDF-producing view must go through :func:`render_pdf` or
:func:`pdf_response` instead of importing WeasyPrint directly. That gives one
place to swap the backend and one graceful fallback: when the renderer is
unavailable the caller redirects to the printable HTML page instead of raising a
500.

The PDF templates are plain HTML with table-based layouts (``display:flex`` and
CSS grid are intentionally avoided because xhtml2pdf does not implement them).
"""

from __future__ import annotations

import io
import logging
from urllib.parse import urljoin

from django.http import HttpResponse

logger = logging.getLogger(__name__)

#: Renderer identifier surfaced in diagnostics / health checks.
RENDERER_NAME = "xhtml2pdf"


def renderer_available() -> bool:
    """Return ``True`` when the pure-Python PDF renderer is importable."""
    try:
        import xhtml2pdf  # noqa: F401
    except ImportError:  # pragma: no cover - depends on the install profile
        return False
    return True


def _link_callback(base_url: str | None):
    """Resolve relative asset URLs (logos, signatures) for xhtml2pdf."""

    def callback(uri: str, rel: str) -> str:
        if not base_url:
            return uri
        if uri.startswith(("http://", "https://", "data:")):
            return uri
        return urljoin(base_url, uri)

    return callback


def render_pdf(html: str, *, base_url: str | None = None) -> bytes:
    """Render ``html`` to PDF bytes.

    Raises :class:`RuntimeError` when the renderer is missing or fails, so
    callers can fall back to the printable HTML view.
    """
    if not renderer_available():
        raise RuntimeError("PDF renderer (xhtml2pdf) is not installed.")

    from xhtml2pdf import pisa

    buffer = io.BytesIO()
    result = pisa.CreatePDF(
        src=html,
        dest=buffer,
        encoding="utf-8",
        link_callback=_link_callback(base_url),
    )
    if result.err:
        logger.error("xhtml2pdf reported %s error(s) while rendering.", result.err)
        raise RuntimeError("PDF rendering failed.")
    return buffer.getvalue()


def pdf_response(
    html: str,
    filename: str,
    *,
    base_url: str | None = None,
    inline: bool = True,
    fallback_url: str | None = None,
):
    """Return a PDF :class:`HttpResponse`, or redirect to ``fallback_url``.

    ``fallback_url`` is used when rendering fails (missing renderer, malformed
    HTML) so a print/PDF button never surfaces a 500 in production.
    """
    from django.shortcuts import redirect

    try:
        pdf = render_pdf(html, base_url=base_url)
    except Exception:  # noqa: BLE001 - fall back to the HTML print view
        logger.exception("PDF rendering failed for %s.", filename)
        if fallback_url:
            return redirect(fallback_url)
        raise

    response = HttpResponse(pdf, content_type="application/pdf")
    disposition = "inline" if inline else "attachment"
    response["Content-Disposition"] = f'{disposition}; filename="{filename}"'
    return response
