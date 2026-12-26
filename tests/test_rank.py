import csv
import json

import duckdb
import pytest

from efl import rank
from efl.load import OFFER_COLUMNS, flat_usage, load, read_usage
from efl.rank import build
from efl.schema import EnergyTier, UsageCredit
from efl.verify import monthly_cost
from tests.test_verify import make_terms

# Same delivery rates as make_terms, so SQL and Python price the same bill
DELIVERY = {"delivery_fixed_usd": 5, "delivery_cents_per_kwh": 5}
FAKE_KWH = [300, 399, 400, 640, 960, 999, 1000, 1040, 1500, 1501, 2000, 2345.5]
PLANS = {
    "flat": make_terms(base_charge_usd=9.95),
    "credit": make_terms(usage_credits=[UsageCredit(amount_usd=125, min_kwh=1000, max_kwh=None),
                                        UsageCredit(amount_usd=15, min_kwh=2000, max_kwh=None)]),
    "capped": make_terms(usage_credits=[UsageCredit(amount_usd=50, min_kwh=1000, max_kwh=1500)]),
    "tiered": make_terms(energy_tiers=[EnergyTier(from_kwh=0, to_kwh=1000, cents_per_kwh=8),
                                       EnergyTier(from_kwh=1000, to_kwh=None, cents_per_kwh=14)]),
    "minfee": make_terms(min_usage_fee_usd=9.95, min_usage_fee_below_kwh=400, base_charge_usd=None),
    "bundled": make_terms(delivery_fixed_usd=None, delivery_cents_per_kwh=None, delivery_included_in_energy=True),
    "autopay": make_terms(autopay_credit_usd=5),
    "signup": make_terms(signup_fee_usd=60),
    "short": make_terms(term_months=3),
    "unpriced": make_terms(energy_tiers=None),
    "gap": make_terms(energy_tiers=[EnergyTier(from_kwh=0, to_kwh=500, cents_per_kwh=8),
                                    EnergyTier(from_kwh=900, to_kwh=None, cents_per_kwh=14)]),
}


def write_usage(path, kwh_values):
    lines = [f"2025-{i:02d},{kwh}" for i, kwh in enumerate(kwh_values, 1)]
    path.write_text("\n".join(["month,kwh", *lines]))


def write_inputs(folder, kwh_values):
    saved = []
    (folder / "extracted" / "fake").mkdir(parents=True)
    with open(folder / "offers_2026-01-01.csv", "w", newline="") as f:
        writer = csv.DictWriter(f, [f"[{c}]" for c in OFFER_COLUMNS])
        writer.writeheader()
        for plan_id in PLANS:
            row = {c: "0.15" for c in OFFER_COLUMNS} | {"idKey": plan_id, "RepCompany": plan_id}
            writer.writerow({f"[{k}]": v for k, v in row.items()})
    for plan_id, terms in PLANS.items():
        saved.append({"idKey": plan_id, "sha256": "x", "kwh500": "0.16", "kwh1000": "0.155", "kwh2000": "0.153"})
        (folder / "extracted" / "fake" / f"{plan_id}.json").write_text(
            json.dumps({"sha256": "x", "terms": terms.model_dump()}))
    (folder / "manifest.json").write_text(json.dumps({"collected": "2026-01-01", "saved": saved}))
    write_usage(folder / "usage.csv", kwh_values)
    old_rates = make_terms(delivery_fixed_usd=4, delivery_cents_per_kwh=3, termination_fee_usd=150)
    (folder / "current.json").write_text(json.dumps(
        {"company": "Mine", "product": "Old rates", "tdu": "0.15", "terms": old_rates.model_dump()}))


@pytest.fixture(scope="module")
def warehouse(tmp_path_factory):
    folder = tmp_path_factory.mktemp("warehouse")
    write_inputs(folder, FAKE_KWH)
    db_path = folder / "test.duckdb"
    load(db_path, folder, read_usage(folder / "usage.csv"), folder / "current.json")
    build(db_path, "fake", **DELIVERY)
    with duckdb.connect(str(db_path), read_only=True) as con:
        yield con


