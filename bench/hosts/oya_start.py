"""Start one owned Oya cloud browser and obtain its ticket without listing the account's fleet."""

import asyncio
from urllib.parse import parse_qs, urlsplit

from oya_browser import AsyncBrowser, OyaError, _start
from oya_browser._constants import START_TIMEOUT_S

from constants import STARTUP_TIMEOUT

CLOUD = "oya-cloud"


async def _stop_owned(client, browser_id):
    result = await client.browser.stop([browser_id])
    if result.get("stopped") != 1:
        raise RuntimeError("Unconfirmed Oya release")


def _ticket(detail, browser_id):
    """A listed sandbox can still be disconnected. Only accept a ticket for this fresh browser."""
    if detail.get("id") != browser_id or detail.get("reused"):
        raise ValueError("Unexpected Oya browser identity")
    url = detail.get("cdpUrl")
    if not url or detail.get("health") == "dead":
        return None
    parts = urlsplit(url)
    targets = parse_qs(parts.query, keep_blank_values=True).get("browser", [browser_id])
    if parts.scheme != "wss" or not parts.hostname or parts.username is not None or targets != [browser_id]:
        raise ValueError("Invalid Oya cloud CDP endpoint")
    return url


async def _detail(browser):
    """Only a missing record can be transient while the sandbox connects."""
    try:
        return _ticket(await browser.status(), browser.id)
    except OyaError as error:
        if not _start.not_recorded(error):
            raise
        return None


async def _check_start(client, browser_id):
    """Preserve the SDK's terminal states even while the detail endpoint still returns 404."""
    try:
        _start.raise_if_ended(await client.control.session(browser_id))
    except OyaError as error:
        if not _start.not_recorded(error):
            raise


async def _wait(client, browser):
    """Keep the SDK's polling cadence within the runner's original end-to-end startup budget."""
    loop = asyncio.get_running_loop()
    started = loop.time()
    async with asyncio.timeout(STARTUP_TIMEOUT):
        while not (url := await _detail(browser)):
            await _check_start(client, browser.id)
            elapsed = loop.time() - started
            await asyncio.sleep(_start.pause(elapsed, STARTUP_TIMEOUT - elapsed))
        return url


async def start_cloud(client, persona, stack):
    """Use the pinned 0.3.2 SDK's idempotent start and register release before any readiness I/O."""
    body = _start.start_body(persona, CLOUD, None, {})
    info = await client._http.request("POST", "/api/browsers/start", body, START_TIMEOUT_S,
                                      headers=_start.start_headers(None))
    if info.get("provider") != CLOUD or info.get("reused") or not isinstance(info.get("id"), str) or not info["id"]:
        raise ValueError("Expected a fresh Oya cloud session")
    stack.push_async_callback(_stop_owned, client, info["id"])
    browser = AsyncBrowser(client._http, info)
    direct = _ticket(info, browser.id) if info.get("status") == "ready" else None
    browser.cdp_url = direct or await _wait(client, browser)
    return browser
