"""Fixed settings shared across all participants and recorded in experiment manifests."""

import re

from pathlib import Path

ROOT = Path(__file__).resolve().parent
VIEWPORT = {"width": 1280, "height": 900}
MINUTE_SECONDS = 60
TIMEOUT = 120
STARTUP_TIMEOUT = 90
RELEASE_TIMEOUT = 20
RESET_TIMEOUT = 180
# One attempt's whole budget. infra/webarena/control.mjs grants exactly this long, so a killed runner frees the site.
LEASE_SECONDS = RESET_TIMEOUT + STARTUP_TIMEOUT + TIMEOUT + RELEASE_TIMEOUT
# How long a runner queues for the shared site before giving up, and how often it asks again.
HOSTED_WAIT = 30 * MINUTE_SECONDS
BUSY_POLL = 10
# The gateway marks its own refusals with this header. Magento cannot set it.
DENIAL_HEADER = "x-bw-trial"
SETTLE_SECONDS = 0.5
MAX_FIELD = 500
REQUEST_TIMEOUT = 30
ACTION_MS = 10_000
MAX_CALLS = 30
MAX_CHARS = 32_000
MAX_OUTPUT = 2048
MAX_ROUNDS = 100
ROUNDS = 5
SEED = 42
MS = 1000
MODEL_DEFAULT = "gemini-3.5-flash"
GOOGLE = "https://generativelanguage.googleapis.com/v1beta/models/"
EXTERNAL = ("WEBARENA_URL", "WEBARENA_ADMIN_LOGIN", "WEBARENA_IMAGE")
RESET_FIELDS = ("WEBARENA_RESET_URL", "WEBARENA_RESET_TOKEN")
ARENA_ORIGIN = "http://webarena.test"
ARENA_DIGEST = "sha256:d0531dd27ed98d0c459ff9e88118bf2ed8b660b0ed99c38837db46c065a5be13"
ARENA_IMAGE = "am1n3e/webarena-verified-shopping_admin@" + ARENA_DIGEST
# Public synthetic fixture defaults from WebArena Verified shopping_admin/conftest.py.
ARENA_LOGIN = "admin:admin1234"
ARENA_AUTH = "X-M2-Admin-Auto-Login"
PULL_TIMEOUT = 1800
DOCKER_TIMEOUT = 30
POLL_INTERVAL = 2
MAX_REDIRECTS = 8
DASHBOARD_MARKERS = ("menu-magento-reports-report", "menu-magento-backend-dashboard")
KEYS = {
    "oya": ("OYA_API_KEY",),
    "browser-use": ("BROWSER_USE_API_KEY",),
    "browserbase": ("BROWSERBASE_API_KEY", "BROWSERBASE_PROJECT_ID"),
    "steel": ("STEEL_API_KEY",),
    "kernel": ("KERNEL_API_KEY",),
    "anchor": ("ANCHORBROWSER_API_KEY",),
}

# Report limits accommodate the full allowed schedule and 30 action hashes per trial.
MAX_PLAN_BYTES = 8 * 1024 * 1024
MAX_SUMMARY_BYTES = 16 * 1024 * 1024
MAX_ATTEMPT_BYTES = 16 * 1024
MIN_PROVIDERS = 2

# Direct browser traffic is allowed only at the hostname owned by the isolated tunnel.
DEFAULT_TIMEZONE = "UTC"
PACIFIC_TIMEZONE = "America/Los_Angeles"
HOSTED_ORIGIN = "https://webarena.oyabrowser.com"
# Oya's API. OYA_ORIGIN in .env points the Oya adapter at another deployment of the same server (dev, or a local
# Docker build) to measure a change before it ships. Anything but this default is never a publishable result:
# a local server borrows its one connected browser instead of starting a fresh cloud one per trial.
OYA_PROD_ORIGIN = "https://oyabrowser.com"


def oya_origin(env):
    """The Oya API this run calls: the OYA_ORIGIN setting, else production."""
    return (env.get("OYA_ORIGIN") or OYA_PROD_ORIGIN).rstrip("/")

# Mixed retrieval workload, with a no-navigation control.
EXPANDED = (41, 344, 345, 209)
ARMS = ("first", "fresh", "optimized")
# The native study: the vendor's own generator runs once, then its own replay runs on a fresh session.
NATIVE_ARMS = ("generate", "replay")
# Size of the published December native sample. Smaller diagnostic runs cannot fill a leaderboard row.
NATIVE_SAMPLE_SIZE = 20
# A separate, opted-in task-generation pilot. Conversion runs after the first browser closes.
ANCHOR_PILOT_TASK = 344
ANCHOR_GENERATION_TIMEOUT = 300
ANCHOR_API = "https://api.anchorbrowser.io"
ANCHOR_PILOT_METHOD = "Perform Web Task + Automation Tasks"
ANCHOR_DEMO_METHOD = "Perform Web Task + Demonstrations API"
ANCHOR_CONNECTION = "wss://connect.anchorbrowser.io"
# A first-run agent can be measured even when it has no auditable replay.
NATIVE_MECHANISMS = {
    "oya": "generated Playwright",
    "browser-use": "workflow definition",
    "browserbase": "action cache",
    "anchor": "Perform Web Task",
}
NATIVE_FIRST_ONLY = {
    "anchor": "Perform Web Task does not save a replay artifact. Task run status does not report model calls.",
}
# Why a host has no replay arm, from the vendor docs read on NATIVE_DOCS_READ.
NATIVE_NOT_OFFERED = {
    "steel": "Exports an agent trace only",
    "kernel": "Runs customer-supplied Playwright",
}
NATIVE_DOCS_READ = "2026-12-13"
# The longest failure reason shown on one console line.
REASON_CHARS = 120
# No-op calls sampled per attempt in the same-script study; the median is the command round trip.
ROUNDTRIP_SAMPLES = 20
# A refusal names at most this many tasks; --all would otherwise list 85.
SHOWN_TASKS = 5
# An operator's own label for where the runner sits; printed, never verified.
RUNNER_REGION = re.compile(r"[a-z0-9-]{2,32}")
MECHANISMS = {
    "oya": "Oya classic playbook · guarded performance replay",
    "browser-use": "workflow-use deterministic controller",
    "browserbase": "Stagehand v3 local ActCache (runner seeded)",
    "steel": "Shared Playwright CDP script (native cache unverified)",
    "kernel": "Kernel in-VM Playwright script (native cache unverified)",
    "anchor": "Shared Playwright CDP script (native cache unverified)",
}
WORKFLOW_REV = "8b72e5e328a9b752212261434dcb065db7ca80ec"
WORKFLOW_PY = ROOT / ".workflow-use/workflows/.venv/bin/python"
STAGEHAND = "3.7.5"
SECOND_MS = MS
MINUTE_MS = MINUTE_SECONDS * MS
HOUR_MS = MINUTE_MS * MINUTE_SECONDS
MILLION = 1_000_000
USD_PRECISION = 9
RATE_DATE = "2026-12-13"

# Magento paints the links first, then RequireJS consumes the menu's initialization data.
MENU_READY = "nav.admin__menu:not([data-mage-init])"
