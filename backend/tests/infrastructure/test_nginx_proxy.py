import http.client
from collections.abc import Iterator
from time import monotonic
from typing import Final
from urllib.parse import SplitResult, urlsplit

import httpx
import pytest

from backend.test_helpers.nginx_proxy import NginxProxy, nginx_proxy
from solution_architect_ai.config.models import RetryConfig
from solution_architect_ai.presentation.api_models import ApiFailure

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.integration]


@pytest.fixture(name="proxy", scope="module")
def proxy_fixture(tmp_path_factory: pytest.TempPathFactory) -> Iterator[NginxProxy]:
    with nginx_proxy(tmp_path_factory.mktemp("nginx")) as running:
        yield running


def assert_api_failure(response: httpx.Response, status: int, code: str) -> None:
    assert response.status_code == status
    assert response.headers["content-type"] == "application/json"
    assert response.json() == {"code": code}
    assert ApiFailure.model_validate(response.json()).code == code
    assert response.headers.get_list("cache-control") == ["private, no-store"]
    assert response.headers.get_list("x-content-type-options") == ["nosniff"]
    assert response.headers["referrer-policy"] == "same-origin"
    assert "content-security-policy" not in response.headers
    assert "content-disposition" not in response.headers


def test_default_proxy_timeout_exceeds_the_maximum_backend_generation_budget(
    proxy: NginxProxy,
) -> None:
    budget: RetryConfig = RetryConfig(deadline_seconds=3600, request_timeout_seconds=600)
    configured: str = proxy.default_timeout()

    assert configured.endswith("s")
    assert float(configured.removesuffix("s")) > budget.deadline_seconds
    assert "proxy_read_timeout 1s;" in proxy.effective_config()


@pytest.mark.parametrize(
    ("path", "status", "code"),
    [("/api/disconnect", 502, "backend_unavailable"), ("/api/timeout", 504, "backend_timeout")],
)
def test_proxy_generated_failures_preserve_status_and_use_the_api_contract(
    proxy: NginxProxy, path: str, status: int, code: str
) -> None:
    with httpx.Client(base_url=proxy.base_url, trust_env=False, timeout=5) as client:
        response: httpx.Response = client.get(path)

    assert_api_failure(response, status, code)


def rejected_request(proxy: NginxProxy, path: str, content_length: str) -> httpx.Response:
    address: SplitResult = urlsplit(proxy.base_url)
    connection: http.client.HTTPConnection = http.client.HTTPConnection(
        "127.0.0.1", address.port, timeout=5
    )
    try:
        connection.putrequest("POST", path)
        connection.putheader("Content-Length", content_length)
        connection.endheaders()
        raw: http.client.HTTPResponse = connection.getresponse()
        return httpx.Response(raw.status, headers=raw.getheaders(), content=raw.read())
    finally:
        connection.close()


@pytest.mark.parametrize(
    "path",
    [
        "/api/upload",
        "/api",
        "/api?upload=1",
        "/api%2Fupload",
        "/%61pi/upload",
        "/x/../api/upload",
        "/api/upload.svg",
        "/api/upload.html",
    ],
)
def test_nginx_rejects_oversized_api_requests_as_private_json(proxy: NginxProxy, path: str) -> None:
    response: httpx.Response = rejected_request(proxy, path, str(20 * 1024 * 1024 + 1))

    assert_api_failure(response, 413, "document_too_large")


@pytest.mark.parametrize(
    ("path", "status", "body"),
    [
        ("/api/backend-error", 503, b'{"code":"specific_backend_error","message":"preserved"}'),
        (
            "/api/backend-too-large",
            413,
            b'{"code":"document_too_large","message":"backend validation"}',
        ),
    ],
)
def test_backend_errors_are_not_replaced_by_nginx(
    proxy: NginxProxy, path: str, status: int, body: bytes
) -> None:
    with httpx.Client(base_url=proxy.base_url, trust_env=False, timeout=5) as client:
        response: httpx.Response = client.get(path)

    assert response.status_code == status
    assert response.content == body
    assert response.headers["x-upstream"] == "preserved"
    assert response.headers.get_list("cache-control") == ["private, no-store"]
    assert response.headers.get_list("x-content-type-options") == ["nosniff"]


def test_sse_keeps_streaming_beyond_the_proxy_idle_timeout(proxy: NginxProxy) -> None:
    started: float = monotonic()
    events: list[str] = []
    first_at: float = 0
    with (
        httpx.Client(base_url=proxy.base_url, trust_env=False, timeout=5) as client,
        client.stream("GET", "/api/events") as response,
    ):
        for line in response.iter_lines():
            if line:
                if not events:
                    first_at = monotonic() - started
                events.append(line)
        assert response.headers.get_list("cache-control") == ["private, no-store"]

    assert events == ["data: 0", "data: 1", "data: 2"]
    assert first_at < 1
    assert monotonic() - started > 1


@pytest.mark.parametrize("path", ["/", "/api-other", "/apix?upload=1", "/asset.css"])
def test_non_api_errors_remain_html_and_do_not_receive_api_cache_headers(
    proxy: NginxProxy, path: str
) -> None:
    response: httpx.Response = rejected_request(proxy, path, str(20 * 1024 * 1024 + 1))

    assert response.status_code == 413
    assert response.headers["content-type"].startswith("text/html")
    assert "cache-control" not in response.headers
    assert response.headers.get_list("x-content-type-options") == ["nosniff"]


def test_response_before_the_idle_deadline_passes_through(proxy: NginxProxy) -> None:
    with httpx.Client(base_url=proxy.base_url, trust_env=False, timeout=5) as client:
        response: httpx.Response = client.get("/api/slow")

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert response.headers.get_list("cache-control") == ["private, no-store"]


def test_header_parsing_errors_use_api_json_before_location_selection(proxy: NginxProxy) -> None:
    response: httpx.Response = rejected_request(proxy, "/api/upload", "invalid-number")

    assert_api_failure(response, 400, "bad_request")
