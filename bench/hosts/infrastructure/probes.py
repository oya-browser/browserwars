"""Exercise only the intercepted fixture. Return bounded measurements, never page data."""

import asyncio
import base64
from hashlib import sha256
from time import perf_counter

from constants import ACTION_MS, MS
from .constants import IDLE_SECONDS, ORIGIN, PAYLOAD

HTML = """<!doctype html><meta charset="utf-8">
<form onsubmit="event.preventDefault(); document.querySelector('output').value=this.elements.q.value">
<input name=q><button>Send</button></form><output></output>
<iframe srcdoc="<button onclick='this.textContent=&quot;done&quot;'>Go</button>"></iframe>
<div id="host"></div><input type=file>
<script>
const root = document.querySelector('#host').attachShadow({mode:'open'});
root.innerHTML = '<button>Start</button>';
root.firstChild.onclick = e => e.target.textContent = 'done';
</script>"""
READ = """marker => ({
    cookie: document.cookie.split('; ').includes('bw=' + marker),
    storage: localStorage.getItem('bw') === marker
})"""
WRITE = """marker => {
    document.cookie = 'bw=' + marker + '; Secure; SameSite=Strict; Max-Age=600; Path=/';
    localStorage.setItem('bw', marker);
}"""
HASH = """async input => {
    const bytes = await input.files[0].arrayBuffer();
    const hash = await crypto.subtle.digest('SHA-256', bytes);
    return Array.from(new Uint8Array(hash), x => x.toString(16).padStart(2,'0')).join('');
}"""
RETURN_FILE = """async input => {
    const bytes = new Uint8Array(await input.files[0].arrayBuffer());
    let binary = '';
    for (const byte of bytes) binary += String.fromCharCode(byte);
    return btoa(binary);
}"""


async def _intercept(route):
    if route.request.url == ORIGIN and route.request.method == "GET":
        return await route.fulfill(content_type="text/html", body=HTML)
    await route.abort()


async def fixture(browser):
    """Use the provider's default profile so storage survives only if the provider saves it."""
    context = browser.contexts[0]
    page = await context.new_page()
    page.set_default_timeout(ACTION_MS)
    await page.route("**/*", _intercept)
    await page.goto(ORIGIN)
    if page.url != ORIGIN or not await page.evaluate("document.querySelector('form') !== null"):
        raise ValueError("fixture unavailable")
    return page


async def _form(page):
    await page.locator("[name=q]").fill("fixture")
    await page.locator("form button").click()
    return await page.locator("output").text_content() == "fixture"


async def _click(button):
    await button.click()
    return await button.text_content() == "done"


async def compatibility(page):
    """A failed interaction must not suppress the remaining checks."""
    checks = {
        "form": lambda: _form(page),
        "frame": lambda: _click(page.frame_locator("iframe").locator("button")),
        "shadow": lambda: _click(page.locator("#host button")),
    }
    results = {}
    for key, check in checks.items():
        try:
            results[key] = await check()
        except Exception:
            results[key] = None
    return results


def elapsed(start):
    """Use monotonic durations so clock corrections cannot change the reported order."""
    return round((perf_counter() - start) * MS)


async def transfer(page):
    """Measure both directions over CDP. Compare bytes in memory, without trusting filenames."""
    file = page.locator("input[type=file]")
    expected = sha256(PAYLOAD).hexdigest()
    start = perf_counter()
    await file.set_input_files(dict(name="fixture.bin", mimeType="application/octet-stream", buffer=PAYLOAD))
    upload_ms = elapsed(start)
    intact = await file.evaluate(HASH) == expected
    start = perf_counter()
    received = base64.b64decode(await file.evaluate(RETURN_FILE), validate=True)
    return dict(upload_ms=upload_ms, upload_intact=intact, download_ms=elapsed(start),
                download_intact=sha256(received).hexdigest() == expected)


async def idle(page):
    """Keep CDP attached but send no browser commands during the fixed wait."""
    await asyncio.sleep(IDLE_SECONDS)
    start = perf_counter()
    try:
        alive = await page.evaluate("true") is True
    except Exception:
        alive = False
    return dict(alive=alive, response_ms=elapsed(start) if alive else None)


SINGLE = {"compatibility": compatibility, "transfer": transfer, "idle": idle}
