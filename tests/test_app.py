import csv
import json
from pathlib import Path

import duckdb
import pyarrow as pa
import pytest
import yaml
from streamlit.testing.v1 import AppTest

from efl.export_app import APP_DATA, company_name, export
from efl.flat_rank import annual_cost, rank_plans, ranked_plans
from efl.load import flat_usage, load
from efl.rank import PROJECT_DIR, build
from tests.test_rank import FAKE_KWH, write_inputs

ROOT = Path(__file__).parent.parent
CONTENT = json.loads(APP_DATA.read_text(encoding="utf-8"))


@pytest.fixture
def app():
    return AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=30).run()


def chart_labels(app):
    tables = [pa.ipc.open_stream(d.data.data).read_all() for d in app.get("vega_lite_chart")[0].proto.datasets]
    return [label for table in tables if "label" in table.column_names for label in table["label"].to_pylist()]


def full_year():
    return [plan for plan in ranked_plans(CONTENT) if plan["is_full_year"]]


@pytest.mark.parametrize("kwh", [300, 1000])
def test_app_ranking_matches_dbt(tmp_path, kwh):
    write_inputs(tmp_path, FAKE_KWH)
    db_path = tmp_path / "test.duckdb"
    load(db_path, tmp_path, flat_usage(kwh))
    build(db_path, "fake", verified_only=False)
    with duckdb.connect(str(db_path), read_only=True) as con:
        rows = con.execute("""select plan_id, is_full_year, annual_cost_usd, cost_rank, advertised_rank
                              from marts.plan_ranking""").fetchall()
    content = export(tmp_path, "fake")
    for plan in content["plans"]:
        plan["status"] = "ok"
    plans = ranked_plans(content)
    ours = {row["plan_id"]: row for full in (True, False)
            for row in rank_plans([p for p in plans if p["is_full_year"] == full], kwh)}
    assert len(rows) == len(ours)
    for plan_id, is_full_year, cost, rank, advertised_rank in rows:
        row = ours[plan_id]
        assert row["annual_cost_usd"] == (None if cost is None else pytest.approx(cost, abs=0.011))
        assert (row["is_full_year"], row["cost_rank"], row["advertised_rank"]) == (is_full_year, rank, advertised_rank)


def test_exported_file_holds_only_public_plan_values():
    assert set(CONTENT) == {"collected", "delivery_fixed_usd", "delivery_cents_per_kwh", "plans"}
    assert len(CONTENT["plans"]) == 50
    for plan in CONTENT["plans"]:
        assert set(plan) == {"plan_id", "company", "product", "advertised_cents_1000", "status", "terms"}
        assert plan["plan_id"].isdigit()


def test_exported_delivery_rates_match_the_warehouse():
    rates = yaml.safe_load((PROJECT_DIR / "dbt_project.yml").read_text(encoding="utf-8"))["vars"]
    assert all(CONTENT[key] == rates[key] for key in ("delivery_fixed_usd", "delivery_cents_per_kwh"))


def test_scored_count_in_readme_matches_the_answer_file():
    with open(ROOT / "evaluation" / "truth.csv", encoding="utf-8-sig", newline="") as f:
        reviewed = sum(row["human_reviewed"] == "yes" for row in csv.DictReader(f))
    assert f"accuracy is measured on {reviewed} of them" in (ROOT / "README.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("listed, shown", [
    ("JUST ENERGY", "Just Energy"), ("AE TEXAS", "AE Texas"), ("BKV Energy", "BKV Energy"),
    ("CleanSky Energy", "CleanSky Energy"), ("VARSITY ENERGY LLC", "Varsity Energy LLC"),
    ("CONSTELLATION NEWENERGY INC", "Constellation NewEnergy Inc")])
def test_company_names_share_one_style(listed, shown):
    assert company_name(listed) == shown


def test_page_opens_on_the_example(app):
    assert not app.exception
    assert (app.slider[0].value, app.radio[0].value) == (600, "12 months or more")
    plan = next(p for p in CONTENT["plans"] if p["plan_id"] == app.selectbox[0].value)
    assert (plan["company"], plan["product"]) == ("Budget Power", "Prime 12")
    assert "ranks 27th of 29 by yearly cost." in app.subheader[0].value.replace("\u00a0", " ")
    assert len(app.dataframe[0].value) == 29
    limits = app.markdown[-1].value
    assert "A person then compared all 50 labels with the PDFs" in limits
    assert "The termination fees of five plans were not checked" in limits


def test_slider_changes_the_ranking(app):
    app.slider[0].set_value(1000).run()
    assert not app.exception
    assert "ranks 1st of 29" in app.subheader[0].value.replace("\u00a0", " ")


def test_extra_cost_follows_the_usage(app):
    rows = rank_plans(full_year(), 600)
    leader = next(row for row in rows if row["advertised_rank"] == 1)
    extra = leader["annual_cost_usd"] - rows[0]["annual_cost_usd"]
    assert any(f"\\${extra:,.0f} more a year" in m.value for m in app.markdown)
    app.slider[0].set_value(1000).run()
    assert any("also the cheapest plan" in m.value for m in app.markdown)


def test_typical_home_and_slider_stay_in_step(app):
    home = app.button_group[0]
    assert home.value == "One person"
    home.set_value("Texas average").run()
    assert not app.exception
    assert app.slider[0].value == 1100
    app.slider[0].set_value(700).run()
    assert app.button_group[0].value is None
    app.slider[0].set_value(510).run()
    assert app.button_group[0].value == "Apartment"


@pytest.mark.parametrize("kwh", [133, 300, 510, 600, 999])
def test_cheapest_advertised_plans_cost_the_most_below_1000_kwh(kwh):
    rows = rank_plans(full_year(), kwh)
    assert sorted(row["cost_rank"] for row in rows if row["advertised_rank"] <= 3) == [27, 28, 29]


def test_short_contracts_are_ranked_apart_and_ties_are_named(app):
    app.radio[0].set_value("Under 12 months").run()
    assert not app.exception
    assert len(app.dataframe[0].value) == 13
    assert "2 plans tied" in app.subheader[0].value


def test_bill_drop_is_shown_in_numbers(app):
    plan = next(p for p in full_year() if p["advertised_cents_1000"] == 6.1)
    yearly = [annual_cost(plan["terms"], kwh) for kwh in (999, 1000)]
    below, at = yearly[0] / 12, yearly[1] / 12
    assert below - at > 124
    assert chart_labels(app) == [
        "Your usage: 600 kWh", f"999 kWh: ${below:.2f}", f"1,000 kWh: ${at:.2f}\n-${below - at:.2f}"]


def test_every_plan_can_be_charted(app):
    for plan_id in [p["plan_id"] for p in full_year()]:
        app.selectbox[0].set_value(plan_id).run()
        assert not app.exception
        has_credit = any(p["plan_id"] == plan_id and p["terms"].usage_credits for p in full_year())
        assert len(chart_labels(app)) == (3 if has_credit else 1)
        assert ("This plan has no usage credit." in [m.value for m in app.markdown]) != has_credit
