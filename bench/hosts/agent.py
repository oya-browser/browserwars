"""A single bounded Gemini policy and observation format for every remote browser."""

import asyncio
import json
import re
from http import HTTPStatus
from time import perf_counter
from urllib.parse import urlsplit

from constants import (
    ACTION_MS,
    ARENA_AUTH,
    ARENA_ORIGIN,
    DEFAULT_TIMEZONE,
    GOOGLE,
    HOSTED_ORIGIN,
    MAX_CALLS,
    MAX_CHARS,
    MAX_FIELD,
    MAX_OUTPUT,
    MENU_READY,
    MS,
    REQUEST_TIMEOUT,
    SETTLE_SECONDS,
    VIEWPORT,
)
from hosted import HostedAccess
from workload import capture, digest

BLOCKED = re.compile(
    r"\b(save|submit order|cancel order|delete|remove|refund|invoice|sign out|log out|reset password)\b", re.I
)
GENERATE = {"temperature": 0, "responseMimeType": "application/json", "maxOutputTokens": MAX_OUTPUT}


class AbortStudy(Exception):
    """Infrastructure failures invalidate comparisons, including model substitutions."""


class ViewportMismatch(AbortStudy):
    """Keep browser settings failures distinct from task scores."""

    def __init__(self, actual):
        super().__init__("viewport_mismatch")
        self.actual = actual


