import os
from collections.abc import Iterator

import pytest
from playwright.sync_api import APIRequestContext, Playwright


@pytest.fixture
def api_request(playwright: Playwright) -> Iterator[APIRequestContext]:
    context = playwright.request.new_context(
        base_url=os.getenv("API_BASE_URL", "http://localhost:8000"),
        timeout=5_000,
    )
    try:
        yield context
    finally:
        context.dispose()
