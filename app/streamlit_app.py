"""Compare advertised and actual costs of Texas electricity plans at any monthly usage."""
import json
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from efl.flat_rank import rank_plans, ranked_plans
from efl.verify import monthly_cost

MIN_KWH, MAX_KWH = 100, 3000
# EIA: 2020 household survey (US, kWh a year / 12) and 2024 average monthly use (Texas), rounded to the slider step
TYPICAL_KWH = {"Apartment": 510, "One person": 600, "Texas average": 1100}
FULL_YEAR, SHORT = "12 months or more", "Under 12 months"
LINE, INK = "#B84A0B", "#17323D"
MAX_WIDTH = 1200


def ordinal(n):
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def name(plan):
    return f"{plan['company']} {plan['product']}"


def headline(rows, kwh):
    leaders = [row for row in rows if row["advertised_rank"] == 1]
    usage = f"At {kwh:,} kWh a month"
    price = f"{leaders[0]['advertised_cents_1000']:.1f}¢"
    if len(leaders) == 1:
        # Non-breaking spaces keep the rank and the last words together
        return (f"{usage}, the plan with the lowest advertised price ({name(leaders[0])}, {price}) "
                f"ranks {ordinal(leaders[0]['cost_rank'])}\u00a0of\u00a0{len(rows)} by\u00a0yearly\u00a0cost.")
    ranks = " and ".join(f"{name(row)} ({ordinal(row['cost_rank'])})" for row in leaders)
    return (f"{usage}, the {len(leaders)} plans tied for the lowest advertised price ({price}) "
            f"rank as follows among {len(rows)} by yearly cost: {ranks}.")


def extra_cost(rows):
    """Yearly cost above the cheapest plan, for the plans with the lowest advertised price."""
    cheapest = rows[0]["annual_cost_usd"]
    extra = [row["annual_cost_usd"] - cheapest for row in rows if row["advertised_rank"] == 1]
    low, high = min(extra), max(extra)
    if high < 0.5:
        return "It is also the cheapest plan at this usage." if len(extra) == 1 else "They are also the cheapest at this usage."
    amount = f"${high:,.0f}" if high - low < 0.5 else f"${low:,.0f} to ${high:,.0f}"
    return f"That is **{amount} more a year** than the cheapest plan.".replace("$", "\\$")


def use_typical_kwh():
    if st.session_state["home"]:
        st.session_state["kwh"] = TYPICAL_KWH[st.session_state["home"]]


def match_typical_home():
    st.session_state["home"] = next((home for home, k in TYPICAL_KWH.items() if k == st.session_state["kwh"]), None)


def bill_chart(terms, kwh):
    curve = pd.DataFrame({"kwh": range(MIN_KWH, MAX_KWH + 1)})
    curve["bill"] = [monthly_cost(terms, k) for k in curve["kwh"]]
    x = alt.X("kwh:Q", title="Monthly usage (kWh)", scale=alt.Scale(domain=[MIN_KWH, MAX_KWH], nice=False),
              axis=alt.Axis(values=[MIN_KWH, *range(500, MAX_KWH + 1, 500)], format=",d"))
    y = alt.Y("bill:Q", title="Monthly bill (USD)", axis=alt.Axis(format="$,.0f"))
    tooltip = [alt.Tooltip("kwh:Q", title="kWh", format=","), alt.Tooltip("bill:Q", title="Bill", format="$,.2f")]
    line = alt.Chart(curve).mark_line(color=LINE, strokeWidth=2).encode(x=x, y=y)

    hover = alt.selection_point(fields=["kwh"], nearest=True, on="pointermove", empty=False)
    targets = alt.Chart(curve).mark_point(size=80, filled=True, color=LINE).encode(
        x=x, y=y, tooltip=tooltip, opacity=alt.condition(hover, alt.value(1), alt.value(0))).add_params(hover)

    usage = pd.DataFrame({"kwh": [kwh], "label": [f"Your usage: {kwh:,} kWh"]})
    # Keep the label inside the plot when the slider is near the right edge
    side = {"align": "right", "dx": -5} if kwh > (MIN_KWH + MAX_KWH) / 2 else {"align": "left", "dx": 5}
    rule = alt.Chart(usage).mark_rule(color=INK, strokeWidth=1.5, strokeDash=[6, 4]).encode(x=x)
    rule_label = alt.Chart(usage).mark_text(color=INK, fontSize=12, baseline="top", **side).encode(
        x=x, y=alt.value(2), text="label")

    layers = [line, rule, rule_label, targets]
    if not terms.usage_credits:
        return alt.layer(*layers).properties(height=380)

    edge = curve[curve["kwh"].isin([999, 1000])]
    before, after = edge["bill"]
    drop = f"\n-${before - after:,.2f}" if after < before else ""
    labels = (
        (999, f"999 kWh: ${before:,.2f}", {"align": "center" if drop else "right", "baseline": "bottom", "dy": -9}),
        (1000, f"1,000 kWh: ${after:,.2f}{drop}", {"align": "left", "baseline": "top", "dx": 7, "dy": 5}),
    )
    for level, label, place in labels:
        point = edge[edge["kwh"] == level].assign(label=label)
        layers.append(alt.Chart(point).mark_point(size=70, filled=True, color=LINE, opacity=1).encode(
            x=x, y=y, tooltip=tooltip))
        layers.append(alt.Chart(point).mark_text(color=INK, fontSize=13, fontWeight="bold", lineBreak="\n", **place).encode(
            x=x, y=y, text="label"))
    return alt.layer(*layers).properties(height=380)


