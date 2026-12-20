"""Create a fresh browser through the selected vendor's SDK. CDP tickets stay in memory."""

import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field
from time import perf_counter
from math import ceil
from urllib.parse import urlencode

import anchorbrowser
import browser_use_sdk.v4
import browserbase
import httpx
import kernel
import oya_browser
import steel

from agent import AbortStudy
from anchor_native import bind_task
from oya_start import start_cloud
from constants import (
    ANCHOR_API,
    MINUTE_SECONDS,
    MS,
    OYA_PROD_ORIGIN,
    RELEASE_TIMEOUT,
    REQUEST_TIMEOUT,
    STARTUP_TIMEOUT,
    TIMEOUT,
    VIEWPORT,
    oya_origin,
)


@dataclass(repr=False)
class Endpoint:
    """Opaque connection details must never be included in the result files."""

    url: str
    headers: dict | None = None
    oya_session: object | None = None
    execute: object | None = None
    reconnect: object | None = None
    # Paths of the Oya API calls made on this session, so a replay's model calls can be counted.
    oya_calls: list | None = None
    # Runner housekeeping that happens after the vendor has released the browser. No vendor bills
    # for it, so the billing clock leaves it out; every host gets the same rule.
    after_release_ms: list = field(default_factory=list)
    startup_parts: dict = field(default_factory=dict)
    anchor_task: object | None = None
    # Only the paired pilot needs this identifier after release. It never goes into the journal.
    anchor_session_id: str | None = None


async def _oya(stack, env, profile=None):
    origin = oya_origin(env)
    # Production starts a fresh cloud browser per trial. A local Docker server has one connected browser to lend.
    cloud = origin == OYA_PROD_ORIGIN
    calls = []

    async def capture_call(response):
        calls.append(response.request.url.path)

    transport = httpx.AsyncClient(base_url=origin, trust_env=False, event_hooks={"response": [capture_call]})
    (profile.stack if profile else stack).push_async_callback(transport.aclose)
    client = await (profile.stack if profile else stack).enter_async_context(
        oya_browser.AsyncOya(api_key=env["OYA_API_KEY"], base_url=origin, client=transport)
    )
    # No proxy, as for the other hosts: Oya otherwise sends page traffic through a residential exit.
    persona_start = perf_counter()
    persona = (await profile.options("oya", client) if profile else
               (await client.personas.create(name="browserwars", proxy={"direct": True}))["id"])
    persona_ms = round((perf_counter() - persona_start) * MS)
    after_release = []

    async def forget():
        # Runs after the browser was stopped (callbacks unwind last in, first out).
        started = perf_counter()
        try:
            await client.personas.remove(persona)
        finally:
            after_release.append(round((perf_counter() - started) * MS))

    if not profile:
        stack.push_async_callback(forget)
    launch = perf_counter()
    session = await start_cloud(client, persona, stack) if cloud else await client.browser.start()
    launch_ms = round((perf_counter() - launch) * MS)
    if not cloud:
        # The SDK ends only its borrowed lane when session.reused is true.
        stack.push_async_callback(session.stop)
    return Endpoint(session.cdp_url or await session.fresh_cdp_url(), oya_session=session, oya_calls=calls,
                    after_release_ms=after_release, startup_parts=dict(persona_ms=persona_ms, sdk_start_ms=launch_ms))


async def _browser_use(stack, env, profile=None):
    client = await (profile.stack if profile else stack).enter_async_context(
        browser_use_sdk.v4.AsyncBrowserUse(
            api_key=env["BROWSER_USE_API_KEY"], max_retries=0, timeout=REQUEST_TIMEOUT
        )
    )
    options = await profile.options("browser-use", client) if profile else {}
    session = await client.browsers.create(
        **options,
        timeout=ceil((STARTUP_TIMEOUT + TIMEOUT) / MINUTE_SECONDS),
        browser_screen_width=VIEWPORT["width"],
        browser_screen_height=VIEWPORT["height"],
        allow_resizing=True,
        proxy_country_code=None,
        solve_captchas=False,
        enable_recording=False,
    )
    stack.push_async_callback(client.browsers.stop, session.id)

    # Browser Use may return an HTTPS discovery endpoint. Use its authenticated CDP ticket.
    async def reconnect():
        ticket = await client.browsers.connect(session.id)
        if not ticket.url.startswith("wss://"):
            raise ValueError("Missing secure CDP endpoint")
        return Endpoint(ticket.url, ticket.headers, reconnect=reconnect)

    return await reconnect()


async def _browserbase(stack, env, profile=None):
    client = await (profile.stack if profile else stack).enter_async_context(
        browserbase.AsyncBrowserbase(
            api_key=env["BROWSERBASE_API_KEY"],
            base_url="https://api.browserbase.com",
            max_retries=0,
            timeout=REQUEST_TIMEOUT,
        )
    )
    project = env["BROWSERBASE_PROJECT_ID"]
    options = await profile.options("browserbase", client, project) if profile else {}
    session = await client.sessions.create(
        project_id=project,
        proxies=False,
        keep_alive=True,
        api_timeout=TIMEOUT + STARTUP_TIMEOUT,
        browser_settings={
            **options,
            "viewport": VIEWPORT,
            "solve_captchas": False,
            "log_session": False,
            "record_session": False,
        },
    )
    stack.push_async_callback(
        client.sessions.update, session.id, project_id=project, status="REQUEST_RELEASE"
    )
    return Endpoint(session.connect_url)


