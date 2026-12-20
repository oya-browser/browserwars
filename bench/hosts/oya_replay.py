"""Replay the saved playbook as Playwright on the controller's own page, the way an Oya customer runs it."""

from hashlib import sha256
from time import perf_counter

from agent import AbortStudy
from constants import MS


def _number(data, key):
    value = data.get(key) if isinstance(data, dict) else None
    if type(value) is not int or value < 0:
        raise AbortStudy("unconfirmed_replay")
    return value


async def submit(session, page, name, count, row):
    """Never retry a submitted action. A fallback or a partial run cannot count as reuse."""
    if not page.url:
        raise AbortStudy("tab_mismatch")
    url_hash = sha256(page.url.encode()).hexdigest()
    started = perf_counter()
    try:
        result = await session.play(name, auto_heal=False, page=page, pacing="performance", expected_url_hash=url_hash)
    finally:
        row["replay_request_ms"] = round((perf_counter() - started) * MS)
    if not isinstance(result, dict):
        raise AbortStudy("unconfirmed_replay")
    row["fallback"] = result.get("fellBack") if type(result.get("fellBack")) is bool else None
    if result.get("pacing") != "performance" or row["fallback"] is not False:
        raise AbortStudy("unconfirmed_replay")
    if _number(result, "steps") != count or _number(result, "total") != count:
        raise AbortStudy("unconfirmed_replay")
    row.update(pacing="performance")
