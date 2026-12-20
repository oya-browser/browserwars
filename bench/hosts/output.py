"""Readable USD estimates alongside the attempt evidence used to calculate them."""

from decimal import Decimal, ROUND_HALF_UP, localcontext

from constants import (
    MS,
    NATIVE_DOCS_READ,
    NATIVE_FIRST_ONLY,
    NATIVE_NOT_OFFERED,
    REASON_CHARS,
    ROUNDTRIP_SAMPLES,
)
from native import paired_attempts


def _show(value):
    return "Unmeasured" if value is None else str(value)


def _price(cost):
    parts = [f"{key}={_show(cost[key])}" for key in ("hosting", "model", "feature", "egress")]
    if cost["total"] is None:
        return " ".join(parts + ["Partial subtotal", _show(cost["subtotal"])])
    return " ".join(parts + ["total", str(cost["total"])])


def _attempt(row):
    if "usd" not in row:
        print(" ", row["task"], row["round"], row.get("arm", "baseline"), row["outcome"])
        return
    fields = ("startup_ms", "completion_ms", "conversion_ms", "cloud_ms", "active_ms", "extraction_ms")
    seconds = [key[:-3] + "=" + str(row[key] / MS) + "s" for key in fields if row.get(key) is not None]
    details = ("input", "output", "artifact", "action_count", "replay", "fallback")
    print(" ", row["task"], row["round"], row.get("arm", "baseline"), row["outcome"], *seconds)
    print("  ", " ".join(k + "=" + _show(row[k]) for k in details if k in row))
    if row.get("arm") == "optimized" and row.get("completion_ms") is not None:
        print("   Full replay time", row["completion_ms"] / MS, "s", row.get("pacing", ""))
    print("  ", _price(row["usd"]))


def show_pairs(name, stats):
    """Only compare the optimized arm with the same stack's randomized fresh repeat."""
    print(name, stats["mechanism"])
    speed = f"{stats['speedup']:.2f}×" if stats["matched"] else "No matched successful pairs"
    print(
        " Replay speedup",
        speed,
        "· matched",
        stats["matched"],
        "· saved",
        stats["saved"],
        "/",
        stats["blocks"],
        "· failures",
        stats["failures"],
    )
    for pair in stats["pairs"]:
        print(
            " Task",
            pair["task"],
            "round",
            pair["round"],
            "· after conversion",
            pair["net_ms"] / MS,
            "s saved",
        )
        print("  First + fresh", _price(pair["fresh_usd"]))
        print("  First + optimized", _price(pair["optimized_usd"]))
        print("  Hosting USD saved", _show(pair["hosting_saved_usd"]))
        print("  Estimated USD saved", _show(pair["savings_usd"]), "· percent", _show(pair["savings_pct"]))


def show_costs(report):
    """Make failures, unknown bills and missing reuse evidence explicit in the console."""
    print("Cloud cost · Estimated USD · list rates", report["rates"]["as_of"])
    for name, info in report["cloud"].items():
        rate = report["rates"]["hosting"][name]
        print(name, rate["plan"], "$" + rate["usd_per_hour"] + "/h", "rounded up to", rate["ceil_ms"], "ms")
        for row in info["attempts"]:
            _attempt(row)
        print(" Spend", _price(info["spend"]))
        print(" Per success", _price(info["per_success"]))


def _result(row):
    if row["outcome"] == "not_measured":
        return "unmeasured"
    return "pass" if row["outcome"] == "pass" else "not-run" if row.get("skipped") else "fail"


def _seconds(row):
    return "-" if row.get("completion_ms") is None else f"{row['completion_ms'] / MS:.1f} s"


def _used(row, prefix):
    """The vendor's own model tokens for this run, input+output. The shared final extraction is not included."""
    if row.get("skipped"):
        return "-"
    return f"{_show(row.get(prefix + '_input'))}+{_show(row.get(prefix + '_output'))}"


NATIVE_COLUMNS = ("host", "mechanism", "1st run", "1st time", "1st tokens", "2nd run", "2nd time", "2nd tokens",
                  "2nd model calls")


def _native_row(name, mechanism, made, played):
    if not mechanism or made["outcome"] == "not_measured":
        state = "not measured" if made["outcome"] == "not_measured" else "not offered"
        return (name, state, *["-"] * (len(NATIVE_COLUMNS) - 2))
    calls = "-" if played.get("skipped") else _show(played.get("replay_model_calls"))
    return (name, mechanism, _result(made), _seconds(made), _used(made, "generate"),
            _result(played), _seconds(played), _used(played, "replay"), calls)


def _table(lines):
    widths = [max(len(str(line[i])) for line in lines) for i in range(len(lines[0]))]
    for line in lines:
        print("  ".join(str(cell).ljust(width) for cell, width in zip(line, widths)).rstrip())


def _reasons(name, made, played):
    for label, row in (("1st run", made), ("2nd run", played)):
        if _result(row) == "fail":
            print(f" {name} {label} failed:", str(row["outcome"])[:REASON_CHARS])


def _replay_score(name, host):
    """A missing N+1 cohort has no success rate. A measured zero keeps its full denominator."""
    passes, eligible = host["replayed"], host["eligible"]
    if name in NATIVE_FIRST_ONLY:
        return f"{name}: replay not measured. No paired replays for {eligible} first-run passes. {NATIVE_FIRST_ONLY[name]}"
    if not host["mechanism"]:
        return f"{name}: no replay. {NATIVE_NOT_OFFERED.get(name, '')} (vendor docs read {NATIVE_DOCS_READ})"
    if not eligible:
        return f"{name}: No first-run passes"
    # Match the site's Intl.NumberFormat on half-tenths such as one pass in sixteen.
    with localcontext(rounding=ROUND_HALF_UP):
        rate = f"{Decimal(passes) / eligible:.1%}".replace(".0%", "%")
    return f"{name} 2nd run success {passes} / {eligible} ({rate})"


