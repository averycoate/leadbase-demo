"""Deal Analyzer pages."""

import json
import re

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .comps import find as find_comps
from .deal_calculations import (
    ANALYSIS_TYPES,
    BUYER_RULES,
    DEFAULTS,
    FIELDS,
    TYPE_FIELDS,
    analyze,
    money,
    parse_number,
    pct,
    sensitivity,
)
from .inputs import plain_number
from .models import DealAnalysis, Property
from .settings_views import deal_starting_values, user_prefs

SOURCES = {"you": "You", "property": "Property data", "assumption": "Assumption", "ai": "AI estimate"}
MAX_COMPARE = 4

# The form, section by section, for each analysis type: (section title, help, [field keys]).
SECTIONS = {
    "flip": [
        ("Purchase & value", "", ["purchase_price", "arv", "repair_costs"]),
        (
            "Additional costs",
            "Leave blank for $0. Selling costs: agent commission and seller closing costs.",
            ["closing_costs", "holding_costs", "financing_costs", "selling_costs", "other_costs"],
        ),
        ("Targets (optional)", "Shows the most you can pay to hit them.", ["target_profit", "target_roi"]),
    ],
    "wholesale": [
        ("Value & repairs", "", ["arv", "repair_costs"]),
        (
            "End buyer",
            "What an investor buying from you would pay. Pick the rule that fits your buyers.",
            ["buyer_rule", "buyer_percent", "buyer_target_profit", "buyer_costs"],
        ),
        ("Your deal", "", ["contract_price", "assignment_fee", "wholesale_costs"]),
    ],
    "rental": [
        ("Purchase", "", ["purchase_price", "repair_costs", "closing_costs"]),
        ("Income", "", ["monthly_rent", "other_income", "vacancy_percent"]),
        (
            "Expenses",
            "Percentages are of the rent you actually collect (after vacancy).",
            [
                "property_tax_annual",
                "insurance_annual",
                "hoa_monthly",
                "utilities_monthly",
                "management_percent",
                "maintenance_percent",
                "capex_percent",
                "other_expenses_monthly",
            ],
        ),
        (
            "Financing (optional)",
            "Leave all three blank for an all-cash purchase.",
            ["down_payment_percent", "interest_rate", "loan_term_years"],
        ),
    ],
    "novation": [
        (
            "Selling it with an agent",
            "Novation: instead of assigning the contract, you list the house with an agent, the "
            "seller gets the price you agreed and you keep the rest.",
            ["sale_price", "repair_costs", "commission_percent", "seller_closing_costs"],
        ),
        ("While it's listed", "", ["holding_months", "monthly_holding", "other_costs"]),
        (
            "Your deal",
            "Add what a cash buyer would pay to compare with wholesaling it.",
            ["contract_price", "cash_buyer_price"],
        ),
    ],
    "listing": [
        (
            "Seller net sheet",
            "What the seller walks away with if they list with an agent.",
            [
                "sale_price",
                "commission_percent",
                "seller_closing_costs",
                "mortgage_payoff",
                "concessions",
                "taxes_fees",
            ],
        ),
    ],
    "asis": [
        ("Sell as-is to a cash buyer", "", ["cash_offer", "cash_closing_costs"]),
        (
            "Fix it up and list it",
            "",
            [
                "sale_price",
                "repair_costs",
                "commission_percent",
                "seller_closing_costs",
                "holding_months",
                "monthly_holding",
            ],
        ),
        ("Either way", "", ["mortgage_payoff"]),
    ],
    "commission": [
        ("Your commission", "", ["sale_price", "commission_percent", "brokerage_split_percent", "agent_fees"]),
    ],
    "payment": [
        (
            "Monthly payment",
            "For buyers: price, down payment and rate to a monthly payment.",
            [
                "purchase_price",
                "down_payment_percent",
                "interest_rate",
                "loan_term_years",
                "property_tax_annual",
                "insurance_annual",
                "hoa_monthly",
            ],
        ),
    ],
    "sellerfinance": [
        (
            "The terms",
            "The seller is the bank: you pay a down payment, then monthly payments to them. Leave the balloon "
            "blank if there isn't one.",
            ["purchase_price", "sf_down_payment", "interest_rate", "loan_term_years", "balloon_years"],
        ),
        ("Your costs", "", ["repair_costs", "closing_costs"]),
        (
            "If you rent it out (optional)",
            "",
            ["monthly_rent", "property_tax_annual", "insurance_annual", "other_expenses_monthly"],
        ),
        ("Compare (optional)", "Your cash offer, to show the seller what they gain by waiting.", ["cash_offer"]),
    ],
}

