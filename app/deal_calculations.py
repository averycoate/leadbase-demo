"""Deal Analyzer math."""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .inputs import MAX_MONEY

ZERO = Decimal("0")
HUNDRED = Decimal("100")

# key: (label, kind, minimum, maximum). Kinds: money ($), percent (%), years.
FIELDS = {
    # Property / purchase
    "purchase_price": ("Purchase price", "money", 0, MAX_MONEY),
    "arv": ("After-repair value (ARV)", "money", 0, MAX_MONEY),
    "repair_costs": ("Repair costs", "money", 0, MAX_MONEY),
    # Additional costs (flip)
    "closing_costs": ("Closing costs (buying)", "money", 0, MAX_MONEY),
    "holding_costs": ("Holding costs", "money", 0, MAX_MONEY),
    "financing_costs": ("Financing costs", "money", 0, MAX_MONEY),
    "selling_costs": ("Selling costs", "money", 0, MAX_MONEY),
    "other_costs": ("Other expenses", "money", 0, MAX_MONEY),
    # Flip targets
    "target_profit": ("Target profit", "money", 0, MAX_MONEY),
    "target_roi": ("Target ROI", "percent", 0, 1000),
    # Wholesale
    "buyer_percent": ("End buyer's % of ARV", "percent", 1, 100),
    "buyer_target_profit": ("End buyer's target profit", "money", 0, MAX_MONEY),
    "buyer_costs": ("End buyer's other costs", "money", 0, MAX_MONEY),
    "contract_price": ("Seller contract price", "money", 0, MAX_MONEY),
    "assignment_fee": ("Proposed assignment fee", "money", 0, MAX_MONEY),
    "wholesale_costs": ("Your wholesale costs", "money", 0, MAX_MONEY),
    # Rental income
    "monthly_rent": ("Monthly rent", "money", 0, MAX_MONEY),
    "other_income": ("Other monthly income", "money", 0, MAX_MONEY),
    "vacancy_percent": ("Vacancy", "percent", 0, 100),
    # Rental expenses
    "property_tax_annual": ("Property tax (per year)", "money", 0, MAX_MONEY),
    "insurance_annual": ("Insurance (per year)", "money", 0, MAX_MONEY),
    "hoa_monthly": ("HOA (per month)", "money", 0, MAX_MONEY),
    "utilities_monthly": ("Utilities you pay (per month)", "money", 0, MAX_MONEY),
    "management_percent": ("Property management", "percent", 0, 100),
    "maintenance_percent": ("Maintenance", "percent", 0, 100),
    "capex_percent": ("Capital repairs (CapEx)", "percent", 0, 100),
    "other_expenses_monthly": ("Other expenses (per month)", "money", 0, MAX_MONEY),
    # Rental financing
    "down_payment_percent": ("Down payment", "percent", 0, 100),
    "interest_rate": ("Interest rate", "percent", 0, 30),
    "loan_term_years": ("Loan term", "years", 1, 50),
    # Novation / listing / agent tools
    "sale_price": ("Expected sale price", "money", 0, MAX_MONEY),
    "commission_percent": ("Agent commission", "percent", 0, 20),
    "seller_closing_costs": ("Closing and title costs", "money", 0, MAX_MONEY),
    "holding_months": ("Months on the market", "months", 0, 60),
    "monthly_holding": ("Holding costs per month", "money", 0, MAX_MONEY),
    "cash_buyer_price": ("What a cash buyer would pay", "money", 0, MAX_MONEY),
    "mortgage_payoff": ("Mortgage payoff", "money", 0, MAX_MONEY),
    "concessions": ("Repairs or concessions to the buyer", "money", 0, MAX_MONEY),
    "taxes_fees": ("Taxes and fees owed at closing", "money", 0, MAX_MONEY),
    "cash_offer": ("Cash offer (as-is)", "money", 0, MAX_MONEY),
    "cash_closing_costs": ("Closing costs on the cash sale", "money", 0, MAX_MONEY),
    "brokerage_split_percent": ("Brokerage's share of the commission", "percent", 0, 100),
    "agent_fees": ("Your other fees (transaction, desk)", "money", 0, MAX_MONEY),
    # Seller financing
    "sf_down_payment": ("Down payment to the seller", "money", 0, MAX_MONEY),
    "balloon_years": ("Balloon payment after", "years", 0, 50),
}

ANALYSIS_TYPES = [
    ("flip", "Fix-and-Flip"),
    ("wholesale", "Wholesale"),
    ("rental", "Rental"),
    ("novation", "Novation"),
    ("listing", "Seller net sheet"),
    ("asis", "As-is vs. list it"),
    ("commission", "Commission"),
    ("payment", "Monthly payment"),
    ("sellerfinance", "Seller financing"),
]

# Which fields each type uses (also the order they're saved/compared in).
TYPE_FIELDS = {
    "flip": [
        "purchase_price",
        "arv",
        "repair_costs",
        "closing_costs",
        "holding_costs",
        "financing_costs",
        "selling_costs",
        "other_costs",
        "target_profit",
        "target_roi",
    ],
    "wholesale": [
        "arv",
        "repair_costs",
        "buyer_rule",
        "buyer_percent",
        "buyer_target_profit",
        "buyer_costs",
        "contract_price",
        "assignment_fee",
        "wholesale_costs",
    ],
    "rental": [
        "purchase_price",
        "repair_costs",
        "closing_costs",
        "monthly_rent",
        "other_income",
        "vacancy_percent",
        "property_tax_annual",
        "insurance_annual",
        "hoa_monthly",
        "utilities_monthly",
        "management_percent",
        "maintenance_percent",
        "capex_percent",
        "other_expenses_monthly",
        "down_payment_percent",
        "interest_rate",
        "loan_term_years",
    ],
    "novation": [
        "sale_price",
        "repair_costs",
        "commission_percent",
        "seller_closing_costs",
        "holding_months",
        "monthly_holding",
        "other_costs",
        "contract_price",
        "cash_buyer_price",
    ],
    "listing": [
        "sale_price",
        "commission_percent",
        "seller_closing_costs",
        "mortgage_payoff",
        "concessions",
        "taxes_fees",
    ],
    "asis": [
        "cash_offer",
        "cash_closing_costs",
        "sale_price",
        "repair_costs",
        "commission_percent",
        "seller_closing_costs",
        "holding_months",
        "monthly_holding",
        "mortgage_payoff",
    ],
    "commission": ["sale_price", "commission_percent", "brokerage_split_percent", "agent_fees"],
    "payment": [
        "purchase_price",
        "down_payment_percent",
        "interest_rate",
        "loan_term_years",
        "property_tax_annual",
        "insurance_annual",
        "hoa_monthly",
    ],
    "sellerfinance": [
        "purchase_price",
        "sf_down_payment",
        "interest_rate",
        "loan_term_years",
        "balloon_years",
        "repair_costs",
        "closing_costs",
        "monthly_rent",
        "property_tax_annual",
        "insurance_annual",
        "other_expenses_monthly",
        "cash_offer",
    ],
}

