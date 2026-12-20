"""Reset a dedicated WebArena fixture without giving remote browsers control-plane access."""

import asyncio
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from constants import ARENA_DIGEST, EXTERNAL, HOSTED_ORIGIN, RESET_FIELDS, RESET_TIMEOUT


def external_fields(env):
    """Blank legacy settings select Docker. Partial custom settings never fall back to it."""
    if env.get("WEBARENA_URL", "").rstrip("/") == HOSTED_ORIGIN or env.get("WEBARENA_MODE"):
        return ("WEBARENA_MODE", "WEBARENA_URL", "WEBARENA_IMAGE")
    reset = any(env.get(key) for key in RESET_FIELDS)
    if reset:
        return EXTERNAL + RESET_FIELDS
    return EXTERNAL if any(env.get(key) for key in EXTERNAL) else ()


def fixture_mode(env):
    """An immutable dataset can be shared. Mutable deployments need a private restore hook."""
    fields = external_fields(env)
    if not fields:
        return "docker"
    if any(not env.get(k) for k in fields):
        return "incomplete"
    if env.get("WEBARENA_MODE"):
        if (env["WEBARENA_MODE"] != "hosted" or env["WEBARENA_URL"] != HOSTED_ORIGIN
                or env["WEBARENA_IMAGE"] != ARENA_DIGEST or any(env.get(k) for k in (*RESET_FIELDS, "WEBARENA_ADMIN_LOGIN"))):
            raise ValueError("Hosted WebArena requires the pinned origin and fixture image")
        return "hosted"
    reset = env.get("WEBARENA_RESET_URL")
    token = env.get("WEBARENA_RESET_TOKEN")
    if not reset and not token:
        return "operator_immutable"
    target = urlsplit(reset or "")
    if (
        not token
        or target.scheme != "https"
        or not target.hostname
        or target.username is not None
        or target.query
        or target.fragment
        or target.hostname == urlsplit(env["WEBARENA_URL"]).hostname
    ):
        raise ValueError("Use a separate authenticated HTTPS restore endpoint")
    return "restore"


async def restore(http, env):
    """Only start the paid session after the operator's service confirms a clean image."""
    if fixture_mode(env) == "operator_immutable":
        return
    if fixture_mode(env) != "restore":
        raise ValueError("Incomplete external fixture")
    async with asyncio.timeout(RESET_TIMEOUT):
        response = await http.post(
            env["WEBARENA_RESET_URL"],
            timeout=RESET_TIMEOUT,
            headers={"Authorization": "Bearer " + env["WEBARENA_RESET_TOKEN"]},
            json={"image": env["WEBARENA_IMAGE"]},
        )
        response.raise_for_status()
        status = response.json()
        if status.get("ready") is not True or status.get("image") != env["WEBARENA_IMAGE"]:
            raise ValueError("Fixture restoration did not confirm the configured image")


@asynccontextmanager
async def trial_site(http, env, record):
    """Keep the owned fixture alive through session release. Never manage an external site."""
    mode = fixture_mode(env)
    if mode == "hosted":
        from hosted import hosted_site

        async with hosted_site() as access:
            yield access
    elif mode == "docker":
        from docker_site import fresh_site

        async with fresh_site(record) as relay:
            yield relay
    else:
        await restore(http, env)
        yield None
