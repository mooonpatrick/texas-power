import json

import pytest

from efl.evaluate import load_pairs, score
from efl.label import FIELDS, load_rows, parse_field, parse_row, read_truth, render, update_row, write_truth
from efl.sample import DEVELOPMENT_IDS, pick, sample_ids
from efl.schema import EnergyTier, UsageCredit
from tests.test_verify import make_terms

EMPTY = dict.fromkeys(FIELDS, "")


@pytest.mark.parametrize("name, text, expected", [
    ("base_charge_usd", "", None),
    ("base_charge_usd", "0", 0),
    ("min_usage_fee_below_kwh", "1,000", 1000),
    ("energy_tiers", "8.5", [{"from_kwh": 0, "to_kwh": None, "cents_per_kwh": 8.5}]),
    ("energy_tiers", "0-1000: 8.5; 1000+: 14", [{"from_kwh": 0, "to_kwh": 1000, "cents_per_kwh": 8.5},
                                                {"from_kwh": 1000, "to_kwh": None, "cents_per_kwh": 14}]),
    ("usage_credits", "", []),
    ("usage_credits", "1000-1500: 50", [{"amount_usd": 50, "min_kwh": 1000, "max_kwh": 1500}]),
    ("delivery_included_in_energy", "y", True),
])
def test_parse_field(name, text, expected):
    assert parse_field(name, text) == expected


@pytest.mark.parametrize("name, text", [
    ("base_charge_usd", "$5"), ("base_charge_usd", "-5"), ("usage_credits", "125"),
    ("energy_tiers", "0-1000 8.5"), ("delivery_included_in_energy", "no")])
def test_unclear_input_is_rejected(name, text):
    with pytest.raises(ValueError):
        parse_field(name, text)


def test_row_is_checked_only_when_valid():
    row = {"checked": "", "human_reviewed": "", **EMPTY}
    assert "not a number" in update_row(row, {"base_charge_usd": "abc", "checked": True})
    assert row["checked"] == ""
    assert update_row(row, {"base_charge_usd": "5"}) == "" and row["checked"] == ""
    message = update_row(row, {"energy_tiers": "10", "delivery_fixed_usd": "5", "delivery_cents_per_kwh": "5",
                               "stated_avg_cents_500": "16", "stated_avg_cents_1000": "15.5",
                               "stated_avg_cents_2000": "19.9", "checked": True})
    assert row["checked"] == "yes" and "2000 kWh" in message and "500 kWh" not in message


def test_human_review_is_separate_and_cleared_by_edits(tmp_path):
    row = {"idKey": "1", "sha256": "a", "checked": "", "human_reviewed": "", **EMPTY}
    update_row(row, {"base_charge_usd": "5", "checked": True})
    assert (row["checked"], row["human_reviewed"]) == ("yes", "")
    update_row(row, {"base_charge_usd": "5", "human_reviewed": True})
    assert (row["checked"], row["human_reviewed"]) == ("yes", "yes")
    write_truth({"1": row}, tmp_path / "truth.csv")
    assert read_truth(tmp_path / "truth.csv")["1"] == row
    update_row(row, {"base_charge_usd": "6"})
    assert (row["checked"], row["human_reviewed"]) == ("", "")
    update_row(row, {"base_charge_usd": "abc", "human_reviewed": True})
    assert (row["checked"], row["human_reviewed"]) == ("", "")


def test_answers_survive_a_restart_but_not_a_changed_pdf(tmp_path):
    path = tmp_path / "truth.csv"
    records = [{"idKey": "1", "sha256": "a", "RepCompany": "<b>", "Product": "P", "pdf": "x"}]
    rows = load_rows(records, path)
    update_row(rows["1"], {"usage_credits": "1000+: 125", "checked": True})
    write_truth(rows, path)
    assert load_rows(records, path)["1"]["checked"] == "yes"
    page = render(records, rows, sample=set())
    assert "1000+: 125" in page and "<b></a>" not in page
    assert load_rows([{**records[0], "sha256": "b"}], path)["1"]["usage_credits"] == ""


def test_sample_is_one_new_label_per_company_and_repeatable():
    records = [{"idKey": str(i), "RepCompany": f"Company {i % 4}"} for i in range(100, 140)]
    records.append({"idKey": min(DEVELOPMENT_IDS), "RepCompany": "Only seen"})
    ids = pick(records)
    assert ids == pick(records[::-1]) and ids != pick(records, seed=1)
    assert sorted(int(i) % 4 for i in ids) == [0, 1, 2, 3]
    assert len(sample_ids()) == 24 and not set(sample_ids()) & DEVELOPMENT_IDS


def test_sample_rows_come_first():
    records = [{"idKey": i, "sha256": "a", "RepCompany": name, "Product": "P", "pdf": "x"}
               for i, name in (("1", "A"), ("2", "B"))]
    page = render(records, {i: {"idKey": i, "checked": "", "human_reviewed": "", **EMPTY} for i in ("1", "2")}, sample={"2"})
    assert page.index('<tr id="2" class="sample"') < page.index('<tr id="1" class=""')


def test_score_separates_missed_from_wrong():
    credits = [UsageCredit(amount_usd=50, min_kwh=1000, max_kwh=None), UsageCredit(amount_usd=9, min_kwh=1, max_kwh=2)]
    truth = make_terms(base_charge_usd=5, usage_credits=credits, term_months=None, delivery_included_in_energy=None)
    pairs = [
        (truth, make_terms(base_charge_usd=5.0, usage_credits=credits[::-1], term_months=None,
                           delivery_included_in_energy=False)),
        (truth, make_terms(base_charge_usd=None, usage_credits=credits[:1], term_months=12)),
        (truth, make_terms(base_charge_usd=0, usage_credits=[], term_months=None)),
    ]
    result = score(pairs)
    assert result["base_charge_usd"] == {
        "labels": 3, "correct": 1, "stated": 3, "stated_correct": 1, "missed": 1, "wrong": 1}
    assert (result["usage_credits"]["missed"], result["usage_credits"]["wrong"]) == (1, 1)
    assert result["term_months"] == {
        "labels": 3, "correct": 2, "stated": 0, "stated_correct": 0, "missed": 0, "wrong": 1}
    assert result["delivery_included_in_energy"]["correct"] == 3


def test_autopay_credit_and_signup_fee_are_not_scored():
    result = score([(make_terms(), make_terms(autopay_credit_usd=5, signup_fee_usd=60))])
    assert set(result) == set(FIELDS) and all(c["correct"] == 1 for c in result.values())
    assert not {"autopay_credit_usd", "signup_fee_usd"} & set(FIELDS)


def test_open_ended_tier_differs_from_one_ending_at_zero():
    truth = make_terms(energy_tiers=[EnergyTier(from_kwh=0, to_kwh=None, cents_per_kwh=8)])
    other = make_terms(energy_tiers=[EnergyTier(from_kwh=0, to_kwh=0, cents_per_kwh=8)])
    assert score([(truth, other)])["energy_tiers"]["wrong"] == 1


def test_only_extractions_of_the_same_pdf_are_scored(tmp_path):
    rows = [{"idKey": i, "sha256": "a", "checked": "yes", **EMPTY} for i in ("1", "2", "3")]
    for plan_id, sha in (("1", "a"), ("2", "old")):
        (tmp_path / f"{plan_id}.json").write_text(json.dumps({"sha256": sha, "terms": make_terms().model_dump()}))
    pairs, missing = load_pairs(rows, tmp_path)
    assert len(pairs) == 1 and missing == 2
    assert pairs[0][0] == parse_row(rows[0])
    assert read_truth(tmp_path / "absent.csv") == {}