# Starting assumptions for a new analysis (editable, and labeled as assumptions on the page).
DEFAULTS = {
    "buyer_rule": "percent",
    "buyer_percent": "70",
    "vacancy_percent": "5",
    "management_percent": "8",
    "maintenance_percent": "5",
    "capex_percent": "5",
    "commission_percent": "6",
    "holding_months": "3",
}

BUYER_RULES = [("percent", "Buyer pays a % of ARV, minus repairs"), ("profit", "Buyer wants a set profit")]


def parse_number(text):
    """'$1,250.50' / '7%' / ' 3 ' -> Decimal; '' -> None. Raises ValueError for anything else."""
    text = str(text if text is not None else "").strip().replace(",", "").replace("$", "").replace("%", "").strip()
    if not text:
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise ValueError("Enter a number.")
    if not value.is_finite():
        raise ValueError("Enter a number.")
    return value


def parse_inputs(analysis_type, raw):
    """Validate the inputs one analysis type uses. Returns (values, errors).

    values: {key: Decimal or None} (plus "buyer_rule" as text); errors: {key: message}.
    """
    values, errors = {}, {}
    for key in TYPE_FIELDS.get(analysis_type, []):
        if key == "buyer_rule":
            rule = str(raw.get(key) or DEFAULTS["buyer_rule"])
            values[key] = rule if rule in dict(BUYER_RULES) else DEFAULTS["buyer_rule"]
            continue
        label, kind, low, high = FIELDS[key]
        try:
            value = parse_number(raw.get(key))
        except ValueError as error:
            errors[key] = str(error)
            continue
        if value is not None:
            if value < low:
                errors[key] = "Can't be negative." if low == 0 else f"Must be at least {low}."
                continue
            if value > high:
                errors[key] = (
                    f"Must be {high:,}{'%' if kind == 'percent' else ''} or less."
                    if kind != "money"
                    else "That's too large."
                )
                continue
        values[key] = value
    return values, errors


def money(value):
    rounded = value.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return ("-$" if rounded < 0 else "$") + f"{abs(rounded):,}"


def pct(value):
    return f"{value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP).normalize():f}%"


def _cents(value):
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _metric(key, label, value, kind, formula, work="", missing=(), primary=False, note=""):
    if value is not None:
        value = _cents(value)
    return {
        "key": key,
        "label": label,
        "value": value,
        "kind": kind,
        "formula": formula,
        "work": work,
        "missing": list(missing),
        "primary": primary,
        "note": note,
    }


class _Inputs:
    """Read values; blanks in `zero_ok` count as $0 and are noted as assumptions."""

    def __init__(self, values):
        self.values = values
        self.assumptions = []

    def get(self, key):
        return self.values.get(key)

    def or_zero(self, key):
        value = self.values.get(key)
        if value is None:
            self.assumptions.append(f"{FIELDS[key][0]} not entered: counted as $0.")
            return ZERO
        return value

    def missing(self, *keys):
        return [FIELDS[key][0] for key in keys if self.values.get(key) is None]


