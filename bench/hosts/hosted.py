"""Give one billed browser a fresh HTTPS WebArena site without relaying its traffic.

The site is shared, so a control service next to it hands out one lease at a time. Everything here
runs before a paid session exists, or after it has ended.
"""

import asyncio
import re
import sys
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from http import HTTPStatus

import httpx

from constants import (
    ARENA_DIGEST, BUSY_POLL, DASHBOARD_MARKERS, DENIAL_HEADER, HOSTED_ORIGIN, HOSTED_WAIT, LEASE_SECONDS,
    MAX_REDIRECTS, MINUTE_SECONDS, POLL_INTERVAL, RELEASE_TIMEOUT, REQUEST_TIMEOUT, RESET_TIMEOUT,
)
from docker_site import SetupError

COOKIE = "__Host-bw-trial"
DENIED = {HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN}
# A rate limit at the edge is a reason to keep waiting, like a held lease.
BUSY = {HTTPStatus.CONFLICT, HTTPStatus.TOO_MANY_REQUESTS}
# Named here so tests can move the wait's clock without freezing the event loop's own.
clock = time.monotonic
TOKEN = re.compile(r"[a-f0-9]{64}")
WAIT_MINUTES = HOSTED_WAIT // MINUTE_SECONDS
# Fixed sentences only: nothing the control service says is ever printed.
RESERVING = f"Reserving hosted WebArena. Reset and login check take up to {RESET_TIMEOUT // MINUTE_SECONDS} minutes."
WAITING = f"Hosted WebArena is in use. Waiting up to {WAIT_MINUTES} minutes. Ctrl+C to stop."
STILL_WAITING = "Still waiting for hosted WebArena. {} of " + f"{WAIT_MINUTES} minutes."
READY = "WebArena ready. Starting the cloud trial."
RELEASED = "Hosted WebArena released."
STAYED_BUSY = f"Hosted WebArena stayed in use for {WAIT_MINUTES} minutes. No browser started."
UNREACHABLE = "Could not reach hosted WebArena. Check your network. No browser started."
CONTROL_FAILED = "Hosted WebArena control service failed. No browser started."
IMAGE_DIFFERS = "Hosted WebArena image differs from this checkout. Update it. No browser started."
LEASE_ENDED = "Hosted WebArena lease ended during the trial. Attempt excluded."
RELEASE_FAILED = (
    f"Hosted WebArena release failed. The site frees itself within {-(-LEASE_SECONDS // MINUTE_SECONDS)} minutes."
)
NOT_READY = "Hosted WebArena HTTPS readiness failed. No browser started."


def say(line):
    """Progress goes to stderr, so --json output on stdout stays parseable."""
    print(line, file=sys.stderr)


@dataclass
class HostedAccess:
    """A random browser credential valid for this fixture only. Never export it in evidence."""

    key: str = field(repr=False)
    failed: bool = field(default=False, init=False)

    def capture(self, response):
        """Gateway outages and a lost lease are infrastructure failures, never model errors.

        Only the gateway's own marker counts as a lost lease: Magento also answers 403, and a model
        that wanders onto such a page must be scored, not excused.
        """
        if not response.url.startswith(HOSTED_ORIGIN + "/"):
            return
        lost = DENIAL_HEADER in response.headers
        if lost and not self.failed:
            say(LEASE_ENDED)
        self.failed = self.failed or lost or response.status >= HTTPStatus.INTERNAL_SERVER_ERROR

    def cookie(self):
        """The browser attaches the cookie only to this exact secure host."""
        return dict(name=COOKIE, value=self.key, url=HOSTED_ORIGIN + "/", path="/", secure=True, httpOnly=True, sameSite="Lax")


async def call(client, action, secret=None):
    """One control request. It carries the lease secret or nothing, never anything from .env."""
    try:
        return await client.post(f"{HOSTED_ORIGIN}/trial/{action}", json={"secret": secret} if secret else {})
    except httpx.HTTPError:
        raise SetupError(UNREACHABLE) from None