async def _steel(stack, env, profile=None):
    client = await (profile.stack if profile else stack).enter_async_context(
        steel.AsyncSteel(
            steel_api_key=env["STEEL_API_KEY"],
            base_url="https://api.steel.dev",
            max_retries=0,
            timeout=REQUEST_TIMEOUT,
        )
    )
    options = await profile.options("steel", client) if profile else {}
    session = await client.sessions.create(
        **options,
        dimensions=VIEWPORT,
        recording=False,
        use_proxy=False,
        solve_captcha=False,
        api_timeout=(TIMEOUT + STARTUP_TIMEOUT) * MS,
    )
    stack.push_async_callback(client.sessions.release, session.id)
    if profile:
        await profile.capture("steel", client, session)
    query = urlencode({"apiKey": env["STEEL_API_KEY"], "sessionId": session.id})
    return Endpoint("wss://connect.steel.dev?" + query)


async def _kernel(stack, env, profile=None):
    client = await (profile.stack if profile else stack).enter_async_context(
        kernel.AsyncKernel(
            api_key=env["KERNEL_API_KEY"],
            base_url="https://api.onkernel.com/",
            max_retries=0,
            timeout=REQUEST_TIMEOUT,
        )
    )
    options = await profile.options("kernel", client) if profile else {}
    session = await client.browsers.create(
        **options,
        viewport=VIEWPORT, stealth=False, timeout_seconds=TIMEOUT + STARTUP_TIMEOUT
    )
    stack.push_async_callback(client.browsers.delete_by_id, session.session_id)

    async def execute(code):
        return await client.browsers.playwright.execute(session.session_id, code=code, timeout_sec=TIMEOUT, timeout=TIMEOUT)

    return Endpoint(session.cdp_ws_url, execute=execute)


async def delete_anchor(delete, key):
    """Anchor can return a status inside HTTP success. An unknown release must stop paid work."""
    result = await delete(key)
    status = result.data.status if result and result.data else None
    if not isinstance(status, str) or status.lower() not in {"ok", "success", "deleted", "ended"}:
        raise RuntimeError("Unconfirmed Anchor release")


async def _create_anchor(sessions, **options):
    """Distinguish a rejected startup from an agent miss without logging provider response bodies."""
    try:
        return await sessions.create_session(**options)
    except anchorbrowser.APIStatusError as error:
        raise AbortStudy(f"anchor_start_http_{error.status_code}") from None


def anchor_client(env):
    """Pin the vendor origin and disable SDK retries for both session and workflow creation."""
    return anchorbrowser.AsyncAnchorbrowser(
        api_key=env["ANCHORBROWSER_API_KEY"], base_url=ANCHOR_API, max_retries=0, timeout=REQUEST_TIMEOUT,
    )


def anchor_options(profile=None):
    """Preserve the same viewport, session ceiling and privacy settings on both Anchor routes."""
    off = {"active": False}
    limit = ceil((STARTUP_TIMEOUT + TIMEOUT) / MINUTE_SECONDS)
    browser = dict(profile or {}, viewport=VIEWPORT, headless=off, tracing=off, adblock=off,
                   popup_blocker=off, captcha_solver=off, extra_stealth=off)
    return dict(session=dict(proxy=off, recording=off, timeout=dict(max_duration=limit)), browser=browser)


async def _anchor(stack, env, profile=None):
    client = await (profile.stack if profile else stack).enter_async_context(anchor_client(env))
    options = await profile.options("anchor", client) if profile else {}
    created = (await _create_anchor(client.sessions, **anchor_options(options))).data
    stack.push_async_callback(delete_anchor, client.sessions.delete_session, created.id)
    if profile and not profile.key:
        profile.anchor = (client, created)
    return Endpoint(created.cdp_url, anchor_task=bind_task(client, created.id), anchor_session_id=created.id)


ADAPTERS = {
    "oya": _oya,
    "browser-use": _browser_use,
    "browserbase": _browserbase,
    "steel": _steel,
    "kernel": _kernel,
    "anchor": _anchor,
}


@asynccontextmanager
async def session(name, env, record, *, profile=None):
    """Register release before handing off the endpoint and record any cleanup failure.

    CDP must be encrypted, except to this machine (a local Oya server), where it never crosses a network.
    """
    stack = AsyncExitStack()
    try:
        params = {"profile": profile} if profile else {}
        endpoint = await ADAPTERS[name](stack, env, **params)
        if not endpoint.url or not endpoint.url.startswith(("wss://", "ws://localhost:", "ws://127.0.0.1:")):
            raise ValueError("Missing secure CDP endpoint")
        yield endpoint
    finally:
        task = asyncio.current_task()
        cancellations = task.cancelling()
        try:
            async with asyncio.timeout(RELEASE_TIMEOUT):
                await stack.aclose()
        except asyncio.CancelledError:
            record["cleanup_failed"] = True
            raise
        except Exception:
            record["cleanup_failed"] = True
            # A later cleanup error can replace CancelledError while the exit stack unwinds.
            if task.cancelling() > cancellations:
                raise asyncio.CancelledError from None