def analyze_flip(values):
    v = _Inputs(values)
    arv, price = v.get("arv"), v.get("purchase_price")
    repairs, closing = v.or_zero("repair_costs"), v.or_zero("closing_costs")
    holding, financing = v.or_zero("holding_costs"), v.or_zero("financing_costs")
    selling, other = v.or_zero("selling_costs"), v.or_zero("other_costs")
    costs_besides_price = repairs + closing + holding + financing + other  # all cash in except the purchase price
    metrics, breakdown = [], []

    if price is not None:
        breakdown = [
            ("Purchase price", price),
            ("Repairs", repairs),
            ("Closing costs (buying)", closing),
            ("Holding costs", holding),
            ("Financing costs", financing),
            ("Other expenses", other),
            ("Selling costs", selling),
        ]
        invested = price + costs_besides_price
        total = invested + selling
        metrics.append(
            _metric(
                "cash_invested",
                "Cash invested",
                invested,
                "money",
                "Purchase + Repairs + Closing + Holding + Financing + Other (everything except selling costs)",
                f"{money(price)} + {money(repairs)} + {money(closing)} + {money(holding)} + {money(financing)} + {money(other)} = {money(invested)}",
            )
        )
        metrics.append(
            _metric(
                "total_costs",
                "Total project costs",
                total,
                "money",
                "Cash invested + Selling costs",
                f"{money(invested)} + {money(selling)} = {money(total)}",
            )
        )
    else:
        invested = total = None
        metrics.append(
            _metric(
                "total_costs",
                "Total project costs",
                None,
                "money",
                "Purchase + all costs",
                missing=v.missing("purchase_price"),
            )
        )

    if arv is not None and total is not None:
        profit = arv - total
        metrics.insert(
            0,
            _metric(
                "profit",
                "Estimated profit",
                profit,
                "money",
                "ARV − Total project costs",
                f"{money(arv)} − {money(total)} = {money(profit)}",
                primary=True,
                note="A loss." if profit < 0 else "",
            ),
        )
        if invested > 0:
            roi = profit / invested * HUNDRED
            metrics.insert(
                1,
                _metric(
                    "roi",
                    "Return on investment (ROI)",
                    roi,
                    "percent",
                    "Estimated profit ÷ Cash invested × 100",
                    f"{money(profit)} ÷ {money(invested)} × 100 = {pct(roi)}",
                    primary=True,
                ),
            )
        else:
            metrics.insert(
                1,
                _metric(
                    "roi",
                    "Return on investment (ROI)",
                    None,
                    "percent",
                    "Estimated profit ÷ Cash invested × 100",
                    note="Cash invested is $0, so ROI can't be calculated.",
                ),
            )
        if arv > 0:
            margin = profit / arv * HUNDRED
            metrics.insert(
                2,
                _metric(
                    "margin",
                    "Profit margin",
                    margin,
                    "percent",
                    "Estimated profit ÷ ARV × 100",
                    f"{money(profit)} ÷ {money(arv)} × 100 = {pct(margin)}",
                    primary=True,
                ),
            )
    else:
        need = v.missing("arv", "purchase_price")
        metrics.insert(
            0,
            _metric(
                "profit", "Estimated profit", None, "money", "ARV − Total project costs", missing=need, primary=True
            ),
        )
        metrics.insert(
            1,
            _metric(
                "roi",
                "Return on investment (ROI)",
                None,
                "percent",
                "Estimated profit ÷ Cash invested × 100",
                missing=need,
                primary=True,
            ),
        )
        metrics.insert(
            2,
            _metric(
                "margin", "Profit margin", None, "percent", "Estimated profit ÷ ARV × 100", missing=need, primary=True
            ),
        )

    # Maximum allowable purchase price for a target profit and/or a target ROI.
    target_profit, target_roi = v.get("target_profit"), v.get("target_roi")
    if target_profit is None and target_roi is None:
        metrics.append(
            _metric(
                "max_price",
                "Maximum purchase price",
                None,
                "money",
                "Set a target profit or target ROI to see the most you can pay.",
                missing=["Target profit or Target ROI"],
            )
        )
    if target_profit is not None:
        if arv is None:
            metrics.append(
                _metric(
                    "max_price_profit",
                    "Max purchase price (for target profit)",
                    None,
                    "money",
                    "ARV − Selling − Repairs − Closing − Holding − Financing − Other − Target profit",
                    missing=v.missing("arv"),
                )
            )
        else:
            mpp = arv - selling - costs_besides_price - target_profit
            metrics.append(
                _metric(
                    "max_price_profit",
                    "Max purchase price (for target profit)",
                    mpp,
                    "money",
                    "ARV − Selling − Repairs − Closing − Holding − Financing − Other − Target profit",
                    f"{money(arv)} − {money(selling)} − {money(costs_besides_price)} − {money(target_profit)} = {money(mpp)}",
                    note="Below $0: this deal can't reach that profit at any price." if mpp < 0 else "",
                )
            )
    if target_roi is not None:
        if arv is None:
            metrics.append(
                _metric(
                    "max_price_roi",
                    "Max purchase price (for target ROI)",
                    None,
                    "money",
                    "(ARV − Selling) ÷ (1 + Target ROI) − (Repairs + Closing + Holding + Financing + Other)",
                    missing=v.missing("arv"),
                )
            )
        else:
            rate = target_roi / HUNDRED
            mpr = (arv - selling) / (1 + rate) - costs_besides_price
            metrics.append(
                _metric(
                    "max_price_roi",
                    "Max purchase price (for target ROI)",
                    mpr,
                    "money",
                    "(ARV − Selling) ÷ (1 + Target ROI) − (Repairs + Closing + Holding + Financing + Other)",
                    f"({money(arv)} − {money(selling)}) ÷ {1 + rate:f} − {money(costs_besides_price)} = {money(mpr)}",
                    note="Below $0: this deal can't reach that ROI at any price." if mpr < 0 else "",
                )
            )
    return {
        "metrics": metrics,
        "breakdown": breakdown,
        "assumptions": v.assumptions,
        "definitions": ["ROI uses cash invested: every cost except selling costs, which are paid out of the sale."],
    }


