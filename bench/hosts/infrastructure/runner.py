"""Bound one provider at a time. Session cleanup runs before a profile can be reopened or deleted."""

import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
from time import perf_counter
from uuid import uuid4

from constants import ACTION_MS, MS, RELEASE_TIMEOUT, STARTUP_TIMEOUT, TIMEOUT
from providers import session
from .constants import CAP, SAVE_SECONDS
from .profiles import Profile
from .probes import READ, SINGLE, WRITE, elapsed, fixture


async def _close(callback, record):
    try:
        async with asyncio.timeout(RELEASE_TIMEOUT):
            await callback()
    except Exception:
        record["cleanup_failed"] = True


@asynccontextmanager
async def _page(pw, env, record, profile=None):
    """Track unknown startup outcomes separately from failed interactions with a known browser."""
    async with AsyncExitStack() as stack:
        started = False
        try:
            async with asyncio.timeout(STARTUP_TIMEOUT):
                endpoint = await stack.enter_async_context(session(record["provider"], env, record, profile=profile))
                started = True
                browser = await pw.chromium.connect_over_cdp(
                    endpoint.url, headers=endpoint.headers, timeout=STARTUP_TIMEOUT * MS)
                stack.push_async_callback(_close, browser.close, record)
                page = await fixture(browser)
        finally:
            if not started:
                record["cleanup_failed"] = True
        yield page


async def _start(stack, open_page):
    try:
        return await stack.enter_async_context(open_page())
    except Exception:
        return None


async def _responding(page):
    try:
        async with asyncio.timeout(ACTION_MS / MS):
            return page is not None and await page.evaluate("true") is True
    except Exception:
        return False


async def _concurrency(open_page):
    """Retest both pages together before releasing either. Earlier starts may already have dropped."""
    started = perf_counter()
    async with AsyncExitStack() as stack:
        async with asyncio.TaskGroup() as group:
            starts = [group.create_task(_start(stack, open_page)) for _ in range(CAP)]
        pages = [task.result() for task in starts]
        responses = await asyncio.gather(*(_responding(page) for page in pages))
        count = sum(ok and not page.is_closed() for ok, page in zip(responses, pages))
        return dict(ready=count, requested=CAP, all_ready_ms=elapsed(started) if count == CAP else None)


async def _persistence(open_page, record):
    marker = uuid4().hex
    stack = AsyncExitStack()
    profile = Profile(stack, record)
    try:
        async with open_page(profile) as page:
            async with asyncio.timeout(TIMEOUT):
                await page.evaluate(WRITE, marker)
                if await page.evaluate(READ, marker) != {"cookie": True, "storage": True}:
                    raise ValueError("Marker setup failed")
                if profile.anchor:
                    await profile.capture("anchor", *profile.anchor)
        if record["cleanup_failed"] or not profile.key:
            raise ValueError("Unconfirmed first session")
        await asyncio.sleep(SAVE_SECONDS)
        async with open_page(profile) as page:
            async with asyncio.timeout(TIMEOUT):
                values = await page.evaluate(READ, marker)
                return {key: values[key] is True for key in ("cookie", "storage")}
    finally:
        await _close(stack.aclose, record)


async def _measure(study, open_page, record):
    if study == "concurrency":
        return await _concurrency(open_page)
    if study == "persistence":
        return await _persistence(open_page, record)
    async with open_page() as page:
        async with asyncio.timeout(TIMEOUT):
            return await SINGLE[study](page)


async def attempt(study, provider, pw, env):
    """Keep provider exceptions, endpoints, profile IDs and all fixture markers out of evidence."""
    record = dict(provider=provider, cleanup_failed=False)

    def open_page(profile=None):
        return _page(pw, env, record, profile)

    try:
        record["metrics"] = await _measure(study, open_page, record)
        record["outcome"] = "measured"
    except TimeoutError:
        record["outcome"] = "timeout"
    except Exception:
        record["outcome"] = "unavailable"
    return record
