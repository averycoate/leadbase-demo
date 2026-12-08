"""Explaining a deal analysis in plain English."""

from ..ai import run
from .common import prompt

EXPLAIN_SYSTEM = prompt("explain_deal")


def _deal_lines(result):
    lines = []
    for metric in result.get("metrics", []):
        value = metric.get("value")
        if value is None:
            missing = ", ".join(metric.get("missing") or [])
            lines.append(f"{metric['label']}: can't calculate yet" + (f" (needs {missing})" if missing else ""))
        elif metric.get("kind") == "money":
            lines.append(f"{metric['label']}: ${value:,.0f}")
        elif metric.get("kind") == "percent":
            lines.append(f"{metric['label']}: {value:.1f}%")
        else:
            lines.append(f"{metric['label']}: {value}")
    return lines


def basic_explanation(analysis_type, result):
    metrics = {metric["key"]: metric for metric in result.get("metrics", [])}
    primary = next(
        (metric for metric in result.get("metrics", []) if metric.get("primary") and metric.get("value") is not None),
        None,
    )
    missing = sorted({name for metric in result.get("metrics", []) for name in (metric.get("missing") or [])})
    from ..deal_calculations import ANALYSIS_TYPES

    kind = dict(ANALYSIS_TYPES).get(analysis_type, "").lower()
    short = f"This {kind} deal " if analysis_type in ("flip", "wholesale", "rental", "novation") else f"This {kind} "
    if primary:
        value = primary["value"]
        shown = (
            f"${value:,.0f}"
            if primary.get("kind") == "money"
            else (f"{value:.1f}%" if primary.get("kind") == "percent" else str(value))
        )
        short += f"shows {primary['label'].lower()} of {shown}."
        if primary.get("kind") == "money" and value < 0:
            short += " That's a loss, so as the numbers stand, it isn't a deal."
    else:
        short += "can't be judged yet."
    parts = ["The short version", short]
    if missing:
        parts += [
            "",
            "What matters most",
            f"- Fill in: {', '.join(missing)}. Without them the main numbers can't be worked out.",
        ]
    else:
        parts += [
            "",
            "What matters most",
            "- The after-repair value (ARV) and the repair cost drive almost everything. "
            "Check the “What if?” table to see how much room you have if either is off.",
        ]
    if "arv" in metrics or analysis_type != "rental":
        parts.append("- Base the ARV on recent sold homes that are similar and nearby (see Comparable sales).")
    parts += [
        "",
        "Before you make an offer",
        "- Walk the house (or have a contractor do it) to firm up repairs.",
        "- Double-check the comps and your costs to buy, hold and sell.",
    ]
    return "\n".join(parts)


def explain_deal(request, analysis_type, raw_inputs):
    from ..deal_calculations import analyze

    result = analyze(analysis_type, raw_inputs)
    from ..deal_calculations import ANALYSIS_TYPES

    kind = dict(ANALYSIS_TYPES).get(result["type"], "")
    inputs = [
        f"{key.replace('_', ' ')}: {value}"
        for key, value in result.get("values", {}).items()
        if value not in (None, "")
    ]
    prompt = (
        f"Deal type: {kind}\nWhat they entered:\n"
        + "\n".join(inputs)
        + "\n\nThe calculated results:\n"
        + "\n".join(_deal_lines(result))
    )
    text, test_mode = run(
        request, "deal", EXPLAIN_SYSTEM, prompt, lambda: basic_explanation(result["type"], result), max_tokens=2000
    )
    return text, test_mode
