"""Rank exported plans at the same kWh every month, without a database. Matches the dbt ranking."""
from efl.schema import EflTerms
from efl.verify import monthly_cost


def ranked_plans(content):
    """Plans that passed the price check, priced with the shared delivery rates."""
    shared = {key: content[key] for key in ("delivery_fixed_usd", "delivery_cents_per_kwh")}
    plans = []
    for plan in content["plans"]:
        if plan["status"] != "ok":
            continue
        terms = EflTerms(**plan["terms"])
        if not terms.delivery_included_in_energy:
            terms = terms.model_copy(update=shared)
        plans.append({**plan, "terms": terms, "is_full_year": (terms.term_months or 0) >= 12})
    return plans


def annual_cost(terms, kwh):
    month = monthly_cost(terms, kwh)
    return None if month is None else round(month * 12 + (terms.signup_fee_usd or 0), 2)


def _rank(value, values):
    return None if value is None else 1 + sum(v < value for v in values if v is not None)


def rank_plans(plans, kwh):
    """Ties share a rank. Pass only the plans that should be compared with each other."""
    costs = [annual_cost(plan["terms"], kwh) for plan in plans]
    prices = [plan["advertised_cents_1000"] for plan in plans]
    rows = [{**plan, "annual_cost_usd": cost, "cost_rank": _rank(cost, costs),
             "advertised_rank": _rank(plan["advertised_cents_1000"], prices)}
            for plan, cost in zip(plans, costs)]
    return sorted(rows, key=lambda r: (r["cost_rank"] is None, r["cost_rank"], r["company"], r["product"]))