def analyze_wholesale(values):
    v = _Inputs(values)
    arv = v.get("arv")
    repairs = v.or_zero("repair_costs")
    rule = values.get("buyer_rule") or "percent"
    contract, fee_wanted = v.get("contract_price"), v.get("assignment_fee")
    metrics, breakdown = [], []

    metrics.append(
        _metric(
            "arv",
            "Estimated ARV",
            arv,
            "money",
            "Your estimate of the value after repairs",
            money(arv) if arv is not None else "",
            missing=v.missing("arv"),
        )
    )
    metrics.append(_metric("repairs", "Estimated repairs", repairs, "money", "Your repair estimate", money(repairs)))

    buyer_max = None
    if rule == "percent":
        percent = v.get("buyer_percent")
        if arv is None or percent is None:
            metrics.append(
                _metric(
                    "buyer_max",
                    "End buyer's maximum offer",
                    None,
                    "money",
                    "ARV × Buyer's % − Repairs",
                    missing=v.missing("arv", "buyer_percent"),
                    primary=True,
                )
            )
        else:
            buyer_max = arv * percent / HUNDRED - repairs
            metrics.append(
                _metric(
                    "buyer_max",
                    "End buyer's maximum offer",
                    buyer_max,
                    "money",
                    "ARV × Buyer's % − Repairs",
                    f"{money(arv)} × {pct(percent)} − {money(repairs)} = {money(buyer_max)}",
                    primary=True,
                )
            )
    else:
        target = v.get("buyer_target_profit")
        buyer_costs = v.or_zero("buyer_costs")
        if arv is None or target is None:
            metrics.append(
                _metric(
                    "buyer_max",
                    "End buyer's maximum offer",
                    None,
                    "money",
                    "ARV − Repairs − Buyer's other costs − Buyer's target profit",
                    missing=v.missing("arv", "buyer_target_profit"),
                    primary=True,
                )
            )
        else:
            buyer_max = arv - repairs - buyer_costs - target
            metrics.append(
                _metric(
                    "buyer_max",
                    "End buyer's maximum offer",
                    buyer_max,
                    "money",
                    "ARV − Repairs − Buyer's other costs − Buyer's target profit",
                    f"{money(arv)} − {money(repairs)} − {money(buyer_costs)} − {money(target)} = {money(buyer_max)}",
                    primary=True,
                )
            )

    metrics.append(
        _metric(
            "contract_price",
            "Seller contract price",
            contract,
            "money",
            "The price you agree with the seller",
            money(contract) if contract is not None else "",
            missing=v.missing("contract_price"),
        )
    )

    if buyer_max is not None and contract is not None:
        spread = buyer_max - contract
        fee = fee_wanted if fee_wanted is not None else spread
        metrics.append(
            _metric(
                "max_fee",
                "Most you can assign for",
                spread,
                "money",
                "End buyer's maximum offer − Seller contract price",
                f"{money(buyer_max)} − {money(contract)} = {money(spread)}",
                note="Below $0: the contract price is higher than the end buyer would pay." if spread < 0 else "",
            )
        )
        if fee_wanted is not None:
            metrics.append(
                _metric(
                    "assignment_fee",
                    "Proposed assignment fee",
                    fee,
                    "money",
                    "What you plan to charge the end buyer",
                    money(fee),
                    note=f"That's {money(fee - spread)} more than the end buyer's maximum allows."
                    if fee > spread
                    else "",
                )
            )
            metrics.append(
                _metric(
                    "buyer_price",
                    "End buyer pays",
                    contract + fee,
                    "money",
                    "Seller contract price + Assignment fee",
                    f"{money(contract)} + {money(fee)} = {money(contract + fee)}",
                )
            )
        else:
            v.assumptions.append("No assignment fee entered: using the most you can assign for.")
        your_costs = v.or_zero("wholesale_costs")
        profit = fee - your_costs
        metrics.insert(
            0,
            _metric(
                "profit",
                "Estimated wholesale profit",
                profit,
                "money",
                "Assignment fee − Your wholesale costs",
                f"{money(fee)} − {money(your_costs)} = {money(profit)}",
                primary=True,
                note="A loss." if profit < 0 else "",
            ),
        )
        breakdown = [("Seller contract price", contract), ("Assignment fee", fee), ("Your wholesale costs", your_costs)]
    else:
        need = v.missing("contract_price") + ([] if buyer_max is not None else ["End buyer's maximum offer inputs"])
        metrics.insert(
            0,
            _metric(
                "profit",
                "Estimated wholesale profit",
                None,
                "money",
                "Assignment fee − Your wholesale costs",
                missing=need,
                primary=True,
            ),
        )
    if buyer_max is not None and fee_wanted is not None:
        best_contract = buyer_max - fee_wanted
        metrics.append(
            _metric(
                "max_contract",
                "Highest contract price for your fee",
                best_contract,
                "money",
                "End buyer's maximum offer − Proposed assignment fee",
                f"{money(buyer_max)} − {money(fee_wanted)} = {money(best_contract)}",
            )
        )
    definitions = [
        "The end buyer's maximum offer is an assumption about what an investor would pay. "
        "Rules like “70% of ARV minus repairs” are common but vary by market and buyer, so change them to fit yours."
    ]
    return {"metrics": metrics, "breakdown": breakdown, "assumptions": v.assumptions, "definitions": definitions}


def monthly_payment(loan, annual_rate_percent, years):
    """Principal + interest on a fixed-rate loan (standard amortization formula)."""
    months = int(years * 12)
    if loan <= 0 or months <= 0:
        return ZERO
    rate = annual_rate_percent / HUNDRED / 12
    if rate == 0:
        return loan / months
    growth = (1 + rate) ** months
    return loan * rate * growth / (growth - 1)


