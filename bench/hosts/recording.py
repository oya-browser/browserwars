"""Keep only successful control interactions in memory. Answers and session URLs never enter an artifact."""

import json
import re
from time import perf_counter

from agent import AbortStudy, generate, observe, solve
from constants import MAX_FIELD, MS
from workload import digest

FACTS = """el => ({
 tag: el.tagName.toLowerCase(), domId: el.id, name: el.getAttribute('name'),
 ariaLabel: el.getAttribute('aria-label'), placeholder: el.getAttribute('placeholder'),
 parentId: el.parentElement?.id, parentUi: el.parentElement?.getAttribute('data-ui-id'),
 text: (el.textContent || '').trim(), type: el.tagName === 'A' ? 'link' : el.type
})"""
SAFE_ID = re.compile(r"[a-zA-Z_][\w-]*")
SECRET = re.compile(r"/key/|://|[a-zA-Z0-9_-]{32,}|[{}]")


def _selector(facts):
    tag = facts["tag"]
    if not re.fullmatch("[a-z]+", tag):
        return None
    if tag == "a":
        for field, attr in (("parentId", "id"), ("parentUi", "data-ui-id")):
            value = facts.get(field, "")
            if SAFE_ID.fullmatch(value):
                return f"//*[@{attr}='{value}']/{tag}"
    for field in ("domId", "name"):
        if SAFE_ID.fullmatch(facts.get(field, "")):
            attr = "id" if field == "domId" else field
            return f"//{tag}[@{attr}='{facts[field]}']"
    text = " ".join(facts.get("text", "").split())
    if text and "'" not in text:
        return f"//{tag}[normalize-space(.)='{text}']"


class Capture:
    """Refuse ambiguous, dynamic or secret-bearing recordings without losing first-run scores."""

    def __init__(self):
        self.steps = []

    async def inspect(self, element, choice, value):
        """Resolve an independent unique handle before the action can navigate away."""
        facts = {k: v for k, v in (await element.evaluate(FACTS)).items() if v}
        name = choice["name"]
        # Magento's long static menu IDs identify the parent, never the session.
        parent = {key: facts.pop(key, "") for key in ("parentId", "parentUi")}
        if any(len(x) > MAX_FIELD or SECRET.search(x) for x in (*facts.values(), name, value)):
            return None
        parents = {k: v for k, v in parent.items() if v.startswith(("menu-", "menu_item_"))}
        xpath = _selector({**facts, **parents})
        if not xpath or not await element.evaluate(
            """(el, x) => {const r = document.evaluate(x,document,null,7,null);
               return r.snapshotLength === 1 && r.snapshotItem(0) === el}""",
            xpath,
        ):
            return None
        # Reuse the same independently verified parent handle for the native SDK.
        if facts["tag"] == "a":
            for k, v in parents.items():
                if SAFE_ID.fullmatch(v) and not SECRET.search(v) and len(v) <= MAX_FIELD:
                    if xpath == _selector({**facts, k: v}) and xpath.startswith("//*[@"):
                        facts[k] = v
                        break
        return dict(
            action=choice["action"], el=facts, xpath=xpath, value=value, name=name, role=choice["role"]
        )


async def extract(page, http, env, model, prompt, row):
    """Re-read the live page in a new Gemini conversation, even when navigation used no model."""
    started = perf_counter()
    inputs, outputs = row["input"], row["output"]
    snapshot = await observe(page, env.get("WEBARENA_URL"))
    text = prompt + "\nAnswer from this current page only. No actions.\nPage:\n" + snapshot
    reply = await generate(http, env, model, [{"role": "user", "parts": [{"text": text}]}], row)
    row["steps"].append({"observation": digest(snapshot), "reply": digest(reply)})
    row["extraction_ms"] = round((perf_counter() - started) * MS)
    if row["usage_complete"]:
        row.update(extraction_input=row["input"] - inputs, extraction_output=row["output"] - outputs)
    try:
        answer = json.loads(reply)
    except ValueError:
        answer = None
    if not isinstance(answer, dict) or answer.get("task_type") != "RETRIEVE":
        raise AbortStudy("extraction_failed")
    return answer


def strategy(capture, replay):
    """Reserve the final model call for the identical extraction policy on every arm."""

    async def drive(page, http, env, model, prompt, row, first, endpoint):
        if row["arm"] == "optimized":
            await replay(page, endpoint, row)
        else:
            nav = prompt.split("Final answer:")[0] + 'When the answer is visible return {"action":"ready"}.'
            ready = await solve(page, http, env, model, nav, row, first, capture, navigate=True)
            if not ready:
                return None
        return await extract(page, http, env, model, prompt, row)

    return drive
