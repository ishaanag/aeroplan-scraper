"""Browser session management via Chrome DevTools Protocol."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from patchright.async_api import Browser, BrowserContext, Page, async_playwright

logger = logging.getLogger(__name__)

CDP_PORT = 9222


@asynccontextmanager
async def browser_session(
    headless: bool = False,
) -> AsyncIterator[tuple[BrowserContext, Page]]:
    """Connect to the user's real Chrome browser via CDP.

    The user must launch Chrome with remote debugging enabled first:
        open -na "Google Chrome" --args --remote-debugging-port=9222 --no-first-run

    The user must be logged into Aeroplan manually before running searches.
    """
    async with async_playwright() as pw:
        try:
            browser: Browser = await pw.chromium.connect_over_cdp(
                f"http://localhost:{CDP_PORT}"
            )
            logger.info("Connected to existing Chrome via CDP on port %d", CDP_PORT)
        except Exception as e:
            raise RuntimeError(
                f"\n\nCould not connect to Chrome on port {CDP_PORT}.\n"
                "Please quit Chrome completely, then reopen it with remote debugging:\n\n"
                '  open -na "Google Chrome" --args --remote-debugging-port=9222 --no-first-run\n\n'
                "Then log into Aeroplan and re-run this command."
            ) from e

        context: BrowserContext = browser.contexts[0] if browser.contexts else await browser.new_context()
        page: Page = context.pages[0] if context.pages else await context.new_page()

        try:
            yield context, page
        finally:
            # Don't close the browser — it's the user's real Chrome
            pass