def outside_site(url):
    """Only foreign requests match the denial route. Site requests use the browser network."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}" != HOSTED_ORIGIN or "\\" in url


async def deny_foreign(route):
    """Never let a page link carry the task or browser off the authorized site."""
    await route.abort()


async def _phase(metrics, name, operation):
    """Record time spent even when readiness fails or the trial is cancelled."""
    start = perf_counter()
    try:
        return await operation
    finally:
        metrics[name] = round((perf_counter() - start) * MS)


async def prepare(browser, env, events, relay=None, *, phases=None):
    """Fresh isolated context, fixed display settings and login confined to the fixture origin."""
    hosted = isinstance(relay, HostedAccess)
    origin = ARENA_ORIGIN if relay and not hosted else env["WEBARENA_URL"].rstrip("/")
    timezone = env.get("BENCH_TIMEZONE", DEFAULT_TIMEZONE)
    context = await browser.new_context(
        viewport=VIEWPORT,
        locale="en-US",
        timezone_id=timezone,
        service_workers="block",
        device_scale_factor=1,
    )
    context.set_default_timeout(ACTION_MS)
    page = await context.new_page()
    # Headed hosts sometimes report the window size including browser chrome.
    cdp = await context.new_cdp_session(page)
    metrics = {**VIEWPORT, "deviceScaleFactor": 1, "mobile": False}
    await cdp.send("Emulation.setDeviceMetricsOverride", metrics)
    page.on("response", lambda response: capture(response, events))
    start = origin + "/admin"
    login = True

    async def gate(route):
        nonlocal login
        req = route.request
        parts = urlsplit(req.url)
        if f"{parts.scheme}://{parts.netloc}" != origin or req.method not in {"GET", "HEAD", "POST"}:
            return await route.abort()
        if login and req.url == start and req.method == "GET":
            login = False
            headers = {**req.headers, ARENA_AUTH: env["WEBARENA_ADMIN_LOGIN"]}
            response = await route.fetch(headers=headers, max_redirects=0)
            return await route.fulfill(response=response)
        return await route.continue_()

    if hosted:
        page.on("response", relay.capture)
        receipt = await cdp.send("Network.setCookie", relay.cookie())
        if not receipt.get("success"):
            raise AbortStudy("site_cookie_failed")
        await context.route(outside_site, deny_foreign)
    else:
        await context.route("**/*", relay.route if relay else gate)
    timings = phases if phases is not None else {}
    response = await _phase(timings, "navigation", page.goto(
        start, wait_until="domcontentloaded", timeout=REQUEST_TIMEOUT * MS
    ))
    if hosted and (not response or response.status != HTTPStatus.OK or not page.url.startswith(start)):
        raise AbortStudy("direct_login_failed")
    dashboard = page.locator("#menu-magento-reports-report, #menu-magento-backend-dashboard").first
    await _phase(timings, "dashboard", dashboard.wait_for())
    menu = page.locator(MENU_READY).first
    await _phase(timings, "menu", menu.wait_for(timeout=REQUEST_TIMEOUT * MS))
    mask = page.locator(".loading-mask").first
    await _phase(timings, "mask", mask.wait_for(state="hidden"))
    # Reapply after the host finishes its own initial window adjustment.
    await cdp.send("Emulation.setDeviceMetricsOverride", metrics)
    await asyncio.sleep(SETTLE_SECONDS)
    if not page.url.startswith(start):
        raise AbortStudy("fixture")
    actual = await page.evaluate("[innerWidth,innerHeight]")
    if not isinstance(actual, list) or len(actual) != 2 or not all(type(x) is int for x in actual):
        raise AbortStudy("invalid_viewport")
    if actual != list(VIEWPORT.values()):
        raise ViewportMismatch(actual)
    if hosted:
        actual = await page.evaluate("[navigator.language,Intl.DateTimeFormat().resolvedOptions().timeZone]")
        if actual != ["en-US", timezone]:
            raise AbortStudy("browser_settings_mismatch")
    return page


async def observe(page, origin=None):
    """Mask session URLs and transient form keys before sending a bounded page view."""
    if origin == HOSTED_ORIGIN and outside_site(page.url):
        raise AbortStudy("off_site")
    text = await page.locator("body").aria_snapshot(timeout=ACTION_MS)
    if origin == HOSTED_ORIGIN and outside_site(page.url):
        raise AbortStudy("off_site")
    text = re.sub(r"(?m)^\s*- /url:.*$", "", text)
    text = re.sub(r"/key/[^/\s]+", "/key/[masked]", text)
    return text[:MAX_CHARS]


async def act(page, choice, capture=None):
    """No arbitrary code, URL, credentials or SDK controls are exposed to Gemini."""
    action = choice["action"]
    if action == "wait":
        await asyncio.sleep(SETTLE_SECONDS)
        return
    name = choice["name"]
    if not isinstance(name, str) or BLOCKED.search(name):
        raise ValueError("Unsupported action")
    element = page.get_by_role(choice["role"], name=name, exact=True).nth(int(choice.get("index", 0)))
    value = str(choice.get("value", ""))[:MAX_FIELD]
    operations = {
        "click": element.click,
        "fill": lambda: element.fill(value),
        "select": lambda: element.select_option(label=value),
        "enter": lambda: element.press("Enter"),
    }
    if action not in operations:
        raise ValueError("Unknown action")
    if capture is not None:
        step = await capture.inspect(element, choice, value)
    await operations[action]()
    if capture is not None:
        capture.steps.append(step)
    await asyncio.sleep(SETTLE_SECONDS)


def account(record, body):
    """Provider-reported totals include reasoning. Never silently count unknown usage as zero."""
    version = body.get("modelVersion")
    if (
        not isinstance(version, str)
        or not re.fullmatch(r"[A-Za-z0-9._-]{1,96}", version)
        or record.get("model_version", version) != version
    ):
        raise AbortStudy("model_version")
    record["model_version"] = version
    usage = body.get("usageMetadata", {})
    inputs, total = usage.get("promptTokenCount"), usage.get("totalTokenCount")
    if type(inputs) is not int or type(total) is not int or not 0 < inputs <= total:
        record["usage_complete"] = False
        return
    cached = usage.get("cachedContentTokenCount", 0)
    if type(cached) is not int or not 0 <= cached <= inputs:
        record["usage_complete"] = False
        return
    record["cached"] = record.get("cached", 0) + cached
    record["input"] += inputs
    record["output"] += total - inputs


async def generate(http, env, model, contents, record):
    """Use one API family with no provider-level retries or fallback models."""
    record["calls"] += 1
    record["pending"] = True
    before = perf_counter()
    response = await http.post(
        GOOGLE + model + ":generateContent",
        timeout=REQUEST_TIMEOUT,
        headers={"x-goog-api-key": env["GEMINI_API_KEY"]},
        json={"contents": contents, "generationConfig": GENERATE},
    )
    record["model_ms"] += round((perf_counter() - before) * MS)
    if not response.is_success:
        raise AbortStudy("gemini_http_" + str(response.status_code))
    body = response.json()
    account(record, body)
    record["pending"] = False
    candidates = body.get("candidates") or []
    if not candidates or not candidates[0].get("content", {}).get("parts"):
        raise AbortStudy("empty_model_response")
    parts = candidates[0]["content"]["parts"]
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))


async def solve(page, http, env, model, prompt, record, first, capture=None, navigate=False):
    """Keep the same turn budget, history and observation truncation for all sessions."""
    from playwright.async_api import TimeoutError as ActionTimeout

    contents = []
    feedback = ""
    for step in range(MAX_CALLS - int(navigate)):
        snapshot = first if not step else await observe(page, env.get("WEBARENA_URL"))
        text = (prompt if not step else feedback) + "\nPage:\n" + snapshot
        contents.append({"role": "user", "parts": [{"text": text}]})
        reply = await generate(http, env, model, contents, record)
        contents.append({"role": "model", "parts": [{"text": reply}]})
        record["steps"].append({"observation": digest(snapshot), "reply": digest(reply)})
        feedback = ""
        try:
            choice = json.loads(reply)
            if isinstance(choice, dict) and choice.get("task_type") == "RETRIEVE":
                return choice
            if navigate and isinstance(choice, dict) and choice.get("action") == "ready":
                return choice
            await act(page, choice, capture)
        except (KeyError, ValueError, TypeError, ActionTimeout):
            feedback = "Action unavailable. Use a visible control or return the answer."
    return None
