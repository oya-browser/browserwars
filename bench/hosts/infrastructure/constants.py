"""Fixed protocol limits make plans comparable and prevent unbounded cloud work."""

from constants import MINUTE_SECONDS

ORIGIN = "https://browserwars.test/"
CAP = 2
PROFILE_SESSIONS = 2
SAVE_SECONDS = 10
IDLE_SECONDS = MINUTE_SECONDS
KIB = 1024
FILE_BYTES = 64 * KIB
BYTE_VALUES = 256
PAYLOAD = bytes(range(BYTE_VALUES)) * (FILE_BYTES // BYTE_VALUES)
STUDIES = {
    "compatibility": {"checks": ["form", "frame", "shadow"]},
    "persistence": {"save_seconds": SAVE_SECONDS, "sessions": PROFILE_SESSIONS},
    "transfer": {"bytes": FILE_BYTES},
    "idle": {"idle_seconds": IDLE_SECONDS},
    "concurrency": {"sessions": CAP},
}
