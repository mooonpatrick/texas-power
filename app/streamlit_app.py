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
FULL_YEAR, SHORT = "12 months or more", "Under 12 months"
LINE = "#257de0"
MAX_WIDTH = "1100px"


def load_content():
    return json.loads((ROOT / "app" / "plans.json").read_text(encoding="utf-8"))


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
        return (f"{usage}, the plan with the lowest advertised price ({name(leaders[0])}, {price}) "
                f"actually ranks {ordinal(leaders[0]['cost_rank'])} of {len(rows)}.")
    ranks = " and ".join(f"{name(row)} ({ordinal(row['cost_rank'])})" for row in leaders)
    return (f"{usage}, the {len(leaders)} plans tied for the lowest advertised price ({price}) "
            f"have these actual ranks out of {len(rows)}: {ranks}.")


def bill_chart(terms, kwh, ink):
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

    usage = pd.DataFrame({"kwh": [kwh], "label": [f"Your slider: {kwh:,} kWh"]})
    # Keep the label inside the plot when the slider is near the right edge
    side = {"align": "right", "dx": -5} if kwh > (MIN_KWH + MAX_KWH) / 2 else {"align": "left", "dx": 5}
    rule = alt.Chart(usage).mark_rule(color=ink, strokeWidth=1.5, strokeDash=[6, 4]).encode(x=x)
    rule_label = alt.Chart(usage).mark_text(color=ink, fontSize=12, baseline="top", **side).encode(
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
        layers.append(alt.Chart(point).mark_text(color=ink, fontSize=13, fontWeight="bold", lineBreak="\n", **place).encode(
            x=x, y=y, text="label"))
    return alt.layer(*layers).properties(height=380)


st.set_page_config(page_title="Texas Electricity Plan Analyzer", layout="wide")
content = load_content()
plans = ranked_plans(content)

st.html(f"<style>[data-testid='stMainBlockContainer'] {{max-width: {MAX_WIDTH}; margin: 0 auto;}}</style>")
st.title("Texas Electricity Plan Analyzer")
summary = st.container()

usage_column, term_column = st.columns([4, 3])
kwh = usage_column.slider("Monthly usage (kWh), the same every month", MIN_KWH, MAX_KWH, 300, step=10)
term = term_column.radio("Contract length", [FULL_YEAR, SHORT], horizontal=True)
rows = rank_plans([plan for plan in plans if plan["is_full_year"] == (term == FULL_YEAR)], kwh)
summary.subheader(headline(rows, kwh))

st.dataframe(
    pd.DataFrame({
        "Actual rank": [row["cost_rank"] for row in rows],
        "Company": [row["company"] for row in rows],
        "Plan": [row["product"] for row in rows],
        "Term (months)": [row["terms"].term_months for row in rows],
        "Advertised price": [row["advertised_cents_1000"] for row in rows],
        "Advertised rank": [row["advertised_rank"] for row in rows],
        "Cost per year": [row["annual_cost_usd"] for row in rows],
    }),
    hide_index=True,
    width="stretch",
    column_config={
        "Actual rank": st.column_config.NumberColumn(width=85),
        "Company": st.column_config.TextColumn(width=190),
        "Plan": st.column_config.TextColumn(width=255),
        "Term (months)": st.column_config.NumberColumn(width=100),
        "Advertised rank": st.column_config.NumberColumn(width=105),
        "Advertised price": st.column_config.NumberColumn(width=105, format="%.1f¢", help="Average price per kWh at 1,000 kWh"),
        "Cost per year": st.column_config.NumberColumn(width=95, format="dollar", help="12 months at the usage above"),
    },
)
if term == SHORT:
    st.caption("The price after a short contract ends is unknown. The yearly cost assumes it stays the same.")

st.header("Monthly bill by usage")
options = {plan["plan_id"]: plan for plan in sorted(rows, key=lambda r: (r["advertised_rank"], name(r)))}
selected = st.selectbox("Plan, lowest advertised price first", options, format_func=lambda i: name(options[i]))
terms = options[selected]["terms"]

if terms.usage_credits:
    below, at = monthly_cost(terms, 999), monthly_cost(terms, 1000)
    change = at - below
    columns = st.columns(3)
    columns[0].metric("Bill at 999 kWh", f"${below:,.2f}")
    columns[1].metric("Bill at 1,000 kWh", f"${at:,.2f}")
    columns[2].metric("Change for 1 more kWh", f"{'-' if change < 0 else '+'}${abs(change):,.2f}")
else:
    st.write("This plan has no usage credit.")
ink = "#c8c8c8" if st.context.theme.type == "dark" else "#555555"
st.altair_chart(bill_chart(terms, kwh, ink), width="stretch")
if terms.signup_fee_usd:
    st.caption(f"The yearly cost also includes a one-time sign-up fee of ${terms.signup_fee_usd:,.2f}.")

st.header("Limits")
left_out = len(content["plans"]) - len(plans)
st.markdown(f"""
- Claude read the prices from the PDFs. A person checked 24 of the {len(content['plans'])} labels.
- This is a sample of {len(content['plans'])} labels for the CenterPoint area, collected on {content['collected']}. It is not the whole market.
- {len(plans)} plans are ranked. The other {left_out} did not pass the price check and are left out.
- Taxes are not included.
- Every plan uses the same delivery rates: \\${content['delivery_fixed_usd']:.2f} a month plus {content['delivery_cents_per_kwh']}¢ per kWh. Autopay credits are included.
""")
