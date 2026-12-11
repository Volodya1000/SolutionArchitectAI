from pathlib import Path

import pytest

from tools.check_resource_construction import (
    forbidden_construction,
    resource_construction_violations,
)


@pytest.mark.parametrize(
    ("source", "constructor", "owner"),
    [
        ("import httpx\nhttpx.Client()", "httpx.Client", "di/providers/app.py"),
        (
            "import httpx as transport\ntransport.AsyncClient()",
            "httpx.AsyncClient",
            "di/providers/app.py",
        ),
        (
            "from httpx import Client as HttpClient\nHttpClient()",
            "httpx.Client",
            "di/providers/app.py",
        ),
        (
            "from sqlalchemy.ext.asyncio import AsyncSession\nAsyncSession()",
            "sqlalchemy.ext.asyncio.AsyncSession",
            "di/providers/app.py",
        ),
        (
            "import sqlalchemy.ext.asyncio\nsqlalchemy.ext.asyncio.create_async_engine('dsn')",
            "sqlalchemy.ext.asyncio.create_async_engine",
            "di/migrate.py",
        ),
        (
            "from sqlalchemy.ext.asyncio import async_sessionmaker as Sessions\nSessions[Session]()",
            "sqlalchemy.ext.asyncio.async_sessionmaker",
            "di/providers/app.py",
        ),
        (
            "from dishka import make_async_container as assemble\nassemble()",
            "dishka.make_async_container",
            "di/main.py",
        ),
        (
            "import dishka\ndishka.make_container()",
            "dishka.make_container",
            "di/providers/task_scope.py",
        ),
        (
            "from psycopg_pool import AsyncConnectionPool as Pool\nPool[Connection[Row]]()",
            "psycopg_pool.AsyncConnectionPool",
            "di/providers/extraction.py",
        ),
        (
            "import psycopg_pool as pools\npools.ConnectionPool()",
            "psycopg_pool.ConnectionPool",
            "di/providers/extraction.py",
        ),
    ],
)
def test_resource_creation_requires_its_owner(source: str, constructor: str, owner: str) -> None:
    assert forbidden_construction(source, "application/services/leaked.py") == [
        f"application/services/leaked.py:2: {constructor}"
    ]
    assert not forbidden_construction(source, owner)


def test_composition_root_permissions_do_not_spread_between_resources() -> None:
    assert forbidden_construction("import httpx\nhttpx.Client()", "di/main.py") == [
        "di/main.py:2: httpx.Client"
    ]
    assert forbidden_construction(
        "from dishka import make_async_container\nmake_async_container()",
        "di/providers/app.py",
    ) == ["di/providers/app.py:2: dishka.make_async_container"]


def test_resource_types_and_unrelated_constructors_are_allowed() -> None:
    source: str = """
from httpx import Client as HttpClient
from psycopg_pool import AsyncConnectionPool
from custom_library import Client

def adapter(client: HttpClient, pool: AsyncConnectionPool[Connection]) -> None:
    Client()
"""
    assert not forbidden_construction(source, "infrastructure/llm/adapter.py")


def test_original_resource_guard_still_rejects_forwarded_constructor_names() -> None:
    assert forbidden_construction(
        "from .forwarding import AsyncSession\nAsyncSession()", "application/leaked.py"
    ) == ["application/leaked.py:2: AsyncSession"]


def test_resource_scan_reports_nested_product_modules(tmp_path: Path) -> None:
    module: Path = tmp_path / "infrastructure/nested/client.py"
    module.parent.mkdir(parents=True)
    module.write_text("from httpx import Client as HTTP\nHTTP()", encoding="utf-8")
    assert resource_construction_violations(tmp_path) == [
        "infrastructure/nested/client.py:2: httpx.Client"
    ]
