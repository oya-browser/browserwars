"""One private directory per invocation. A pending provider is never silently run twice."""

import json
from datetime import UTC, datetime

PRIVATE = 0o700


class Evidence:
    """Atomically checkpoint before starting the next provider so an interruption is visible."""

    def __init__(self, root):
        self.directory = root / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ-infra")
        self.directory.mkdir(mode=PRIVATE, parents=True)

    def write(self, name, data):
        """Publish only a fully serialized snapshot, preserving the last checkpoint on failure."""
        scratch = self.directory / "snapshot.tmp"
        scratch.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n")
        scratch.replace(self.directory / (name + ".json"))