def analyze_rental(values):
    v = _Inputs(values)
    rent, price = v.get("monthly_rent"), v.get("purchase_price")
    metrics, breakdown = [], []

    if rent is None:
        need = v.missing("monthly_rent")
        for key, label, kind in (
            ("cash_flow", "Monthly cash flow", "money"),
            ("noi_annual", "Net operating income (per year)", "money"),
            ("cap_rate", "Cap rate", "percent"),
            ("coc", "Cash-on-cash return", "percent"),
        ):
            metrics.append(_metric(key, label, None, kind, "", missing=need, primary=key in ("cash_flow", "cap_rate")))
        return {"metrics": metrics, "breakdown": [], "assumptions": [], "definitions": []}

    other_income = v.or_zero("other_income")
    gross = rent + other_income
    vacancy_pct = v.get("vacancy_percent")
    if vacancy_pct is None:
        vacancy_pct = ZERO
        v.assumptions.append("Vacancy not entered: assumed no vacancy (0%).")
    vacancy = gross * vacancy_pct / HUNDRED
    effective = gross - vacancy

    tax = v.or_zero("property_tax_annual") / 12
    insurance = v.or_zero("insurance_annual") / 12
    hoa, utilities = v.or_zero("hoa_monthly"), v.or_zero("utilities_monthly")
    other_exp = v.or_zero("other_expenses_monthly")
    percent_items = []
    for key, label in (
        ("management_percent", "Property management"),
        ("maintenance_percent", "Maintenance"),
        ("capex_percent", "Capital repairs (CapEx)"),
    ):
        share = v.get(key)
        if share is None:
            v.assumptions.append(f"{label} not entered: counted as 0%.")
            share = ZERO
        percent_items.append((f"{label} ({pct(share)} of collected rent)", effective * share / HUNDRED))
    expense_items = (
        [("Property tax", tax), ("Insurance", insurance), ("HOA", hoa), ("Utilities", utilities)]
        + percent_items
        + [("Other expenses", other_exp)]
    )
    expenses = sum((amount for _label, amount in expense_items), ZERO)
    noi_monthly = effective - expenses
    noi_annual = noi_monthly * 12

    # Financing: only with a down payment, rate and term; nothing entered = all cash.
    financing_keys = ("down_payment_percent", "interest_rate", "loan_term_years")
    entered = [key for key in financing_keys if v.get(key) is not None]
    mortgage = ZERO
    loan = ZERO
    down = None
    financing_ok = True
    if not entered:
        v.assumptions.append("No financing entered: treated as an all-cash purchase (no mortgage).")
        if price is not None:
            down = price
    elif len(entered) < len(financing_keys) and v.get("down_payment_percent") != HUNDRED:
        financing_ok = False
    if entered and financing_ok:
        if price is None:
            financing_ok = False
        else:
            down_pct = v.get("down_payment_percent")
            down = price * down_pct / HUNDRED
            loan = price - down
            if loan > 0:
                mortgage = monthly_payment(loan, v.get("interest_rate"), v.get("loan_term_years"))

    metrics.append(
        _metric(
            "income",
            "Monthly rental income",
            gross,
            "money",
            "Monthly rent + Other monthly income",
            f"{money(rent)} + {money(other_income)} = {money(gross)}",
        )
    )
    metrics.append(
        _metric(
            "vacancy",
            "Vacancy allowance (per month)",
            vacancy,
            "money",
            "Monthly income × Vacancy %",
            f"{money(gross)} × {pct(vacancy_pct)} = {money(vacancy)}",
        )
    )
    metrics.append(
        _metric(
            "expenses",
            "Operating expenses (per month)",
            expenses,
            "money",
            "Taxes + Insurance + HOA + Utilities + Management + Maintenance + CapEx + Other "
            "(percentages are of rent collected after vacancy)",
            " + ".join(money(amount) for _label, amount in expense_items) + f" = {money(expenses)}",
        )
    )
    if not financing_ok:
        need = v.missing(*financing_keys) + ([] if price is not None else v.missing("purchase_price"))
        metrics.append(
            _metric(
                "mortgage",
                "Mortgage payment (principal + interest)",
                None,
                "money",
                "Loan × r(1+r)^n ÷ ((1+r)^n − 1), r = monthly rate, n = months",
                missing=need,
            )
        )
    elif loan > 0:
        metrics.append(
            _metric(
                "mortgage",
                "Mortgage payment (principal + interest)",
                mortgage,
                "money",
                "Loan × r(1+r)^n ÷ ((1+r)^n − 1), r = monthly rate, n = months",
                f"Loan {money(loan)} at {pct(v.get('interest_rate'))} for {v.get('loan_term_years'):f} years = {money(mortgage)}/month",
            )
        )

    if financing_ok:
        cash_flow = noi_monthly - mortgage
        metrics.insert(
            0,
            _metric(
                "cash_flow",
                "Monthly cash flow",
                cash_flow,
                "money",
                "Net operating income (per month) − Mortgage payment",
                f"{money(noi_monthly)} − {money(mortgage)} = {money(cash_flow)}",
                primary=True,
                note="Negative: the rent doesn't cover the costs." if cash_flow < 0 else "",
            ),
        )
    else:
        cash_flow = None
        metrics.insert(
            0,
            _metric(
                "cash_flow",
                "Monthly cash flow",
                None,
                "money",
                "Net operating income (per month) − Mortgage payment",
                missing=v.missing(*financing_keys),
                primary=True,
            ),
        )
    metrics.insert(
        1,
        _metric(
            "noi_annual",
            "Net operating income (per year)",
            noi_annual,
            "money",
            "(Monthly income − Vacancy − Operating expenses) × 12 (mortgage not included)",
            f"({money(gross)} − {money(vacancy)} − {money(expenses)}) × 12 = {money(noi_annual)}",
            primary=True,
        ),
    )
    if price is not None and price > 0:
        cap = noi_annual / price * HUNDRED
        metrics.insert(
            2,
            _metric(
                "cap_rate",
                "Cap rate",
                cap,
                "percent",
                "Net operating income (per year) ÷ Purchase price × 100",
                f"{money(noi_annual)} ÷ {money(price)} × 100 = {pct(cap)}",
                primary=True,
            ),
        )
    else:
        metrics.insert(
            2,
            _metric(
                "cap_rate",
                "Cap rate",
                None,
                "percent",
                "Net operating income (per year) ÷ Purchase price × 100",
                missing=v.missing("purchase_price") or ["A purchase price above $0"],
                primary=True,
            ),
        )

    if cash_flow is not None and down is not None:
        repairs, closing = v.or_zero("repair_costs"), v.or_zero("closing_costs")
        cash_in = down + closing + repairs
        breakdown = [
            ("Down payment" if loan > 0 else "Purchase price (all cash)", down),
            ("Closing costs", closing),
            ("Repairs", repairs),
        ]
        if cash_in > 0:
            coc = cash_flow * 12 / cash_in * HUNDRED
            metrics.insert(
                3,
                _metric(
                    "coc",
                    "Cash-on-cash return",
                    coc,
                    "percent",
                    "Annual cash flow ÷ Cash invested × 100 (cash invested = down payment + closing + repairs)",
                    f"{money(cash_flow * 12)} ÷ {money(cash_in)} × 100 = {pct(coc)}",
                    primary=True,
                ),
            )
        else:
            metrics.insert(
                3,
                _metric(
                    "coc",
                    "Cash-on-cash return",
                    None,
                    "percent",
                    "Annual cash flow ÷ Cash invested × 100",
                    note="No cash invested, so cash-on-cash return can't be calculated.",
                ),
            )
    else:
        metrics.insert(
            3,
            _metric(
                "coc",
                "Cash-on-cash return",
                None,
                "percent",
                "Annual cash flow ÷ Cash invested × 100",
                missing=v.missing("purchase_price", *financing_keys) or ["Financing details"],
            ),
        )
    expense_breakdown = [(label + " (per month)", amount) for label, amount in expense_items]
    return {
        "metrics": metrics,
        "breakdown": breakdown,
        "expense_breakdown": expense_breakdown,
        "assumptions": v.assumptions,
        "definitions": ["Cap rate uses the purchase price. Net operating income doesn't include the mortgage."],
    }


def _percent_of(base, rate):
    return base * rate / HUNDRED


