"""Public marginal list prices in USD. No subscription, free credit or invoice assumptions."""

from decimal import Decimal

from constants import HOUR_MS, MILLION, MINUTE_MS, RATE_DATE, SECOND_MS, USD_PRECISION

# Anchor charges for creating a browser, on top of its hourly rate.
ANCHOR_SESSION_USD = "0.01"
# Hosts that bill bandwidth per GB when run without their proxy. The runner cannot see it, so their totals stay partial.
METERED_EGRESS = {"browser-use": "0.20", "anchor": "0.20"}
# provider: plan, USD per hour, billing quantum in ms, official rate card
HOSTS = {
    "oya": ("Developer overage, linear estimate", "0.10", 1, "oyabrowser.com/pricing"),
    "browser-use": ("Cloud, one minute minimum", "0.06", MINUTE_MS, "browser-use.com/pricing"),
    "browserbase": ("Developer overage", "0.12", 1, "www.browserbase.com/pricing"),
    "steel": ("Launch", "0.10", SECOND_MS, "steel.dev/pricing"),
    "kernel": ("Headful 8 GB, active CDP", "0.48000096", SECOND_MS, "www.kernel.sh/pricing"),
    # Read a day after RATE_DATE, so the label carries its own date into the rate line and the hashed plan.
    "anchor": (f"Usage, ${ANCHOR_SESSION_USD} per session, read 2026-12-14", "0.05", MINUTE_MS, "docs.anchorbrowser.io/pricing"),
}
MODEL = "gemini-3.6-flash"
MODEL_RATES = {"input": "0.75", "cached": "0.075", "output": "3.75"}
COMPONENTS = ("hosting", "model", "feature", "egress", "total")


def rates(providers):
    """Record the published units in the hashed plan so pricing changes require a new revision."""
    hosts = {}
    for name in providers:
        plan, hourly, quantum, source = HOSTS[name]
        hosts[name] = dict(plan=plan, usd_per_hour=hourly, ceil_ms=quantum, source="https://" + source)
    return dict(
        as_of=RATE_DATE,
        hosting=hosts,
        model=MODEL,
        standard_usd_per_million=MODEL_RATES,
        model_source="https://ai.google.dev/gemini-api/docs/pricing",
        valid_through="2026-12-31",
        kernel_usd_per_gb_second="0.0000166667",
        anchor_usd_per_session=ANCHOR_SESSION_USD,
        browser_use_egress_usd_per_gb=METERED_EGRESS["browser-use"],
        anchor_egress_usd_per_gb=METERED_EGRESS["anchor"],
        basis="Estimated before credits and subscriptions",
    )


def _money(amount):
    return float(round(amount, USD_PRECISION)) if amount is not None else None


def _model(row, day):
    if row.get("calls") == 0:
        return Decimal(0)
    if not row["usage_complete"] or row.get("model_version") != MODEL or day > "2026-12-31":
        return None
    cached = row.get("cached", 0)
    counts = dict(input=row["input"] - cached, cached=cached, output=row["output"])
    if any(type(value) is not int or value < 0 for value in counts.values()):
        raise ValueError("Invalid usage")
    return sum(Decimal(rate) * counts[k] for k, rate in MODEL_RATES.items()) / MILLION


def charge(row, day):
    """Price the browser lifetime including login and release, excluding fixture and grading."""
    name = row["provider"]
    elapsed = row.get("active_ms" if name == "kernel" else "cloud_ms")
    _, hourly, quantum, _ = HOSTS[name]
    bill_ms = hosting = None
    if elapsed and not row["cleanup_failed"]:
        bill_ms = ((elapsed + quantum - 1) // quantum) * quantum
        hosting = Decimal(hourly) * bill_ms / HOUR_MS
        if name == "anchor":
            # Only a session that ran and was released is priced, so the fee is never imputed on a lost one.
            hosting += Decimal(ANCHOR_SESSION_USD)
    model = _model(row, day)
    # Deterministic playbacks have no agent step or hosted inference. Egress is a separate meter.
    feature = 0
    egress = None if name in METERED_EGRESS else 0
    parts = [hosting, model, feature, egress]
    subtotal = sum(x for x in parts if x is not None) if hosting is not None or model is not None else None
    return dict(
        bill_ms=bill_ms,
        hosting=_money(hosting),
        model=_money(model),
        feature=feature,
        egress=egress,
        subtotal=_money(subtotal),
        total=_money(subtotal) if None not in parts else None,
    )


def totals(rows, divisor=1):
    """Never treat a missing cost or a zero success count as a zero price."""

    def amount(key):
        values = [row["usd"][key] for row in rows]
        if divisor and values and None not in values:
            return _money(sum(Decimal(str(v)) for v in values) / divisor)
        return None

    return {key: amount(key) for key in (*COMPONENTS, "subtotal")}
