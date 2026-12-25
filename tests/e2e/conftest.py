import os
from collections.abc import Iterator

import pytest
from playwright.sync_api import APIRequestContext, sync_playwright


@pytest.fixture
def api_request() -> Iterator[APIRequestContext]:
    # Stop Playwright's event loop after each test so asyncio-based unit tests
    # can run in the same pytest invocation without an active sync API loop.
    with sync_playwright() as playwright:
        context = playwright.request.new_context(
            base_url=os.getenv("API_BASE_URL", "http://localhost:8000"),
            timeout=5_000,
        )
        try:
            yield context
        finally:
            context.dispose()
