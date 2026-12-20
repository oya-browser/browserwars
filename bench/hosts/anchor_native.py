"""Run Anchor's first-party agent on the benchmark page. A one-off task supplies no replay artifact."""

import anchorbrowser

from agent import AbortStudy
from constants import MAX_CALLS, TIMEOUT

# Google routes 3.5 Flash requests to 3.6 Flash (Gemini API release notes, 2026-10-08).
ROUTED = {"gemini-3.5-flash": "gemini-3.6-flash"}


def _details(data):
    """The SDK may wrap the agent outcome inside a result object. Never keep its answer or actions."""
    if data is None:
        raise AbortStudy("anchor_response")
    # The pinned SDK types result as text. A serializer warning for a structured result
    # includes part of the provider's private response, even with SDK logging disabled.
    fields = data.model_dump(warnings=False)
    result = fields.get("result")
    if isinstance(result, dict) and "agents" in result:
        return result
    return fields


def _model(agents, requested):
    """Only retain a known model ID after checking every participating agent."""
    if not isinstance(agents, list) or not agents:
        raise AbortStudy("anchor_no_agents")
    models = set()
    for agent in agents:
        if not isinstance(agent, dict) or agent.get("provider") not in ("gemini", "google"):
            raise AbortStudy("anchor_provider")
        model = agent.get("model")
        if not model or model not in (requested, ROUTED.get(requested)):
            raise AbortStudy("anchor_model")
        models.add(model)
    if len(models) != 1:
        raise AbortStudy("anchor_model")
    return models.pop()


def _outcome(data, session_id, requested):
    """A task must finish in our session. The official grader alone decides whether it passed."""
    result = _details(data)
    if result.get("sessionId", result.get("session_id")) != session_id:
        raise AbortStudy("anchor_session")
    model = _model(result.get("agents"), requested)
    status = result.get("status")
    if status not in ("success", "partial", "error"):
        raise AbortStudy("anchor_status")
    return model, status


def bind_task(client, session_id):
    """Bind the provider's owned session in memory. Never forward a Google key or a fixture URL."""
    async def perform(prompt, model):
        try:
            response = await client.tools.perform_web_task(
                session_id=session_id, prompt=prompt, provider="gemini", model=model,
                human_intervention=False, max_steps=MAX_CALLS, async_=False, timeout=TIMEOUT,
                extra_body={"use_action_index_tools": False},
            )
        except anchorbrowser.APIStatusError as error:
            raise AbortStudy(f"anchor_http_{error.status_code}") from None
        except anchorbrowser.APIError:
            raise AbortStudy("anchor_request") from None
        return _outcome(response.data, session_id, model)
    return perform


def _pages(page):
    return [tab for context in page.context.browser.contexts for tab in context.pages]


def verify_target(page):
    """A provider opening a different tab makes the shared answer extraction unreliable."""
    if _pages(page) != [page]:
        raise AbortStudy("anchor_page")


async def target(page):
    """Only the prepared tab may be targeted in this new, dedicated benchmark session."""
    await page.bring_to_front()
    for tab in _pages(page):
        if tab != page and tab.url == "about:blank":
            await tab.close()
    verify_target(page)


async def navigate(page, endpoint, row, prompt, model):
    """Keep metadata only from the agent that ran in the prepared session."""
    await target(page)
    version, status = await endpoint.anchor_task(prompt, model)
    verify_target(page)
    row.update(agent_model=version, agent_status=status)
    if status != "success":
        raise AbortStudy("generation_failed")
