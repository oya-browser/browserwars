// Each unmeasured study describes the fixed protocol without inventing an observation.
import type { Plan } from "./types";

const plan = (id: string, label: string, intro: string, ...checks: string[]): Plan =>
  ({ id, label, title: label, intro, checks, group: "Browser infrastructure", status: "Not run" });

export const plans = [
  plan("compatibility", "Controlled compatibility", "Can a browser run common interactions on the same test page?",
    "Fill a form and verify the submitted value.", "Check a nested frame and a shadow DOM control.",
    "Record a separate result for each check. The runner serves the page locally and contacts no third-party sites."),
  plan("persistence", "Session persistence", "What survives when the host releases a browser and reopens its profile?",
    "Write and verify a cookie and a local storage value in a fresh profile.", "Release the browser and reopen that profile after 10 seconds.",
    "Report each value independently. Remove the test profile after the run."),
  plan("transfer", "File transfer", "Can a browser receive and return the same file intact?",
    "Send a fixed 64 KiB file to the test page.", "Read the bytes back through the browser connection.",
    "Check both digests and record the time in each direction."),
  plan("idle", "Idle resume", "How quickly does a session respond after a minute without commands?",
    "Confirm the browser is ready.", "Wait 60 seconds with the connection open.",
    "Send one command and record whether it succeeded and how long it took."),
  plan("concurrency", "Concurrency", "Can the host start two sessions at the same time?",
    "Record the account plan for each host.", "Start two sessions together and hold them open until both attempts finish.",
    "Report how many became ready out of two. Show time to readiness only if both succeeded."),
];
