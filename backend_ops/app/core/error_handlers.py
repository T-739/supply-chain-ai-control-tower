"""Tiny FastAPI exception-handler installer.

Maps the few domain errors in `backend_ops.app.core.exceptions` onto
HTTP responses without dragging in a larger error framework. Routes
raise the typed exception and FastAPI converts it.

- `NotFoundError` → 404
- `ConflictError` → 409 (reserved for future M2.6 / M2.7 lifecycle
  rules; no current call site).

The handlers return a small JSON body of the form
`{"detail": "<message>"}`, matching FastAPI's default validation /
HTTPException shape so clients can use the same parser.
"""

from __future__ import annotations

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from backend_ops.app.core.exceptions import ConflictError, NotFoundError


def _not_found_handler(_: Request, exc: NotFoundError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_404_NOT_FOUND,
        content={"detail": str(exc)},
    )


def _conflict_handler(_: Request, exc: ConflictError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_409_CONFLICT,
        content={"detail": str(exc)},
    )


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(NotFoundError, _not_found_handler)
    app.add_exception_handler(ConflictError, _conflict_handler)