@pytest.mark.parametrize("plan_id", PLANS)
def test_sql_matches_python(warehouse, plan_id):
    rows = warehouse.execute(
        "select kwh, total_usd from marts.fct_monthly_cost where plan_id = ? order by usage_month",
        [plan_id]).fetchall()
    assert [kwh for kwh, _ in rows] == FAKE_KWH
    for kwh, total in rows:
        expected = monthly_cost(PLANS[plan_id], kwh)
        assert total == (None if expected is None else pytest.approx(expected))


def test_ranking_order_and_unpriced_plans(warehouse):
    rows = warehouse.execute("select plan_id, cost_rank, annual_cost_usd from marts.plan_ranking").fetchall()
    ranks = {plan_id: (rank, cost) for plan_id, rank, cost in rows}
    assert ranks.pop("unpriced") == ranks.pop("gap") == (None, None)
    ranks.pop("current")
    expected = {p: sum(monthly_cost(PLANS[p], kwh) for kwh in FAKE_KWH) + (PLANS[p].signup_fee_usd or 0) for p in ranks}
    # Contracts under 12 months are ranked apart
    assert ranks.pop("short") == (1, pytest.approx(expected.pop("short"), abs=0.01))
    assert sorted(ranks, key=lambda p: ranks[p][0]) == sorted(expected, key=expected.get)
    assert ranks["credit"][1] == pytest.approx(expected["credit"], abs=0.01)


def test_current_plan_is_repriced_with_common_delivery_rates(warehouse):
    rows = dict((plan_id, (cost, saves)) for plan_id, cost, saves in warehouse.execute(
        "select plan_id, annual_cost_usd, savings_vs_current_usd from marts.plan_ranking").fetchall())
    expected = sum(monthly_cost(make_terms(), kwh) for kwh in FAKE_KWH)
    assert rows["current"] == (pytest.approx(expected, abs=0.01), 0)
    assert rows["flat"][1] == pytest.approx(-9.95 * 12, abs=0.01)


def test_credit_months_and_near_threshold(warehouse):
    row = warehouse.execute("""select credit_months, near_credit_threshold_months
                               from marts.plan_ranking where plan_id = 'credit'""").fetchone()
    # 960, 999, 1000 and 1040 are within 5% of 1000; 2000 is on the second threshold
    assert row == (6, 5)


def test_incomplete_year_fails_the_build(tmp_path):
    write_inputs(tmp_path, FAKE_KWH[:11])
    db_path = tmp_path / "test.duckdb"
    load(db_path, tmp_path, read_usage(tmp_path / "usage.csv"))
    with pytest.raises(RuntimeError, match="usage_covers_twelve_months"):
        build(db_path, "fake")


def test_flat_usage_ranks_verified_plans_without_private_files(tmp_path, monkeypatch, capsys):
    write_inputs(tmp_path, FAKE_KWH)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(rank, "DATA_DIR", tmp_path)
    monkeypatch.setattr("sys.argv", ["rank", "--flat-kwh", "300", "--verified-only", "--method", "fake"])
    rank.main()
    with duckdb.connect(str(tmp_path / "flat_usage.duckdb"), read_only=True) as con:
        rows = con.execute("""select plan_id, annual_cost_usd, avg_cents_per_kwh, advertised_cents_1000, advertised_rank
                              from marts.plan_ranking where is_full_year""").fetchall()
        short = con.execute("select plan_id, cost_rank from marts.plan_ranking where not is_full_year").fetchall()
    assert short == [("short", 1)]
    # The only other plan that matches its label. Its fee applies below 400 kWh; delivery uses the project rates
    monthly = 300 * (0.10 + 0.065611) + 4.90 + 9.95
    assert rows == [("minfee", pytest.approx(monthly * 12, abs=0.01), pytest.approx(monthly / 3, abs=0.01), 15, 1)]
    assert f"{len(PLANS) - 2} plans left out" in capsys.readouterr().out


@pytest.mark.parametrize("kwh", [0, -5, float("nan"), float("inf")])
def test_bad_flat_usage_is_rejected(kwh):
    with pytest.raises(ValueError):
        flat_usage(kwh)


@pytest.mark.parametrize("line", ["2025-13,100", "Jan 2025,100", "2025-01,-5", "2025-01,nan"])
def test_bad_usage_is_rejected(tmp_path, line):
    path = tmp_path / "usage.csv"
    path.write_text(f"month,kwh\n{line}")
    with pytest.raises(ValueError):
        read_usage(path)
