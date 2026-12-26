"""Recompute average prices from extracted terms and compare them with the label."""
from efl.schema import EflTerms

USAGE_LEVELS = (500, 1000, 2000)
# Labels print one decimal, so a correct price can be off by half of the last digit.
TOLERANCE_CENTS = 0.05
EPSILON = 1e-6
# Labels with a sign-up fee say their average prices include 1/12 of it
SIGNUP_FEE_SHARE = 1 / 12


def monthly_cost(terms: EflTerms, kwh: float) -> float | None:
    """Bill in USD before taxes and one-time fees, with autopay on. None if a required price is missing."""
    if not terms.energy_tiers:
        return None
    if not terms.delivery_included_in_energy and None in (
            terms.delivery_fixed_usd, terms.delivery_cents_per_kwh):
        return None

    covered = 0.0
    energy_cents = 0.0
    for tier in terms.energy_tiers:
        upper = kwh if tier.to_kwh is None else min(kwh, tier.to_kwh)
        used = max(0.0, upper - tier.from_kwh)
        covered += used
        energy_cents += used * tier.cents_per_kwh
    if abs(covered - kwh) > EPSILON:
        return None

    cost = energy_cents / 100 + (terms.base_charge_usd or 0)
    cost += (terms.delivery_fixed_usd or 0) + kwh * (terms.delivery_cents_per_kwh or 0) / 100
    cost -= terms.autopay_credit_usd or 0
    for credit in terms.usage_credits:
        if kwh >= credit.min_kwh and (credit.max_kwh is None or kwh <= credit.max_kwh):
            cost -= credit.amount_usd
    if terms.min_usage_fee_usd:
        if terms.min_usage_fee_below_kwh is None:
            return None
        if kwh < terms.min_usage_fee_below_kwh:
            cost += terms.min_usage_fee_usd
    return cost


def verify(terms: EflTerms, listed_cents: dict[int, float] | None = None) -> dict:
    """listed_cents holds Power to Choose prices, a check independent of the extraction."""
    levels, reasons = {}, []
    for kwh in USAGE_LEVELS:
        stated = getattr(terms, f"stated_avg_cents_{kwh}")
        cost = monthly_cost(terms, kwh)
        computed = None if cost is None else (cost + (terms.signup_fee_usd or 0) * SIGNUP_FEE_SHARE) / kwh * 100
        levels[kwh] = {"stated": stated, "computed": None if computed is None else round(computed, 4)}
        if stated is None:
            reasons.append(f"{kwh} kWh: stated price missing")
        if computed is None:
            reasons.append(f"{kwh} kWh: not enough terms to compute")
        if None not in (stated, computed) and abs(computed - stated) > TOLERANCE_CENTS + EPSILON:
            reasons.append(f"{kwh} kWh: computed {computed:.3f} vs stated {stated:.1f}")
        listed = (listed_cents or {}).get(kwh)
        if None not in (stated, listed) and abs(listed - stated) > TOLERANCE_CENTS + EPSILON:
            reasons.append(f"{kwh} kWh: listed {listed:.1f} vs stated {stated:.1f}")

    # An unstated base charge counts as zero; the price comparison shows whether that holds.
    assumed_zero = [f for f in ("base_charge_usd",) if getattr(terms, f) is None]
    return {"status": "needs_review" if reasons else "ok", "levels": levels,
            "reasons": reasons, "assumed_zero": assumed_zero}