def analyze_novation(values):
    v = _Inputs(values)
    sale, contract = v.get("sale_price"), v.get("contract_price")
    repairs, closing, other = v.or_zero("repair_costs"), v.or_zero("seller_closing_costs"), v.or_zero("other_costs")
    rate = v.get("commission_percent") if v.get("commission_percent") is not None else ZERO
    months, monthly = v.or_zero("holding_months"), v.or_zero("monthly_holding")
    holding = months * monthly
    metrics, breakdown = [], []
    if sale is not None and contract is not None:
        commission = _percent_of(sale, rate)
        costs = repairs + commission + closing + holding + other
        profit = sale - costs - contract
        breakdown = [
            ("Owed to the seller", contract),
            ("Light repairs / clean-up", repairs),
            ("Agent commission", commission),
            ("Closing and title", closing),
            ("Holding while it's listed", holding),
            ("Other", other),
        ]
        metrics.append(
            _metric(
                "profit",
                "Your novation profit",
                profit,
                "money",
                "Sale price − repairs − commission − closing − holding − other − what you owe the seller",
                f"{money(sale)} − {money(repairs)} − {money(commission)} − {money(closing)} − {money(holding)} − "
                f"{money(other)} − {money(contract)} = {money(profit)}",
                primary=True,
                note="A loss: wholesaling (or walking away) is better." if profit < 0 else "",
            )
        )
        metrics.append(
            _metric(
                "commission_amount",
                "Agent commission",
                commission,
                "money",
                "Sale price × commission %",
                f"{money(sale)} × {pct(rate)} = {money(commission)}",
            )
        )
        buyer = v.get("cash_buyer_price")
        if buyer is not None:
            fee = buyer - contract
            metrics.append(
                _metric(
                    "wholesale_fee",
                    "If you wholesale it instead",
                    fee,
                    "money",
                    "What a cash buyer would pay − what you owe the seller",
                    f"{money(buyer)} − {money(contract)} = {money(fee)}",
                    primary=True,
                )
            )
            better = profit - fee
            metrics.append(
                _metric(
                    "difference",
                    "Novation vs. wholesale",
                    better,
                    "money",
                    "Novation profit − wholesale fee",
                    f"{money(profit)} − {money(fee)} = {money(better)}",
                    primary=True,
                    note=(
                        "Novation nets more, but takes longer (months on the market)."
                        if better > 0
                        else "Wholesaling nets as much or more, and it's faster."
                    ),
                )
            )
    else:
        metrics.append(
            _metric(
                "profit",
                "Your novation profit",
                None,
                "money",
                "Sale price − costs − what you owe the seller",
                missing=v.missing("sale_price", "contract_price"),
                primary=True,
            )
        )
    return {
        "metrics": metrics,
        "breakdown": breakdown,
        "assumptions": v.assumptions,
        "definitions": [
            "A novation: you and the seller replace your contract with a novation agreement, you fix the "
            "house up a little and list it with an agent, the seller gets the price you agreed and you "
            "keep the rest. Have a local real estate attorney look at the agreement."
        ],
    }


def analyze_listing(values):
    v = _Inputs(values)
    sale = v.get("sale_price")
    rate = v.get("commission_percent") if v.get("commission_percent") is not None else ZERO
    closing, payoff = v.or_zero("seller_closing_costs"), v.or_zero("mortgage_payoff")
    concessions, taxes = v.or_zero("concessions"), v.or_zero("taxes_fees")
    if sale is None:
        return {
            "metrics": [
                _metric(
                    "net",
                    "The seller walks away with",
                    None,
                    "money",
                    "Sale price − every cost",
                    missing=v.missing("sale_price"),
                    primary=True,
                )
            ],
            "breakdown": [],
            "assumptions": v.assumptions,
            "definitions": [],
        }
    commission = _percent_of(sale, rate)
    costs = commission + closing + payoff + concessions + taxes
    net = sale - costs
    return {
        "metrics": [
            _metric(
                "net",
                "The seller walks away with",
                net,
                "money",
                "Sale price − commission − closing − mortgage payoff − concessions − taxes and fees",
                f"{money(sale)} − {money(commission)} − {money(closing)} − {money(payoff)} − {money(concessions)} − {money(taxes)} = {money(net)}",
                primary=True,
                note="Underwater: they'd owe money at closing." if net < 0 else "",
            ),
            _metric(
                "commission_amount",
                "Agent commission",
                commission,
                "money",
                "Sale price × commission %",
                f"{money(sale)} × {pct(rate)} = {money(commission)}",
            ),
            _metric("total_costs", "Total costs of selling", costs, "money", "Everything taken out of the sale price"),
        ],
        "breakdown": [
            ("Agent commission", commission),
            ("Closing and title", closing),
            ("Mortgage payoff", payoff),
            ("Repairs or concessions", concessions),
            ("Taxes and fees", taxes),
        ],
        "assumptions": v.assumptions,
        "definitions": ["Estimates only: the title company's settlement statement has the real numbers."],
    }


def analyze_asis(values):
    v = _Inputs(values)
    offer, sale = v.get("cash_offer"), v.get("sale_price")
    cash_closing, payoff = v.or_zero("cash_closing_costs"), v.or_zero("mortgage_payoff")
    repairs, closing = v.or_zero("repair_costs"), v.or_zero("seller_closing_costs")
    rate = v.get("commission_percent") if v.get("commission_percent") is not None else ZERO
    months, monthly = v.or_zero("holding_months"), v.or_zero("monthly_holding")
    metrics = []
    as_is = list_net = None
    if offer is not None:
        as_is = offer - cash_closing - payoff
        metrics.append(
            _metric(
                "as_is",
                "Sell as-is to a cash buyer",
                as_is,
                "money",
                "Cash offer − closing − mortgage payoff",
                f"{money(offer)} − {money(cash_closing)} − {money(payoff)} = {money(as_is)}",
                primary=True,
                note="Fast, no repairs, no showings.",
            )
        )
    if sale is not None:
        commission, holding = _percent_of(sale, rate), months * monthly
        list_net = sale - repairs - commission - closing - holding - payoff
        metrics.append(
            _metric(
                "list_net",
                "Fix it up and list it",
                list_net,
                "money",
                "Sale price − repairs − commission − closing − holding − mortgage payoff",
                f"{money(sale)} − {money(repairs)} − {money(commission)} − {money(closing)} − {money(holding)} − {money(payoff)} = {money(list_net)}",
                primary=True,
                note=f"Takes about {months:g} months on the market." if months else "",
            )
        )
    if as_is is not None and list_net is not None:
        metrics.append(
            _metric(
                "difference",
                "Listing nets this much more",
                list_net - as_is,
                "money",
                "Fix and list − as-is",
                f"{money(list_net)} − {money(as_is)} = {money(list_net - as_is)}",
                primary=True,
                note="Selling as-is nets as much or more." if list_net <= as_is else "",
            )
        )
    if not metrics:
        metrics.append(
            _metric(
                "as_is",
                "Sell as-is to a cash buyer",
                None,
                "money",
                "Cash offer − costs",
                missing=v.missing("cash_offer", "sale_price"),
                primary=True,
            )
        )
    return {
        "metrics": metrics,
        "breakdown": [],
        "assumptions": v.assumptions,
        "definitions": ["Show this to a seller to compare a quick cash sale with fixing up and listing."],
    }


