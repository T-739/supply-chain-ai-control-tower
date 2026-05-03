"""Domain exceptions for the Operations API.

Small, framework-free errors that the service layer raises and routes
(M2.2 onward) translate into HTTP responses. Keeping them here means
repositories and services do not depend on FastAPI/Starlette.
"""

from __future__ import annotations


class OperationsError(Exception):
    """Base class for Operations API domain errors."""


class NotFoundError(OperationsError):
    """Raised when a referenced row does not exist."""


class ConflictError(OperationsError):
    """Raised when a write would violate a domain invariant."""