st.set_page_config(page_title="Texas Electricity Plan Analyzer", layout="wide")
content = json.loads((ROOT / "app" / "plans.json").read_text(encoding="utf-8"))
plans = ranked_plans(content)

with st.container(horizontal_alignment="center"), st.container(width=MAX_WIDTH):
    left, right = st.columns([2, 3], gap="large", vertical_alignment="center")
    with left:
        st.title("Texas Electricity Plan Analyzer")
        summary = st.container()
        st.session_state.setdefault("home", "One person")
        st.session_state.setdefault("kwh", TYPICAL_KWH["One person"])
        st.pills("Typical home", list(TYPICAL_KWH), key="home", on_change=use_typical_kwh)
        kwh = st.slider("kWh used every month", MIN_KWH, MAX_KWH, step=10, key="kwh", on_change=match_typical_home)
        term = st.radio("Contract length", [FULL_YEAR, SHORT], horizontal=True)
        rows = rank_plans([plan for plan in plans if plan["is_full_year"] == (term == FULL_YEAR)], kwh)
        summary.subheader(headline(rows, kwh))
        summary.write(extra_cost(rows))

    with right:
        options = {plan["plan_id"]: plan for plan in sorted(rows, key=lambda r: (r["advertised_rank"], name(r)))}
        selected = st.selectbox("Plan, lowest advertised price first", options, format_func=lambda i: name(options[i]))
        terms = options[selected]["terms"]
        if not terms.usage_credits:
            st.write("This plan has no usage credit.")
        st.altair_chart(bill_chart(terms, kwh), width="stretch")
        if terms.signup_fee_usd:
            st.caption(f"The yearly cost also includes a one-time sign-up fee of ${terms.signup_fee_usd:,.2f}.")

    st.dataframe(
        pd.DataFrame({
            "Actual rank": [row["cost_rank"] for row in rows],
            "Company": [row["company"] for row in rows],
            "Plan": [row["product"] for row in rows],
            "Term (months)": [row["terms"].term_months for row in rows],
            "Advertised price": [row["advertised_cents_1000"] for row in rows],
            "Advertised rank": [row["advertised_rank"] for row in rows],
            "Cost per year": [row["annual_cost_usd"] for row in rows],
            "Above cheapest": [row["annual_cost_usd"] - rows[0]["annual_cost_usd"] for row in rows],
        }),
        hide_index=True,
        width="stretch",
        column_config={
            "Actual rank": st.column_config.NumberColumn(width=85),
            "Company": st.column_config.TextColumn(width=190),
            "Plan": st.column_config.TextColumn(width=235),
            "Term (months)": st.column_config.NumberColumn(width=100),
            "Advertised rank": st.column_config.NumberColumn(width=115),
            "Advertised price": st.column_config.NumberColumn(width=115, format="%.1f¢", help="Average price per kWh at 1,000 kWh"),
            "Cost per year": st.column_config.NumberColumn(width=95, format="dollar", help="12 months at the usage above"),
            "Above cheapest": st.column_config.NumberColumn(width=115, format="dollar", help="Yearly cost above the cheapest plan"),
        },
    )
    if term == SHORT:
        st.caption("The price after a short contract ends is unknown. The yearly cost assumes it stays the same.")

    st.header("Limits")
    total, left_out = len(content["plans"]), len(content["plans"]) - len(plans)
    st.markdown(f"""
- Claude read the prices from the PDFs. A person then compared all {total} labels with the PDFs and found no wrong values.
- The termination fees of five plans were not checked: Energy Texas No Bull 12, Rhythm Digital Choice 12, Budget Power Prime 12, Gexa Energy Gexa Choice Plus 12 and Chariot Energy GridPlus 12.
- The {total} labels are a sample from the CenterPoint area, collected on {content['collected']}, not the whole market.
- {len(plans)} plans passed the price check and are ranked. The other {left_out} are left out.
- Payless Power's labels describe a fixed price product and also say "The price may change at the sole discretion of Payless Power."
- This page does not show conditions such as required autopay, new customers only or online-only sign-up. Check the label before signing up.
- Taxes are not included.
- Typical usage is from the U.S. Energy Information Administration: [apartments in buildings with five or more units and one-person homes](https://www.eia.gov/consumption/residential/data/2020/c&e/pdf/ce2.1.pdf) are U.S. averages for 2020, and the [Texas average](https://www.eia.gov/electricity/sales_revenue_price/pdf/table_5A.pdf) is for 2024. Real usage changes by month, while this page uses the same amount every month.
- Every plan uses the same delivery rates: \\${content['delivery_fixed_usd']:.2f} a month plus {content['delivery_cents_per_kwh']}¢ per kWh. Autopay credits are included.
""")