# The "?" next to each type on the Deal Analyzer.
TYPE_HELP = {
    "flip": "Buy it, fix it up and sell it: profit, return and the most you can pay.",
    "wholesale": "Get it under contract and assign the contract to a cash buyer for a fee: the most you can offer the seller.",
    "rental": "Buy it and rent it out: cash flow, cap rate and cash-on-cash return.",
    "novation": "A cash buyer won't pay enough? List it with an agent instead and keep the difference. Compares with wholesaling.",
    "listing": "Seller net sheet: what a seller walks away with if they list with an agent.",
    "asis": "Show a seller a quick cash sale next to fixing it up and listing it.",
    "commission": "For agents: what you take home after the brokerage's share and fees.",
    "payment": "For buyers: the monthly payment from price, down payment and rate.",
    "sellerfinance": "The seller lets you pay over time: monthly payment, balloon, cash flow if rented, and the price vs. a cash offer.",
}

HINTS = {
    "selling_costs": "e.g. 8% of ARV for agent + closing",
    "holding_costs": "taxes, insurance, utilities while you own it",
    "financing_costs": "loan points, interest, fees",
    "buyer_percent": "e.g. 70",
    "buyer_costs": "the buyer's closing, holding and selling costs",
    "assignment_fee": "leave blank to use the most you can",
    "wholesale_costs": "marketing, earnest money, title",
    "target_roi": "e.g. 20",
    "interest_rate": "e.g. 7",
    "loan_term_years": "e.g. 30",
    "holding_months": "months",
    "commission_percent": "e.g. 6",
    "brokerage_split_percent": "e.g. 30",
    "cash_buyer_price": "to compare with wholesaling",
    "balloon_years": "e.g. 5 (blank = none)",
    "sf_down_payment": "e.g. 10000",
}


def _fields_for_template(analysis_type, inputs, sources, errors):
    """The form sections with each field's label, value, unit, source badge and error."""
    sections = []
    for title, help_text, keys in SECTIONS[analysis_type]:
        fields = []
        for key in keys:
            if key == "buyer_rule":
                fields.append(
                    {
                        "key": key,
                        "is_rule": True,
                        "value": inputs.get(key) or DEFAULTS["buyer_rule"],
                        "choices": BUYER_RULES,
                    }
                )
                continue
            label, kind, _low, _high = FIELDS[key]
            fields.append(
                {
                    "key": key,
                    "label": label,
                    "kind": kind,
                    "value": inputs.get(key, ""),
                    "source": sources.get(key, ""),
                    "source_label": SOURCES.get(sources.get(key, ""), ""),
                    "error": errors.get(key, ""),
                    "hint": HINTS.get(key, ""),
                    # Wholesale: show only the inputs for the chosen buyer rule.
                    "rule": "percent"
                    if key == "buyer_percent"
                    else "profit"
                    if key in ("buyer_target_profit", "buyer_costs")
                    else "",
                }
            )
        sections.append({"title": title, "help": help_text, "fields": fields})
    return sections


def _display(result):
    """Add display text ($1,234 / 12.5%) to each result for the templates."""
    for metric in result["metrics"]:
        value = metric["value"]
        metric["display"] = "" if value is None else money(value) if metric["kind"] == "money" else pct(value)
        metric["negative"] = value is not None and value < 0
    for name in ("breakdown", "expense_breakdown"):
        result[name] = [{"label": label, "display": money(amount)} for label, amount in result.get(name, [])]
    return result


def _clean_inputs(post):
    inputs = {key: post.get(key, "").strip()[:30] for key in FIELDS if post.get(key, "").strip()}
    rule = post.get("buyer_rule", "")
    if rule in dict(BUYER_RULES):
        inputs["buyer_rule"] = rule
    return inputs


def _clean_sources(raw, inputs):
    try:
        sources = json.loads(raw or "{}")
    except (TypeError, ValueError):
        sources = {}
    if not isinstance(sources, dict):
        sources = {}
    return {key: value for key, value in sources.items() if key in inputs and value in SOURCES}


def _prefill(user, prop):
    """Starting inputs: your starting assumptions, marked as
    assumptions, plus numbers from the property record."""
    inputs = deal_starting_values(user)
    sources = {key: "assumption" for key in inputs if key != "buyer_rule"}
    if prop:
        imported = {
            "purchase_price": prop.price,
            "arv": prop.arv,
            "repair_costs": prop.estimated_repairs,
            "monthly_rent": prop.estimated_rent,
            "property_tax_annual": prop.annual_property_tax or prop.property_tax,
        }
        for key, value in imported.items():
            if value is not None:
                inputs[key] = plain_number(value)
                sources[key] = "property"
    return inputs, sources


