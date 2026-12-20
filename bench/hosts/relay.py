"""Serve one isolated Magento site to remote CDP sessions without publishing a tunnel."""

from collections import Counter
from html import escape
from time import perf_counter
from http import HTTPStatus
from urllib.parse import urljoin, urlsplit

import httpx

from constants import (
    ARENA_AUTH,
    ARENA_LOGIN,
    ARENA_ORIGIN,
    DASHBOARD_MARKERS,
    MAX_REDIRECTS,
    MS,
    REQUEST_TIMEOUT,
)

FORWARD = {"accept", "accept-language", "content-type", "origin", "referer", "user-agent", "x-requested-with"}
OMIT = {"connection", "transfer-encoding", "content-length", "content-encoding", "set-cookie", "location"}


class OriginMismatch(ValueError):
    """A redirect outside the synthetic site must never leave the private relay."""


def allowed(url):
    """Require an exact virtual origin, including scheme, host and port."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}" == ARENA_ORIGIN and "\\" not in url


class Loopback(httpx.AsyncHTTPTransport):
    """Keep virtual Host and cookie scope intact while connecting only to the assigned port."""

    def __init__(self, port):
        super().__init__(trust_env=False)
        self.port = port

    async def handle_async_request(self, request):
        """Pin every hop including redirects to the disposable container."""
        if not allowed(str(request.url)):
            raise ValueError("Off-site request")
        endpoint = request.url.copy_with(host="127.0.0.1", port=self.port)
        fixed = httpx.Request(
            request.method,
            endpoint,
            headers=request.headers,
            stream=request.stream,
            extensions=request.extensions,
        )
        return await super().handle_async_request(fixed)


def client_for(port):
    """Use an independent cookie jar for each preflight and each browser."""
    return httpx.AsyncClient(transport=Loopback(port), timeout=REQUEST_TIMEOUT, trust_env=False)


async def fetch(client, method, url, headers, data=None, *, navigation=False):
    """Follow only in-fixture redirects, preserving Magento's login cookies."""
    cookies = []
    for _ in range(MAX_REDIRECTS):
        if not allowed(url) or method not in {"GET", "HEAD", "POST"}:
            raise ValueError("Out of scope")
        response = await client.request(method, url, headers=headers, content=data)
        cookies.extend(response.headers.get_list("set-cookie"))
        if not response.has_redirect_location:
            return response, cookies
        url = urljoin(url, response.headers["location"])
        if not allowed(url):
            raise OriginMismatch("Off-site redirect")
        if navigation:
            # Playwright automatically continues native redirects without a second route callback.
            # A new document navigation keeps the redirected URL inside the private relay.
            if method == "POST" and response.status_code in {
                HTTPStatus.TEMPORARY_REDIRECT,
                HTTPStatus.PERMANENT_REDIRECT,
            }:
                raise ValueError("Unsupported POST replay")
            markup = f'<meta http-equiv="refresh" content="0;url={escape(url, quote=True)}">'
            return httpx.Response(
                HTTPStatus.OK, headers={"content-type": "text/html; charset=utf-8"}, text=markup
            ), cookies
        headers = {k: v for k, v in headers.items() if k.lower() in FORWARD}
        if response.status_code in {HTTPStatus.MOVED_PERMANENTLY, HTTPStatus.FOUND, HTTPStatus.SEE_OTHER}:
            method, data = "GET", None
    raise ValueError("Too many redirects")


async def ready(port):
    """Verify a real dashboard before spending on a cloud browser."""
    async with client_for(port) as client:
        response, _ = await fetch(client, "GET", ARENA_ORIGIN + "/admin", {ARENA_AUTH: ARENA_LOGIN})
        return response.status_code == HTTPStatus.OK and any(
            mark in response.text for mark in DASHBOARD_MARKERS
        )


class Relay:
    """Handle only the test site's own traffic. Discard all cookies with the trial."""

    def __init__(self, client):
        self.client = client
        self.login = True
        self.failed = False
        self.stats = Counter(intercepted=0, denied=0, in_flight=0, peak=0, completed=0)
        self.errors = Counter()

    def snapshot(self):
        """Copy bounded timing and outcome counters without request data or exception text."""
        return {**self.stats, "errors": dict(self.errors)}

    async def _measure(self, key, operation):
        """Keep maxima only, including the wait on a failed request."""
        start = perf_counter()
        try:
            return await operation
        finally:
            self.stats[key] = max(self.stats[key], round((perf_counter() - start) * MS))

    async def route(self, route):
        """Account for each intercepted request once, also on cancellation."""
        self.stats["intercepted"] += 1
        self.stats["in_flight"] += 1
        self.stats["peak"] = max(self.stats["peak"], self.stats["in_flight"])
        try:
            return await self._handle(route)
        finally:
            self.stats["in_flight"] -= 1
            self.stats["completed"] += 1

    async def _handle(self, route):
        req = route.request
        if not allowed(req.url) or req.method not in {"GET", "HEAD", "POST"}:
            self.stats["denied"] += 1
            return await route.abort()
        headers = {k: v for k, v in req.headers.items() if k.lower() in FORWARD}
        login = self.login and req.url == ARENA_ORIGIN + "/admin" and req.method == "GET"
        if login:
            self.login = False
            headers[ARENA_AUTH] = ARENA_LOGIN
        try:
            response, cookies = await self._measure("login_ms" if login else "max_fetch_ms", fetch(
                self.client, req.method, req.url, headers, req.post_data_buffer,
                navigation=req.is_navigation_request(),
            ))
        except (ValueError, httpx.HTTPError) as exc:
            self.errors[_failure(exc)] += 1
            self.failed = True
            return await route.abort()
        if response.is_server_error:
            self.errors["http_5xx"] += 1
            self.failed = True
        await self._deliver(route, response, cookies)

    async def _deliver(self, route, response, cookies):
        reply = {k: v for k, v in response.headers.items() if k.lower() not in OMIT}
        if cookies:
            reply["set-cookie"] = "\n".join(cookies)
        try:
            await self._measure("max_fulfill_ms", route.fulfill(
                status=response.status_code, headers=reply, body=response.content,
            ))
        except Exception:
            self.errors["fulfill"] += 1
            self.failed = True
            raise


def _failure(exc):
    """Classify fetch failures without storing request URLs, cookies or exception strings."""
    if isinstance(exc, OriginMismatch):
        return "redirect"
    if isinstance(exc, httpx.TimeoutException):
        return "timeout"
    return "rejected" if isinstance(exc, ValueError) else "transport"