def answer(reply, status):
    """The control service's JSON object, or a setup failure for anything else it sent."""
    try:
        data = reply.json() if reply.status_code == status else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise SetupError(CONTROL_FAILED)
    return data


def token(data, name):
    """Secrets are checked for shape before use, so a broken service cannot plant a cookie value."""
    value = data.get(name)
    if not isinstance(value, str) or not TOKEN.fullmatch(value):
        raise SetupError(CONTROL_FAILED)
    return value


async def acquire(client):
    """Wait for a turn on the shared site. No paid session exists while this waits."""
    say(RESERVING)
    started, said = clock(), -1
    while (reply := await call(client, "acquire")).status_code in BUSY:
        waited = clock() - started
        if waited >= HOSTED_WAIT:
            raise SetupError(STAYED_BUSY)
        if (minute := int(waited // MINUTE_SECONDS)) > said:
            said = minute
            say(STILL_WAITING.format(minute) if minute else WAITING)
        await asyncio.sleep(BUSY_POLL)
    return token(answer(reply, HTTPStatus.CREATED), "secret")


async def granted(client, secret):
    """The browser key arrives only once a new site is up, and only for the image this checkout pins."""
    while not (data := answer(await call(client, "status", secret), HTTPStatus.OK)).get("ready"):
        await asyncio.sleep(POLL_INTERVAL)
    access = HostedAccess(token(data, "key"))
    if data.get("image") != ARENA_DIGEST:
        raise SetupError(IMAGE_DIFFERS)
    return access


async def release(client, secret):
    """Free the site for the next runner. A failure here must not hide the attempt's own result."""
    try:
        async with asyncio.timeout(RELEASE_TIMEOUT):
            done = (await call(client, "release", secret)).status_code == HTTPStatus.NO_CONTENT
    except (TimeoutError, SetupError):
        done = False
    say(RELEASED if done else RELEASE_FAILED)


async def dashboard(client, access):
    """Validate same-origin redirects and dashboard markup without following external links."""
    url = httpx.URL(HOSTED_ORIGIN + "/admin")
    for _ in range(MAX_REDIRECTS):
        response = await client.get(url, headers={"cookie": cookie_header(client, access)}, follow_redirects=False)
        if not response.has_redirect_location:
            return response.status_code == HTTPStatus.OK and any(mark in response.text for mark in DASHBOARD_MARKERS)
        url = url.join(response.headers["location"])
        if not str(url).startswith(HOSTED_ORIGIN + "/admin"):
            raise SetupError("Hosted login left the expected site. No browser started.")
    raise SetupError("Hosted login redirect limit exceeded. No browser started.")


def cookie_header(client, access):
    """Carry Magento's login session alongside the short-lived gateway credential."""
    return "; ".join([f"{COOKIE}={access.key}", *(f"{c.name}={c.value}" for c in client.cookies.jar if c.name != COOKIE)])


async def warm(client, access):
    """A fresh Magento can take longer than one request allows to render its first page.

    That is the site still starting, not a failure: the caller's reset budget decides when to give up.
    """
    client.cookies.clear()
    try:
        return await dashboard(client, access)
    except httpx.TimeoutException:
        return False


async def ready(access):
    """A fresh cookie jar prevents preflight state from leaking into a provider session."""
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT, trust_env=False) as client:
        if (await client.get(HOSTED_ORIGIN + "/admin")).status_code not in DENIED:
            raise SetupError("Hosted WebArena anonymous access check failed. No browser started.")
        while not await warm(client, access):
            await asyncio.sleep(POLL_INTERVAL)


@asynccontextmanager
async def hosted_site():
    """Hold the lease until after provider cleanup. The wait, the reset and the login precede paid provisioning."""
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT, trust_env=False) as client:
        secret = await acquire(client)
        try:
            try:
                async with asyncio.timeout(RESET_TIMEOUT):
                    access = await granted(client, secret)
                    await ready(access)
            except (TimeoutError, httpx.HTTPError):
                raise SetupError(NOT_READY) from None
            say(READY)
            yield access
        finally:
            await release(client, secret)
