"""Keep operator secrets out of process-wide environment variables and exported plans."""

from dotenv import dotenv_values

from constants import ROOT


def read_settings(path=ROOT / ".env"):
    """Read exactly one dotenv file, preserving literal dollar signs in keys."""
    values = dotenv_values(path, interpolate=False)
    return {k: v for k, v in values.items() if v and v.strip()}
