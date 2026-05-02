"""M1.8 Docker Compose / Dockerfile static checks.

Pure-text inspection of `docker-compose.yml` and `backend_ops/Dockerfile`.
Does not require Docker, the Docker daemon, or PyYAML — keeps the test
suite runnable in any plain Python environment.

What we verify:

- The B5 services (`backend`, `frontend`) and their port mappings are
  unchanged. Bundles are still mounted read-only into the BFF.
- The new `postgres` and `operations_api` services exist with the
  expected env vars, ports, and dependency wiring.
- The `operations_api` service points at the in-network `postgres`
  hostname (not `localhost`).
- `backend_ops/Dockerfile` does not COPY `backend/`, `frontend/`,
  `src/`, `scripts/`, `tools/`, `data/`, or `bundles/` and does not
  install `backend/requirements.txt`.
- The Dockerfile CMD launches `uvicorn backend_ops.app.main:app` on
  port 8002 and does NOT auto-run alembic or the seed CLI.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
COMPOSE = REPO_ROOT / "docker-compose.yml"
DOCKERFILE = REPO_ROOT / "backend_ops" / "Dockerfile"


def _read(path: Path) -> str:
    assert path.is_file(), f"missing {path}"
    return path.read_text(encoding="utf-8")


def _strip_comments(text: str) -> str:
    """Strip `# ...` line comments. YAML does not allow `#` in unquoted
    keys, and our compose file does not embed `#` inside string values
    that we care about, so this is safe for the assertions below."""
    out_lines = []
    for line in text.splitlines():
        # Find first un-quoted '#'. Crude but adequate for our file.
        comment_idx = line.find("#")
        if comment_idx == -1:
            out_lines.append(line)
        else:
            out_lines.append(line[:comment_idx].rstrip())
    return "\n".join(out_lines)


@pytest.fixture(scope="module")
def compose_text() -> str:
    return _read(COMPOSE)


@pytest.fixture(scope="module")
def compose_executable_text(compose_text: str) -> str:
    return _strip_comments(compose_text)


@pytest.fixture(scope="module")
def dockerfile_text() -> str:
    return _read(DOCKERFILE)


# ---------------------------------------------------------------------------
# Existing B5 services remain intact
# ---------------------------------------------------------------------------


def test_b5_backend_service_still_present(compose_executable_text: str) -> None:
    assert re.search(r"^\s*backend:\s*$", compose_executable_text, re.MULTILINE), (
        "B5 service `backend` must remain in docker-compose.yml"
    )


def test_b5_frontend_service_still_present(compose_executable_text: str) -> None:
    assert re.search(r"^\s*frontend:\s*$", compose_executable_text, re.MULTILINE), (
        "B5 service `frontend` must remain in docker-compose.yml"
    )


def test_b5_backend_port_8001_still_mapped(compose_executable_text: str) -> None:
    assert '"8001:8001"' in compose_executable_text, (
        "B5 BFF port mapping 8001:8001 must remain"
    )


def test_b5_frontend_port_3000_still_mapped(compose_executable_text: str) -> None:
    assert '"3000:3000"' in compose_executable_text, (
        "B5 frontend port mapping 3000:3000 must remain"
    )


def test_b5_bundles_mount_remains_read_only(compose_executable_text: str) -> None:
    assert "./bundles:/app/bundles:ro" in compose_executable_text, (
        "B5 bundles bind-mount must stay read-only (`:ro`)"
    )


def test_b5_backend_does_not_depend_on_postgres(
    compose_executable_text: str,
) -> None:
    # Conservative scan: from the start of the `backend:` block to the
    # next top-level service header. Make sure `postgres` does not
    # appear in that slice.
    match = re.search(
        r"^\s*backend:\s*$(?P<body>.*?)^\s*\S+:\s*$",
        compose_executable_text,
        flags=re.MULTILINE | re.DOTALL,
    )
    assert match, "could not isolate the `backend:` service block"
    assert "postgres" not in match.group("body"), (
        "B5 backend must not be wired to depend on postgres; the new "
        "operations_api owns that dependency."
    )


# ---------------------------------------------------------------------------
# New postgres service
# ---------------------------------------------------------------------------


def test_postgres_service_present(compose_executable_text: str) -> None:
    assert re.search(r"^\s*postgres:\s*$", compose_executable_text, re.MULTILINE)


def test_postgres_uses_alpine_image(compose_executable_text: str) -> None:
    assert re.search(
        r"image:\s*postgres:16-alpine\b", compose_executable_text
    ), "postgres service must use postgres:16-alpine"


def test_postgres_environment_uses_control_tower_credentials(
    compose_executable_text: str,
) -> None:
    assert "POSTGRES_DB: control_tower" in compose_executable_text
    assert "POSTGRES_USER: control_tower" in compose_executable_text
    assert "POSTGRES_PASSWORD: control_tower" in compose_executable_text


def test_postgres_publishes_5432(compose_executable_text: str) -> None:
    assert '"5432:5432"' in compose_executable_text


def test_postgres_has_pg_isready_healthcheck(
    compose_executable_text: str,
) -> None:
    assert "pg_isready" in compose_executable_text


def test_postgres_uses_named_data_volume(compose_executable_text: str) -> None:
    assert "control_tower_pgdata:/var/lib/postgresql/data" in compose_executable_text
    # And the named volume is declared at the top level.
    assert re.search(
        r"^volumes:\s*$\s+control_tower_pgdata\s*:",
        compose_executable_text,
        re.MULTILINE,
    ), "control_tower_pgdata named volume must be declared at the top level"


# ---------------------------------------------------------------------------
# New operations_api service
# ---------------------------------------------------------------------------


def test_operations_api_service_present(compose_executable_text: str) -> None:
    assert re.search(
        r"^\s*operations_api:\s*$", compose_executable_text, re.MULTILINE
    )


def test_operations_api_builds_from_backend_ops_dockerfile(
    compose_executable_text: str,
) -> None:
    assert "dockerfile: backend_ops/Dockerfile" in compose_executable_text


def test_operations_api_publishes_8002(compose_executable_text: str) -> None:
    assert '"8002:8002"' in compose_executable_text


def test_operations_api_sets_ops_api_env(compose_executable_text: str) -> None:
    assert re.search(
        r"OPS_API_ENV:\s*local", compose_executable_text
    ), "operations_api must export OPS_API_ENV=local"


def test_operations_api_database_url_targets_postgres_service(
    compose_executable_text: str,
) -> None:
    # The URL must point at the in-network service hostname `postgres`,
    # NOT `localhost` (which would only work outside the compose net).
    assert re.search(
        r"OPS_DATABASE_URL:\s*postgresql\+psycopg://control_tower:"
        r"control_tower@postgres:5432/control_tower",
        compose_executable_text,
    ), "operations_api OPS_DATABASE_URL must target the postgres service"
    assert "@localhost:5432/" not in compose_executable_text, (
        "operations_api must not point OPS_DATABASE_URL at localhost"
    )


def test_operations_api_depends_on_postgres_service_healthy(
    compose_executable_text: str,
) -> None:
    # Look for the `depends_on` block under operations_api with
    # postgres -> service_healthy.
    match = re.search(
        r"operations_api:.*?depends_on:\s*\n\s+postgres:\s*\n\s+condition:\s*service_healthy",
        compose_executable_text,
        flags=re.DOTALL,
    )
    assert match, (
        "operations_api must wait for postgres to report healthy "
        "(`depends_on: postgres: condition: service_healthy`)"
    )


# ---------------------------------------------------------------------------
# backend_ops/Dockerfile shape
# ---------------------------------------------------------------------------


def test_dockerfile_exists(dockerfile_text: str) -> None:
    assert "FROM python:" in dockerfile_text, (
        "backend_ops/Dockerfile must use a python base image"
    )


@pytest.mark.parametrize(
    "forbidden",
    [
        "COPY backend ",
        "COPY backend/",
        "COPY frontend ",
        "COPY frontend/",
        "COPY src ",
        "COPY src/",
        "COPY scripts ",
        "COPY scripts/",
        "COPY tools ",
        "COPY tools/",
        "COPY data ",
        "COPY data/",
        "COPY bundles ",
        "COPY bundles/",
        "COPY . ",
        "COPY ./",
    ],
)
def test_dockerfile_does_not_copy_forbidden_paths(
    dockerfile_text: str, forbidden: str
) -> None:
    # Strip Dockerfile comments so a protective comment that mentions
    # `COPY backend/` does not trigger a false positive.
    code = "\n".join(
        line for line in dockerfile_text.splitlines()
        if not line.lstrip().startswith("#")
    )
    assert forbidden not in code, (
        f"backend_ops/Dockerfile must not contain {forbidden!r}; the "
        "image must bundle only backend_ops/."
    )


def test_dockerfile_does_not_install_b5_backend_requirements(
    dockerfile_text: str,
) -> None:
    code = "\n".join(
        line for line in dockerfile_text.splitlines()
        if not line.lstrip().startswith("#")
    )
    assert "backend/requirements.txt" not in code
    assert "frontend/package.json" not in code


def test_dockerfile_installs_backend_ops_requirements(
    dockerfile_text: str,
) -> None:
    assert "backend_ops/requirements.txt" in dockerfile_text
    assert re.search(
        r"pip install[^\n]*-r[^\n]*backend_ops/requirements\.txt",
        dockerfile_text,
    ), "Dockerfile must install backend_ops/requirements.txt"


def test_dockerfile_exposes_8002(dockerfile_text: str) -> None:
    assert re.search(r"^EXPOSE\s+8002\b", dockerfile_text, re.MULTILINE)


def test_dockerfile_cmd_runs_uvicorn_on_8002(dockerfile_text: str) -> None:
    # CMD may use exec form (JSON list) or shell form. Accept either,
    # but require uvicorn on the right module + port.
    assert "backend_ops.app.main:app" in dockerfile_text
    # Match port arg with either '8002' (shell) or "8002" (JSON list).
    assert re.search(r"(?:--port[ =]|\"--port\",\s*\")?\b8002\b", dockerfile_text), (
        "Dockerfile CMD must launch uvicorn on port 8002"
    )
    assert "uvicorn" in dockerfile_text


def test_dockerfile_does_not_auto_run_alembic_or_seed(
    dockerfile_text: str,
) -> None:
    code = "\n".join(
        line for line in dockerfile_text.splitlines()
        if not line.lstrip().startswith("#")
    )
    # No alembic invocation in the executable section.
    assert "alembic" not in code, (
        "Dockerfile must not run alembic at build/start time; "
        "migrations are operator-driven."
    )
    # No invocation of the seed CLI module.
    assert "seed_demo" not in code, (
        "Dockerfile must not auto-run the seed CLI; seed is "
        "operator-driven."
    )
    # No CMD that runs migrations or seed.
    assert "upgrade head" not in code
