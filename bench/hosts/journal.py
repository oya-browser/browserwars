"""Persist paid evidence before any subsequent session or remote artifact operation can fail."""

import json

from costs import charge
from workload import digest


class Journal:
    """Keep a bounded recovery file until the completed block reaches the append-only trial log."""

    def __init__(self, directory, plan):
        self.directory = directory
        self.plan = plan
        self.pending = directory / "pending.json"

    def _price(self, record):
        result = dict(record, plan_hash=self.plan["plan_hash"])
        if not result.get("skipped"):
            result["usd"] = charge(result, self.plan["day"])
        return dict(result, trace_hash=digest(result))

    def checkpoint(self, group, finalized=False):
        """Leave recoverable spend after interruption, including cleanup uncertainty."""
        if not group:
            return
        data = dict(finalized=finalized, attempts=[self._price(record) for record in group])
        scratch = self.pending.with_suffix(".tmp")
        scratch.write_text(json.dumps(data))
        scratch.replace(self.pending)

    def commit(self, group):
        """Publish final cleanup status once. The pending file never contributes to report totals."""
        completed = [self._price(record) for record in group]
        with (self.directory / "attempts.jsonl").open("a") as stream:
            for record in completed:
                stream.write(json.dumps(record) + "\n")
        self.pending.unlink(missing_ok=True)
        return completed
