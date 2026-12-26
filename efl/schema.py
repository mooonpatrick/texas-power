from pydantic import BaseModel, Field


class UsageCredit(BaseModel):
    amount_usd: float
    min_kwh: int = Field(description="Lowest whole-kWh monthly usage that earns the credit")
    max_kwh: int | None = Field(description="Highest usage that earns it, null if no upper limit")


class EnergyTier(BaseModel):
    from_kwh: float = Field(description="Usage above which this rate starts, 0 for the first tier")
    to_kwh: float | None = Field(description="Usage up to which this rate applies, null if unlimited")
    cents_per_kwh: float


class EflTerms(BaseModel):
    """Prices as printed on one Electricity Facts Label. Null means not stated."""

    base_charge_usd: float | None = Field(description="Retailer base charge per month")
    energy_tiers: list[EnergyTier] | None = Field(description="One tier when the energy rate is flat")
    delivery_fixed_usd: float | None = Field(description="TDU/TDSP delivery charge per month")
    delivery_cents_per_kwh: float | None = Field(description="TDU/TDSP delivery charge per kWh")
    delivery_included_in_energy: bool | None = Field(
        description="True only if the label says delivery is bundled into the energy charge")
    usage_credits: list[UsageCredit] = Field(
        description="Automatic bill credits by usage. Credits that stack are separate entries")
    min_usage_fee_usd: float | None
    min_usage_fee_below_kwh: float | None = Field(description="Fee applies when usage is below this")
    stated_avg_cents_500: float | None
    stated_avg_cents_1000: float | None
    stated_avg_cents_2000: float | None
    term_months: int | None
    termination_fee_usd: float | None = Field(description="Flat early termination fee")
    termination_fee_per_month_usd: float | None = Field(
        description="Early termination fee charged per remaining month")
    # Not scored: the answers in evaluation/truth.csv do not cover these two
    autopay_credit_usd: float | None = Field(
        default=None, description="Monthly credit for automatic payment that the average prices include")
    signup_fee_usd: float | None = Field(
        default=None, description="One-time fee required to enroll that the average prices include a share of")
