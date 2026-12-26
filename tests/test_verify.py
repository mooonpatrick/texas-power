import pytest

from efl.schema import EflTerms, EnergyTier, UsageCredit
from efl.verify import monthly_cost, verify


def make_terms(**overrides):
    values = dict(
        base_charge_usd=0, energy_tiers=[EnergyTier(from_kwh=0, to_kwh=None, cents_per_kwh=10)],
        delivery_fixed_usd=5, delivery_cents_per_kwh=5, delivery_included_in_energy=None,
        usage_credits=[], min_usage_fee_usd=None, min_usage_fee_below_kwh=None,
        stated_avg_cents_500=16.0, stated_avg_cents_1000=15.5, stated_avg_cents_2000=15.3,
        term_months=12, termination_fee_usd=None, termination_fee_per_month_usd=None)
    return EflTerms(**{**values, **overrides})


def test_correct_label_passes():
    assert verify(make_terms())["status"] == "ok"


@pytest.mark.parametrize("extra, stated", [
    ({"autopay_credit_usd": 5}, (15.0, 15.0, 15.0)),
    ({"signup_fee_usd": 60}, (17.0, 16.0, 15.5)),
])
def test_autopay_credit_and_signup_fee_count_in_the_average_price(extra, stated):
    prices = dict(zip(("stated_avg_cents_500", "stated_avg_cents_1000", "stated_avg_cents_2000"), stated))
    assert verify(make_terms(**extra, **prices))["status"] == "ok"
    assert verify(make_terms(**prices))["status"] == "needs_review"


def test_wrong_energy_rate_is_flagged():
    wrong = make_terms(energy_tiers=[EnergyTier(from_kwh=0, to_kwh=None, cents_per_kwh=11)])
    result = verify(wrong)
    assert result["status"] == "needs_review"
    assert len(result["reasons"]) == 3


@pytest.mark.parametrize("kwh, expected", [(999, 154.85), (1000, 30.0), (1999, 179.85), (2000, 165.0)])
def test_credits_apply_at_threshold_and_stack(kwh, expected):
    credits = [UsageCredit(amount_usd=125, min_kwh=1000, max_kwh=None),
               UsageCredit(amount_usd=15, min_kwh=2000, max_kwh=None)]
    assert monthly_cost(make_terms(usage_credits=credits), kwh) == pytest.approx(expected)


def test_credit_stops_above_its_upper_limit():
    credit = [UsageCredit(amount_usd=50, min_kwh=1000, max_kwh=1500)]
    assert monthly_cost(make_terms(usage_credits=credit), 1500) == pytest.approx(180)
    assert monthly_cost(make_terms(usage_credits=credit), 1501) == pytest.approx(230.15)


def test_tiered_energy_rate():
    tiers = [EnergyTier(from_kwh=0, to_kwh=1000, cents_per_kwh=10),
             EnergyTier(from_kwh=1000, to_kwh=None, cents_per_kwh=20)]
    assert monthly_cost(make_terms(energy_tiers=tiers), 1500) == pytest.approx(280)


def test_gap_between_tiers_is_not_computed():
    tiers = [EnergyTier(from_kwh=0, to_kwh=500, cents_per_kwh=10),
             EnergyTier(from_kwh=1000, to_kwh=None, cents_per_kwh=20)]
    assert monthly_cost(make_terms(energy_tiers=tiers), 2000) is None


def test_minimum_usage_fee_only_below_threshold():
    terms = make_terms(min_usage_fee_usd=9.95, min_usage_fee_below_kwh=400)
    assert monthly_cost(terms, 399) == pytest.approx(74.8)
    assert monthly_cost(terms, 400) == pytest.approx(65)


@pytest.mark.parametrize("field", ["energy_tiers", "delivery_fixed_usd", "delivery_cents_per_kwh"])
def test_missing_price_needs_review(field):
    assert verify(make_terms(**{field: None}))["status"] == "needs_review"


def test_bundled_delivery_can_be_computed():
    terms = make_terms(delivery_fixed_usd=None, delivery_cents_per_kwh=None, delivery_included_in_energy=True)
    assert monthly_cost(terms, 1000) == pytest.approx(100)


def test_missing_base_charge_is_reported_as_assumed_zero():
    result = verify(make_terms(base_charge_usd=None))
    assert result["status"] == "ok"
    assert result["assumed_zero"] == ["base_charge_usd"]


def test_listing_that_disagrees_with_label_is_flagged():
    assert verify(make_terms(), {500: 16.0, 1000: 14.5, 2000: 15.3})["status"] == "needs_review"