def show_native(report):
    """One row per host and task, in the order given: the first run, the conversion, and the second run."""
    print("Native study · same prompt, site and requested Gemini model · separate from --study reuse")
    print("1st run: the vendor's own agent does the task. 2nd run: the vendor replays what it saved, on a new session.")
    lines, notes = [NATIVE_COLUMNS], []
    for name, host in report["native"].items():
        rows = host["attempts"]
        for made, played in paired_attempts(rows):
            lines.append(_native_row(name, host["mechanism"], made, played))
            notes.append((name, host["mechanism"], made, played))
    _table(lines)
    print("Tokens are the vendor's own model use, input+output. The shared final answer extraction is not included.")
    for name, mechanism, made, played in notes:
        if mechanism:
            _reasons(name, made, played)
    print("N+1 counts first-run passes repeated with zero navigation model calls. Gemini reads the answer afterward.")
    for name, host in report["native"].items():
        print(" " + _replay_score(name, host))


SCRIPT_COLUMNS = ("host", "passed", "handed over", "first page", "script", "round trip", "cost per run", "billed")
STARTUP_PHASES = ("fixture", "startup")


def _ms_cell(value):
    return "-" if value is None else f"{round(value)} ms"


def _script_row(name, host, shared):
    passed = f"{host['passed']}/{host['attempts']}"
    if not shared:
        return (name, passed, *["-"] * (len(SCRIPT_COLUMNS) - 2))
    cost = "Unmeasured" if host["usd"] is None else f"${host['usd']:.6f}" + (" partial" if host["partial"] else "")
    timed = (host[f] for f in ("handover_ms", "ready_ms", "script_ms", "roundtrip_ms"))
    return (name, passed, *map(_ms_cell, timed), cost, _ms_cell(host["bill_ms"]))


def _script_note(issue):
    """One line per failed attempt, in plain words. Raw answers and exceptions are never printed."""
    where = f" {issue['provider']} round {issue['round']}"
    if issue.get("phase") in STARTUP_PHASES:
        return f"{where} did not start: {issue['outcome'][:REASON_CHARS]}"
    if issue["outcome"] == "fail":
        return f"{where} wrong answer: the script finished and the official grader rejected what it read"
    if issue.get("failed_step"):
        why = issue.get("failed_reason", issue["outcome"])
        return f"{where} script stopped at step {issue['failed_step']} of {issue['total_steps']}: {why}"
    if issue.get("cleanup_failed"):
        return f"{where} {issue['outcome']}, but the browser was not released cleanly; check the provider dashboard"
    return f"{where} {issue['outcome'][:REASON_CHARS]}"


def show_script(report):
    """One row per host in the order given, never ranked, with each column explained beneath the table."""
    print("Same script · one checked-in Playwright script, run from the runner over CDP on every host · no model"
          " · not comparable with the other studies")
    region = report["runner_region"]
    where = f"{region} (declared by the operator, not verified)" if region else "not declared"
    print(f"Runner location {where} · provider regions are not verified by this benchmark")
    shared = report["shared_rounds"]
    if shared:
        print(f"Hosts are in the order given, not ranked. Times and cost are medians over the {shared} of "
              f"{report['rounds']} rounds in which every host passed.")
    else:
        print("No round passed on every host, so no medians are shown. Per-attempt timings are in attempts.jsonl.")
    _table([SCRIPT_COLUMNS, *(_script_row(n, h, shared) for n, h in report["providers"].items())])
    for issue in report["errors"]:
        print(_script_note(issue))
    print("passed: the official grader accepted the review count the script read. It shows whether the host ran"
          " the script reliably, not what the host can do.")
    print("handed over: from the SDK's create request until the runner's Playwright client is connected over CDP."
          " For Oya this includes one extra request that creates the no-proxy identity.")
    print("first page: from that connection until the signed-in dashboard has loaded, including the same 0.5 s"
          " pause on every host. handed over + first page = startup_ms.")
    print("script: the checked-in steps, each waiting for the next element. No fixed pauses.")
    print(f"round trip: the median of {ROUNDTRIP_SAMPLES} no-op page.evaluate calls on the idle dashboard.")
    print("round trip depends mostly on the distance between the runner and each host's Region. script and first"
          " page also depend on the distance between each host and the test site. This benchmark can set or verify"
          " neither.")
    print(f"cost per run: this run only, at public list rates dated {report['rates']['as_of']}, from the billed time"
          " shown. A short run mostly shows each host's billing step. Kernel bills only active CDP time."
          + (f" Anchor adds ${report['rates']['anchor_usd_per_session']} for every session it creates."
             if "anchor" in report["providers"] else ""))
    for name in report["providers"]:
        rate = report["rates"]["hosting"][name]
        print(f" {name}", rate["plan"], "$" + rate["usd_per_hour"] + "/h", "rounded up to", rate["ceil_ms"], "ms")
    if any(h["partial"] for h in report["providers"].values()):
        print("partial: bandwidth is billed separately and was not measured, so the figure is a subtotal.")
    if report["exclusions"]:
        print("Diagnostic report. Do not quote these figures as a comparison between hosts.")