def analyze_commission(values):
    v = _Inputs(values)
    sale = v.get("sale_price")
    rate = v.get("commission_percent") if v.get("commission_percent") is not None else ZERO
    split = v.get("brokerage_split_percent") if v.get("brokerage_split_percent") is not None else ZERO
    fees = v.or_zero("agent_fees")
    if sale is None:
        return {
            "metrics": [
                _metric(
                    "take_home",
                    "You take home",
                    None,
                    "money",
                    "Commission − brokerage share − fees",
                    missing=v.missing("sale_price"),
                    primary=True,
                )
            ],
            "breakdown": [],
            "assumptions": v.assumptions,
            "definitions": [],
        }
    gross = _percent_of(sale, rate)
    brokerage = _percent_of(gross, split)
    take_home = gross - brokerage - fees
    return {
        "metrics": [
            _metric(
                "take_home",
                "You take home",
                take_home,
                "money",
                "Commission − brokerage's share − your fees",
                f"{money(gross)} − {money(brokerage)} − {money(fees)} = {money(take_home)}",
                primary=True,
            ),
            _metric(
                "gross",
                "Commission",
                gross,
                "money",
                "Sale price × commission %",
                f"{money(sale)} × {pct(rate)} = {money(gross)}",
            ),
            _metric(
                "brokerage",
                "Brokerage's share",
                brokerage,
                "money",
                "Commission × brokerage split %",
                f"{money(gross)} × {pct(split)} = {money(brokerage)}",
            ),
        ],
        "breakdown": [],
        "assumptions": v.assumptions,
        "definitions": [],
    }


def analyze_payment(values):
    v = _Inputs(values)
    price = v.get("purchase_price")
    down = v.get("down_payment_percent") if v.get("down_payment_percent") is not None else ZERO
    rate, years = v.get("interest_rate"), v.get("loan_term_years")
    if price is None or rate is None or years is None:
        return {
            "metrics": [
                _metric(
                    "monthly",
                    "Monthly payment",
                    None,
                    "money",
                    "Loan payment + taxes + insurance + HOA",
                    missing=v.missing("purchase_price", "interest_rate", "loan_term_years"),
                    primary=True,
                )
            ],
            "breakdown": [],
            "assumptions": v.assumptions,
            "definitions": [],
        }
    down_cash = _percent_of(price, down)
    loan = price - down_cash
    principal = monthly_payment(loan, rate, years)
    taxes, insurance, hoa = (
        v.or_zero("property_tax_annual") / 12,
        v.or_zero("insurance_annual") / 12,
        v.or_zero("hoa_monthly"),
    )
    total = principal + taxes + insurance + hoa
    return {
        "metrics": [
            _metric(
                "monthly",
                "Monthly payment",
                total,
                "money",
                "Principal and interest + taxes + insurance + HOA",
                f"{money(principal)} + {money(taxes)} + {money(insurance)} + {money(hoa)} = {money(total)}",
                primary=True,
            ),
            _metric("principal", "Principal and interest", principal, "money", "Standard fixed-rate loan payment"),
            _metric(
                "loan",
                "Loan amount",
                loan,
                "money",
                "Price − down payment",
                f"{money(price)} − {money(down_cash)} = {money(loan)}",
            ),
            _metric(
                "down",
                "Down payment",
                down_cash,
                "money",
                "Price × down payment %",
                f"{money(price)} × {pct(down)} = {money(down_cash)}",
            ),
        ],
        "breakdown": [],
        "assumptions": v.assumptions,
        "definitions": [],
    }


def remaining_balance(loan, annual_rate_percent, years, months_paid):
    payment = monthly_payment(loan, annual_rate_percent, years)
    rate = annual_rate_percent / HUNDRED / 12
    if rate == 0:
        return max(loan - payment * months_paid, ZERO)
    growth = (1 + rate) ** months_paid
    return max(loan * growth - payment * (growth - 1) / rate, ZERO)


