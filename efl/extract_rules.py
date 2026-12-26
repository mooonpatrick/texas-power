"""Regex baseline. Anything it cannot find stays null."""
import re

import pdfplumber

from efl.schema import EflTerms, EnergyTier, UsageCredit

NUM = r"(\d[\d,]*(?:\.\d+)?)"
# Matches "7.0¢", "11.44 ¢ per kWh" and "$0.0729 per kWh"
PER_KWH = rf"(?:{NUM}\s*¢(?:\s*(?:/|per)\s*kWh)?|\$\s*{NUM}\s*(?:/|per)\s*kWh)"
PER_MONTH = rf"(?:\$\s*{NUM}|{NUM}\s*\$)\s*(?:/|per)\s*(?:bill(?:ing)?\s*)?(?:month|cycle)"
DELIVERY = r"(?:TDU|TDSP|Delivery|Centerpoint|Oncor|AEP|TNMP|LP&L)[^\n¢$]{0,40}?Charges?"


def read_text(pdf_path):
    with pdfplumber.open(pdf_path) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


def _number(text):
    return float(text.replace(",", ""))


def _cents(match):
    cents, dollars = match.groups()[-2:]
    return _number(cents) if cents else round(_number(dollars) * 100, 6)


def _usd(match):
    return next(_number(g) for g in match.groups() if g)


def _find(pattern, text, convert):
    match = re.search(pattern, text, re.I)
    return convert(match) if match else None


def _stated_prices(text):
    match = re.search(rf"Average\s+price[^\n]*?{NUM}\s*¢?\s+{NUM}\s*¢?\s+{NUM}\s*¢?\s*$", text, re.I | re.M)
    return [_number(g) for g in match.groups()] if match else [None] * 3


def _credits(text):
    found = []
    for line in re.split(r"\n|(?<=\.)\s", text):
        if not re.search(r"credit", line, re.I):
            continue
        amount = re.search(rf"\$\s*{NUM}|{NUM}\s*\$", line)
        inclusive = re.search(rf"(?:>=|≥|equal or greater than|at least)\s*{NUM}\s*kWh", line, re.I)
        exclusive = re.search(rf"(?:exceeds|greater than|more than|>)\s*{NUM}\s*kWh", line, re.I)
        if amount and (inclusive or exclusive):
            threshold = int(_number((inclusive or exclusive).group(1)))
            found.append(UsageCredit(amount_usd=_usd(amount), max_kwh=None,
                                     min_kwh=threshold if inclusive else threshold + 1))
    return found


def extract_terms(text) -> EflTerms:
    prices = _stated_prices(text)
    energy = _find(rf"Energy\s+Charge:?\s*{PER_KWH}", text, _cents)
    min_fee = re.search(rf"Minimum\s+Usage\s+Fee\s+of\s+\$\s*{NUM}.*?less\s+than\s+{NUM}\s*kWh", text, re.I | re.S)
    fee_text = re.search(r"(?:terminat\w*\s+fee|exit\s+fee).{0,500}", text, re.I | re.S)
    fee_text = fee_text.group(0) if fee_text else ""
    flat_fee = _find(rf"\$\s*{NUM}", fee_text, _usd)
    per_month_fee = _find(
        rf"^[^$]*\$\s*{NUM}\s*(?:\([^)]*\)\s*)?(?:per|for\s+each|multiplied\s+by)[^.$]{{0,40}}month",
        fee_text, _usd)
    return EflTerms(
        base_charge_usd=_find(rf"Base\s+(?:Monthly\s+)?(?:Charge|Fee):?\s*\$\s*{NUM}", text, _usd),
        energy_tiers=None if energy is None else [EnergyTier(from_kwh=0, to_kwh=None, cents_per_kwh=energy)],
        delivery_fixed_usd=_find(rf"{DELIVERY}[^\n¢$]*?(?:{NUM}\s*¢\s*per\s*kWh\s*)?{PER_MONTH}", text,
                                 lambda m: next(_number(g) for g in m.groups()[1:] if g)),
        delivery_cents_per_kwh=_find(rf"{DELIVERY}[^\n¢]*?{PER_KWH}", text, _cents),
        delivery_included_in_energy=None,
        usage_credits=_credits(text),
        min_usage_fee_usd=_number(min_fee.group(1)) if min_fee else None,
        min_usage_fee_below_kwh=_number(min_fee.group(2)) if min_fee else None,
        stated_avg_cents_500=prices[0],
        stated_avg_cents_1000=prices[1],
        stated_avg_cents_2000=prices[2],
        term_months=_find(rf"Contract\s+Term:?\s*{NUM}\s*month", text, lambda m: int(_number(m.group(1)))),
        termination_fee_usd=None if per_month_fee is not None else flat_fee,
        termination_fee_per_month_usd=per_month_fee,
    )