def _visible(request):
    return DealAnalysis.objects.filter(user=request.user)


def _linked(request, property_id):
    """The property to link, if it exists and you can see it."""
    if not str(property_id).isdigit():
        return None
    return Property.objects.visible_to([request.user]).filter(id=property_id).first()


@login_required(login_url="login")
def deal_analyzer(request, analysis_id=None):
    analysis = get_object_or_404(_visible(request), id=analysis_id) if analysis_id else None
    message, form_error = "", ""

    if request.method == "POST":
        analysis_type = (
            request.POST.get("analysis_type") if request.POST.get("analysis_type") in dict(ANALYSIS_TYPES) else "flip"
        )
        inputs = _clean_inputs(request.POST)
        sources = _clean_sources(request.POST.get("sources"), inputs)
        prop = _linked(request, request.POST.get("property_id"))
        name = re.sub(r"\s+", " ", request.POST.get("name", "")).strip()[:120]
        address = request.POST.get("address", "").strip()[:255]
        notes = request.POST.get("notes", "").strip()[:5000]
        result = analyze(analysis_type, inputs)
        action = request.POST.get("action", "calculate")
        if action in ("save", "save_new"):
            if result["errors"]:
                form_error = "Fix the highlighted fields before saving."
            else:
                if action == "save_new" or analysis is None:
                    analysis = DealAnalysis(user=request.user)
                analysis.name = name or (prop.address if prop else address) or "Untitled analysis"
                analysis.analysis_type = analysis_type
                analysis.property = prop
                analysis.address = "" if prop else address
                analysis.inputs = inputs
                analysis.sources = sources
                analysis.notes = notes
                analysis.updated_at = timezone.now()
                analysis.save()
                return redirect(f"{reverse('dealedit', args=[analysis.id])}?saved=1")
    elif analysis:
        analysis_type, inputs, sources = analysis.analysis_type, dict(analysis.inputs), dict(analysis.sources)
        prop = analysis.property
        name, address, notes = analysis.name, analysis.address, analysis.notes
        result = analyze(analysis_type, inputs)
        message = "Saved." if request.GET.get("saved") else ""
    else:
        default_type = user_prefs(request.user).deal_type
        analysis_type = (
            request.GET.get("type")
            if request.GET.get("type") in dict(ANALYSIS_TYPES)
            else (default_type if default_type in dict(ANALYSIS_TYPES) else "flip")
        )
        prop = _linked(request, request.GET.get("property"))
        inputs, sources = _prefill(request.user, prop)
        name = ""
        address = ""
        notes = ""
        result = analyze(analysis_type, inputs)

    return render(
        request,
        "app/deal_analyzer.html",
        {
            "analysis": analysis,
            "analysis_type": analysis_type,
            "analysis_types": [(value, label, TYPE_HELP.get(value, "")) for value, label in ANALYSIS_TYPES],
            "all_sections": {
                kind: _fields_for_template(kind, inputs, sources, result["errors"] if kind == analysis_type else {})
                for kind in SECTIONS
            },
            "result": _display(result),
            "sensitivity": sensitivity(analysis_type, inputs),
            "comps": find_comps(prop) if prop else None,
            "sources_json": json.dumps(sources),
            "linked_property": prop,
            "name": name,
            "address": address,
            "notes": notes,
            "message": message,
            "form_error": form_error,
        },
    )


@login_required(login_url="login")
@require_POST
def deal_calculate(request):
    """Live recalculation while you type: the results panel HTML and any field errors."""
    analysis_type = (
        request.POST.get("analysis_type") if request.POST.get("analysis_type") in dict(ANALYSIS_TYPES) else "flip"
    )
    inputs = _clean_inputs(request.POST)
    result = _display(analyze(analysis_type, inputs))
    return JsonResponse(
        {
            "ok": True,
            "errors": result["errors"],
            "results_html": render_to_string(
                "app/deal_results.html",
                {"result": result, "analysis_type": analysis_type, "sensitivity": sensitivity(analysis_type, inputs)},
                request=request,
            ),
        }
    )


def _summary(analysis):
    return _display(analyze(analysis.analysis_type, analysis.inputs))


@login_required(login_url="login")
def deal_list(request):
    analyses = list(_visible(request).select_related("property"))
    for analysis in analyses:
        result = _summary(analysis)
        analysis.headline = [metric for metric in result["metrics"] if metric["primary"]][:3]
    return render(
        request,
        "app/deal_list.html",
        {
            "analyses": analyses,
            "max_compare": MAX_COMPARE,
            "message": request.GET.get("message", ""),
        },
    )


