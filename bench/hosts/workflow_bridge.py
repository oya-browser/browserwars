"""Run Browser Use's deterministic workflow actions on the already prepared remote Playwright page."""

import asyncio
import json
import os
import sys
from types import SimpleNamespace


async def _execute(page, schema, delay):
    from workflow_use.controller.service import WorkflowController

    async def current():
        return page

    controller = WorkflowController()
    browser = SimpleNamespace(get_current_page=current)
    # The parent runs the terminal extraction under the common Gemini budget.
    if schema.steps[-1].type != "extract":
        raise ValueError
    for step in schema.steps[:-1]:
        action = controller.registry.registry.actions[step.type]
        params = action.param_model.model_validate(step.model_dump())
        result = await action.function(params=params, browser_session=browser)
        if result.error:
            raise RuntimeError
        await asyncio.sleep(delay)


async def _run(data):
    os.environ["PYTHON_DOTENV_DISABLED"] = "1"
    from playwright.async_api import async_playwright
    from workflow_use import WorkflowDefinitionSchema

    schema = WorkflowDefinitionSchema.model_validate(data["artifact"])
    if "cdp" not in data:
        return
    async with async_playwright() as pw:
        browser = await pw.chromium.connect_over_cdp(data["cdp"], headers=data["headers"])
        try:
            (page,) = [p for c in browser.contexts for p in c.pages if p.url == data["url"]]
            await _execute(page, schema, data["delay"])
        finally:
            await browser.close()


if __name__ == "__main__":
    try:
        asyncio.run(_run(json.load(sys.stdin)))
    except Exception:
        sys.exit(1)
