"""An ephemeral profile outlives both test sessions and owns only resources created in this attempt."""

import asyncio
from dataclasses import dataclass, field
from contextlib import AsyncExitStack
from uuid import uuid4
from functools import partial

from constants import RELEASE_TIMEOUT
from providers import delete_anchor


@dataclass
class Profile:
    """Hold SDK clients until after profile deletion. No user-supplied profile IDs are accepted."""

    stack: AsyncExitStack
    record: dict
    name: str = field(default_factory=lambda: "bw-" + uuid4().hex)
    key: str | None = None
    anchor: tuple | None = None

    def own(self, key, delete):
        """Register deletion as soon as the SDK confirms creation, before session startup can fail."""
        if self.key or not key:
            self.record["cleanup_failed"] = True
            raise ValueError("Unconfirmed profile")
        self.key = str(key)
        self.stack.push_async_callback(self._delete, delete)

    async def _delete(self, delete):
        try:
            async with asyncio.timeout(RELEASE_TIMEOUT):
                await delete(self.key)
        except Exception:
            self.record["cleanup_failed"] = True

    async def options(self, provider, client, project=None):
        """Bind both sessions to the same private identity through the pinned SDK options."""
        return await getattr(self, "_" + provider.replace("-", "_"))(client, project)

    async def _oya(self, client, project):
        if not self.key:
            data = await client.personas.create(name=self.name, proxy={"direct": True})
            self.own(data.get("id"), client.personas.remove)
        return self.key

    async def _browser_use(self, client, project):
        if not self.key:
            profile = await client.profiles.create(name=self.name)
            self.own(profile.id, client.profiles.delete)
        return {"profile_id": self.key}

    async def _browserbase(self, client, project):
        if not self.key:
            context = await client.contexts.create(project_id=project)
            self.own(context.id, client.contexts.delete)
        return {"context": {"id": self.key, "persist": True}}

    async def _kernel(self, client, project):
        if not self.key:
            profile = await client.profiles.create(name=self.name)
            self.own(profile.id, client.profiles.delete)
        return {"profile": {"id": self.key, "save_changes": True}}

    async def _steel(self, client, project):
        return {"profile_id": self.key} if self.key else {"persist_profile": True}

    async def _anchor(self, client, project):
        return {"profile": {"name": self.key, "persist": False}} if self.key else {}

    async def capture(self, provider, client, session):
        """Steel reports a new profile on creation. Anchor snapshots the running session on release."""
        if self.key:
            return
        if provider == "steel":
            self.own(session.profile_id, client.profiles.delete)
        elif provider == "anchor":
            try:
                result = await client.profiles.create_profile(name=self.name, source="session", session_id=session.id)
            except BaseException:
                self.record["cleanup_failed"] = True
                raise
            if not result.data or result.data.status not in {"ok", "success", "created"}:
                self.record["cleanup_failed"] = True
                raise ValueError("Unconfirmed profile")
            self.own(self.name, partial(delete_anchor, client.profiles.delete_profile))
