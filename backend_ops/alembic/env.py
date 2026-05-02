"""Alembic environment for the Operations API.

M1.5/M1.6: `target_metadata` is wired to `Base.metadata` so `alembic
revision --autogenerate` and `alembic check` see the full schema. The
import of `backend_ops.app.models` is what populates the registry.

Database URL handling:
- Read from `OPS_DATABASE_URL` at run time.
- If unset, raise a clear error rather than silently falling back to
  any default — credentials are never hardcoded.
- The Operations API request path does not import this module; this
  file runs only under the alembic CLI.
"""

from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

# Importing the models package registers every model on Base.metadata.
# Adding a new model module in a later milestone requires re-exporting
# it from `backend_ops/app/models/__init__.py`.
from backend_ops.app import models as _models  # noqa: F401  (side-effect import)
from backend_ops.app.db.base import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

OPS_DATABASE_URL_ENV = "OPS_DATABASE_URL"


def _resolve_database_url() -> str:
    url = os.getenv(OPS_DATABASE_URL_ENV)
    if not url:
        raise RuntimeError(
            "OPS_DATABASE_URL is not set. Alembic requires it to run "
            "migrations. Copy backend_ops/.env.example to .env or "
            "export the variable in the shell, e.g.:\n"
            "  export OPS_DATABASE_URL="
            "'postgresql+psycopg://control_tower:control_tower@"
            "localhost:5432/control_tower'"
        )
    return url


def run_migrations_offline() -> None:
    url = _resolve_database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    url = _resolve_database_url()
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = url
    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