def analyze_sellerfinance(values):
    """Seller financing: the seller is the bank. You pay a down payment, then monthly payments to the seller."""
    v = _Inputs(values)
    price, years = v.get("purchase_price"), v.get("loan_term_years")
    rate = v.get("interest_rate") if v.get("interest_rate") is not None else ZERO
    down = v.or_zero("sf_down_payment")
    definitions = [
        "Seller financing: instead of a bank loan, the seller lets you pay the price over time, with "
        "monthly payments to them. A balloon means the rest is due in one payment after that many years "
        "(usually by refinancing or selling).",
        "Rules for seller-financed deals differ by state and some have strict rules for homes people live "
        "in. Have a local real estate attorney or title company write the paperwork.",
    ]
    if price is None or years is None:
        return {
            "metrics": [
                _metric(
                    "monthly",
                    "Your monthly payment to the seller",
                    None,
                    "money",
                    "Standard loan payment on (price − down payment)",
                    missing=v.missing("purchase_price", "loan_term_years"),
                    primary=True,
                )
            ],
            "breakdown": [],
            "assumptions": v.assumptions,
            "definitions": definitions,
        }
    loan = max(price - down, ZERO)
    payment = monthly_payment(loan, rate, years)
    term_months = int(years * 12)
    balloon_years = v.get("balloon_years")
    balloon_months = int(balloon_years * 12) if balloon_years else 0
    metrics = [
        _metric(
            "monthly",
            "Your monthly payment to the seller",
            payment,
            "money",
            "Standard loan payment on (price − down payment) at the seller's rate",
            f"{money(loan)} at {pct(rate)} over {years:g} years = {money(payment)} a month",
            primary=True,
            note="0% interest: the payment is just the price spread over the months." if rate == 0 and loan else "",
        ),
        _metric(
            "loan",
            "Amount the seller carries",
            loan,
            "money",
            "Price − down payment",
            f"{money(price)} − {money(down)} = {money(loan)}",
        ),
    ]
    repairs, closing = v.or_zero("repair_costs"), v.or_zero("closing_costs")
    cash_in = down + repairs + closing
    metrics.append(
        _metric(
            "cash_needed",
            "Cash you need up front",
            cash_in,
            "money",
            "Down payment + repairs + closing costs",
            f"{money(down)} + {money(repairs)} + {money(closing)} = {money(cash_in)}",
        )
    )
    rent = v.get("monthly_rent")
    taxes, insurance = v.or_zero("property_tax_annual") / 12, v.or_zero("insurance_annual") / 12
    other = v.or_zero("other_expenses_monthly")
    breakdown = []
    if rent is not None:
        flow = rent - payment - taxes - insurance - other
        breakdown = [
            ("Payment to the seller", payment),
            ("Property tax", taxes),
            ("Insurance", insurance),
            ("Other", other),
        ]
        metrics.append(
            _metric(
                "cash_flow",
                "Monthly cash flow if you rent it out",
                flow,
                "money",
                "Rent − payment to the seller − taxes − insurance − other",
                f"{money(rent)} − {money(payment)} − {money(taxes)} − {money(insurance)} − {money(other)} = {money(flow)}",
                primary=True,
                note="Negative: the rent doesn't cover the payment." if flow < 0 else "",
            )
        )
    if balloon_months and balloon_months < term_months:
        balloon = remaining_balance(loan, rate, years, balloon_months)
        paid = down + payment * balloon_months + balloon
        metrics.append(
            _metric(
                "balloon",
                f"Balloon due after {balloon_years:g} years",
                balloon,
                "money",
                "What's still owed when the balloon comes due",
                note="Plan how you'll pay it: refinance or sell before then.",
            )
        )
    else:
        paid = down + payment * term_months
    metrics.append(
        _metric(
            "total_paid",
            "Total the seller receives",
            paid,
            "money",
            "Down payment + every monthly payment"
            + (" + the balloon" if balloon_months and balloon_months < term_months else ""),
        )
    )
    offer = v.get("cash_offer")
    if offer is not None:
        more = price - offer
        metrics.append(
            _metric(
                "vs_cash",
                "Price vs. your cash offer",
                more,
                "money",
                "Seller-financed price − cash offer",
                f"{money(price)} − {money(offer)} = {money(more)}",
                primary=True,
                note="Your cash offer is as high as this price: seller financing isn't helping here."
                if more <= 0
                else "",
            )
        )
    return {"metrics": metrics, "breakdown": breakdown, "assumptions": v.assumptions, "definitions": definitions}


ANALYZERS = {
    "sellerfinance": analyze_sellerfinance,
    "flip": analyze_flip,
    "wholesale": analyze_wholesale,
    "rental": analyze_rental,
    "novation": analyze_novation,
    "listing": analyze_listing,
    "asis": analyze_asis,
    "commission": analyze_commission,
    "payment": analyze_payment,
}


def analyze(analysis_type, raw_inputs):
    """Validate and calculate. Returns {"type", "values", "errors", "metrics", "breakdown", "assumptions", ...}."""
    if analysis_type not in ANALYZERS:
        analysis_type = "flip"
    values, errors = parse_inputs(analysis_type, raw_inputs)
    clean = {key: value for key, value in values.items() if key not in errors}
    result = ANALYZERS[analysis_type](clean)
    result.update({"type": analysis_type, "values": values, "errors": errors})
    result.setdefault("expense_breakdown", [])
    return result


# "What if?": the main result when the after-repair value (rent, for rentals) and the
# repairs come in different from the estimate.
SENSITIVITY_ROWS = [-10, -5, 0, 5]
SENSITIVITY_COLUMNS = [0, 10, 20]


def _scaled(raw_inputs, field, percent):
    value = parse_number(raw_inputs.get(field, ""))
    if value is None or percent == 0:
        return raw_inputs.get(field, "")
    return str(value * (HUNDRED + Decimal(percent)) / HUNDRED)


def sensitivity(analysis_type, raw_inputs):
    """{"metric", "row_field", "columns", "rows": [{"label", "cells": [{"value", "display", "negative", "base"}]}]}
    or None when the main numbers aren't filled in yet."""
    base = analyze(analysis_type, raw_inputs)
    primary = next((m for m in base["metrics"] if m.get("primary") and m["value"] is not None), None)
    if analysis_type == "sellerfinance":
        return None  # no ARV or repairs drive the result
    row_field = "monthly_rent" if analysis_type == "rental" else "arv"
    if primary is None or parse_number(raw_inputs.get(row_field, "")) is None:
        return None
    rows = []
    for row_pct in SENSITIVITY_ROWS:
        cells = []
        for col_pct in SENSITIVITY_COLUMNS:
            changed = dict(raw_inputs)
            changed[row_field] = _scaled(raw_inputs, row_field, row_pct)
            changed["repair_costs"] = _scaled(raw_inputs, "repair_costs", col_pct)
            metric = next((m for m in analyze(analysis_type, changed)["metrics"] if m["key"] == primary["key"]), None)
            value = metric["value"] if metric else None
            cells.append(
                {
                    "value": value,
                    "negative": value is not None and value < 0,
                    "base": row_pct == 0 and col_pct == 0,
                    "display": "—" if value is None else money(value) if primary["kind"] == "money" else pct(value),
                }
            )
        rows.append(
            {"label": "As entered" if row_pct == 0 else f"{'+' if row_pct > 0 else '−'}{abs(row_pct)}%", "cells": cells}
        )
    return {
        "metric": primary["label"],
        "row_field": "Rent" if analysis_type == "rental" else "ARV",
        "columns": [
            "As entered" if sensitivity_column == 0 else f"+{sensitivity_column}%"
            for sensitivity_column in SENSITIVITY_COLUMNS
        ],
        "rows": rows,
    }
