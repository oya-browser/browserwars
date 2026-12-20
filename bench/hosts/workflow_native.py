"""Browser Use's own workflow generator and runner on the prepared remote page, with the benchmark's Gemini model."""

import asyncio
import functools
import json
import os
import sys
from pathlib import Path

USAGE = dict(calls=0, input=0, output=0)


def _counted(base):
    """The vendor's Gemini client, counting each call and its tokens as it goes."""

    class Counted(base):
        async def ainvoke(self, *args, **kwargs):
            reply = await super().ainvoke(*args, **kwargs)
            usage = getattr(reply, "usage", None)
            USAGE["calls"] += 1
            USAGE["input"] += getattr(usage, "prompt_tokens", 0) or 0
            USAGE["output"] += getattr(usage, "completion_tokens", 0) or 0
            return reply

    return Counted


class NoModel:
    """Stands in for the model during replay. A replay that reaches it is not deterministic."""

    model = model_name = name = "none"
    provider = "none"

    async def ainvoke(self, *args, **kwargs):
        USAGE["calls"] += 1
        raise RuntimeError("model call during replay")


async def _generate(data, healing, browser):
    from browser_use.llm.google import ChatGoogle

    healing.Browser = browser
    llm = _counted(ChatGoogle)(model=data["model"], api_key=data["key"])
    service = healing.HealingService(llm=llm, use_deterministic_conversion=True)
    made = await service.generate_workflow_from_prompt(prompt=data["task"], agent_llm=llm, extraction_llm=llm)
    Path(data["dir"], "workflow.json").write_text(made.model_dump_json())
    return len(made.steps)


async def _focus(session, url):
    """A saved workflow has no opening navigation: it must start on the prepared, signed-in page, not a blank tab."""
    from browser_use.browser.events import SwitchTabEvent

    await session.start()
    (tab,) = [t for t in await session.get_tabs() if t.url == url]
    await session.event_bus.dispatch(SwitchTabEvent(target_id=tab.target_id))


async def _replay(data, browser):
    from workflow_use import WorkflowDefinitionSchema
    from workflow_use.workflow.service import Workflow

    schema = WorkflowDefinitionSchema.model_validate_json(Path(data["dir"], "workflow.json").read_text())
    steps = list(schema.steps)
    # The shared Gemini extraction reads the answer on every arm, so the vendor's closing read steps are left out.
    while steps and steps[-1].type.startswith("extract"):
        steps.pop()
    object.__setattr__(schema, "steps", steps)
    stub = NoModel()
    session = browser()
    await _focus(session, data["url"])
    flow = Workflow(schema, stub, browser=session, page_extraction_llm=stub, fallback_to_agent=False,
                    step_wait_time=data["delay"])
    await flow.run(close_browser_at_end=False)
    return len(steps)


async def _run(data):
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    import workflow_use.healing.service as healing

    browser = functools.partial(healing.Browser, cdp_url=data["cdp"], headers=data["headers"], keep_alive=True)
    if data["mode"] == "generate":
        steps = await _generate(data, healing, browser)
    else:
        steps = await _replay(data, browser)
    return dict(USAGE, steps=steps)


if __name__ == "__main__":
    code, counted = 0, dict(USAGE)
    stdout, sys.stdout = sys.stdout, sys.stderr  # the vendor's own logging must not reach the parent's parser
    try:
        counted = asyncio.run(_run(json.load(sys.stdin)))
    except Exception:
        if os.environ.get("BW_DEBUG"):  # a developer's terminal only; the parent discards stderr otherwise
            import traceback

            traceback.print_exc()
        code, counted = 1, dict(USAGE)
    print(json.dumps(counted), file=stdout, flush=True)
    os._exit(code)