@login_required(login_url="login")
@require_POST
def deal_duplicate(request, analysis_id):
    original = get_object_or_404(_visible(request), id=analysis_id)
    copy = DealAnalysis.objects.create(
        user=original.user,
        name=f"{original.name} (copy)"[:120],
        analysis_type=original.analysis_type,
        property=original.property,
        address=original.address,
        inputs=dict(original.inputs),
        sources=dict(original.sources),
        notes=original.notes,
    )
    return redirect(f"{reverse('dealedit', args=[copy.id])}?saved=1")


@login_required(login_url="login")
@require_POST
def deal_delete(request, analysis_id):
    analysis = get_object_or_404(_visible(request), id=analysis_id)
    name = analysis.name
    analysis.delete()
    return redirect(f"{reverse('deals')}?message=" + f"Deleted “{name}”.")


def _input_text(raw, kind):
    """An entered value for display: $81,687.72 / 7% / 30 yrs (as typed if it isn't a number)."""
    try:
        value = parse_number(raw)
    except ValueError:
        return raw
    if value is None:
        return ""
    plain = plain_number(value)
    if kind == "percent":
        return f"{plain}%"
    if kind == "years":
        return f"{plain} yrs"
    if kind == "months":
        return f"{plain} mo"
    return f"${value:,.2f}".replace(".00", "") if value == value.to_integral_value() else f"${value:,.2f}"


@login_required(login_url="login")
def deal_compare(request):
    ids = [v for v in request.GET.getlist("ids") if v.isdigit()][:MAX_COMPARE]
    analyses = list(_visible(request).filter(id__in=ids).select_related("property"))
    analyses.sort(key=lambda a: ids.index(str(a.id)))
    columns = []
    for analysis in analyses:
        result = _summary(analysis)
        columns.append(
            {
                "analysis": analysis,
                "metrics": {m["key"]: m for m in result["metrics"]},
                "inputs": analysis.inputs,
                "sources": analysis.sources,
                "assumptions": result["assumptions"],
            }
        )
    # Rows: every result and input any of the columns has, in calculator order.
    metric_rows, seen = [], set()
    for column in columns:
        for key, metric in column["metrics"].items():
            if key not in seen:
                seen.add(key)
                metric_rows.append((key, metric["label"]))
    input_keys = []
    for kind, _label in ANALYSIS_TYPES:
        for key in TYPE_FIELDS[kind]:
            if (
                key != "buyer_rule"
                and key not in input_keys
                and any(c["inputs"].get(key) for c in columns if key in TYPE_FIELDS[c["analysis"].analysis_type])
            ):
                input_keys.append(key)
    rows = []
    for key, label in metric_rows:
        cells = [c["metrics"].get(key) for c in columns]
        rows.append(
            {
                "label": label,
                "cells": [
                    {
                        "text": cell["display"]
                        if cell and cell["value"] is not None
                        else ("Needs " + ", ".join(cell["missing"]) if cell and cell["missing"] else "—"),
                        "negative": bool(cell and cell["negative"]),
                        "primary": bool(cell and cell["primary"]),
                    }
                    for cell in cells
                ],
            }
        )
    input_rows = []
    for key in input_keys:
        label, kind, _low, _high = FIELDS[key]
        cells = []
        for column in columns:
            raw = column["inputs"].get(key, "") if key in TYPE_FIELDS[column["analysis"].analysis_type] else ""
            cells.append(
                {
                    "text": _input_text(raw, kind) or "—",
                    "source": SOURCES.get(column["sources"].get(key, ""), "") if raw else "",
                }
            )
        input_rows.append({"label": label, "cells": cells})
    return render(
        request,
        "app/deal_compare.html",
        {
            "columns": columns,
            "rows": rows,
            "input_rows": input_rows,
            "max_compare": MAX_COMPARE,
            "too_few": len(columns) < 2,
        },
    )


@login_required(login_url="login")
def deal_pick(request):
    """Properties whose address matches what's typed, as JSON."""
    text = request.GET.get("q", "").strip()[:100]
    if len(text) < 2:
        return JsonResponse({"results": []})
    matches = Property.objects.visible_to([request.user]).filter(address__icontains=text).order_by("address")[:10]
    return JsonResponse(
        {
            "results": [
                {
                    "property": prop.id,
                    "title": prop.address,
                    "sub": ", ".join(filter(None, [prop.city, prop.state])),
                    "sqft": bool(prop.square_feet),
                }
                for prop in matches
            ]
        }
    )
