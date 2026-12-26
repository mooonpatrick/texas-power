from types import SimpleNamespace

import pytest

from efl import extract_llm, run
from efl.extract_rules import extract_terms
from tests.test_verify import make_terms

LABEL = """Average Monthly Use 500 kWh 1,000 kWh 2,000 kWh
Average price per kWh 19.9¢ 6.9¢ 12.9¢
Energy Charge 12.39¢ per kWh
Base Charge $0 per billing cycle
Usage Credit $125 per billing cycle when usage >=1000 kWh
TDU Delivery Charges $4.90 per billing cycle
TDU Delivery Charges 6.5611¢ per kWh
Contract Term 12 months
Termination fee Yes, $15.00 multiplied by the number of months remaining"""


def test_rules_read_a_standard_label():
    terms = extract_terms(LABEL)
    assert terms.energy_tiers[0].cents_per_kwh == 12.39
    assert terms.base_charge_usd == 0
    assert (terms.delivery_fixed_usd, terms.delivery_cents_per_kwh) == (4.9, 6.5611)
    assert (terms.usage_credits[0].amount_usd, terms.usage_credits[0].min_kwh) == (125, 1000)
    assert (terms.stated_avg_cents_500, terms.stated_avg_cents_2000) == (19.9, 12.9)
    assert (terms.termination_fee_usd, terms.termination_fee_per_month_usd) == (None, 15)


def test_rules_leave_missing_values_null():
    terms = extract_terms("Electricity Facts Label")
    assert terms.usage_credits == []
    assert all(v is None for k, v in terms.model_dump().items() if k != "usage_credits")


def test_credit_wording_with_exceeds():
    terms = extract_terms("If your usage exceeds 999 kWh you will receive a bill credit of $125")
    assert terms.usage_credits[0].min_kwh == 1000


def test_dollar_rate_is_converted_to_cents():
    assert extract_terms("Energy Charge $0.0729 per kWh").energy_tiers[0].cents_per_kwh == 7.29


class FakeClient:
    def __init__(self, stop_reason, parsed):
        self.messages = self
        self.reply = SimpleNamespace(stop_reason=stop_reason, parsed_output=parsed,
                                     usage=SimpleNamespace(input_tokens=1000, output_tokens=100))

    def parse(self, **request):
        self.request = request
        return self.reply


def test_llm_sends_the_pdf(tmp_path):
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    client = FakeClient("end_turn", make_terms())
    terms, _ = extract_llm.extract_terms(pdf, client)
    assert terms == make_terms()
    assert client.request["messages"][0]["content"][0]["type"] == "document"


@pytest.mark.parametrize("stop_reason", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_llm_rejects_incomplete_output(tmp_path, stop_reason):
    pdf = tmp_path / "a.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    with pytest.raises(RuntimeError, match=stop_reason):
        extract_llm.extract_terms(pdf, FakeClient(stop_reason, None))


def test_paid_run_stops_without_accept_cost(tmp_path, monkeypatch):
    manifest = tmp_path / "manifest.json"
    manifest.write_text('{"saved": [{"idKey": "1", "pdf": "a.pdf", "sha256": "x"}]}')
    monkeypatch.setattr(run, "MANIFEST", manifest)
    monkeypatch.setattr(run, "DATA_DIR", tmp_path)
    monkeypatch.setattr(run, "page_count", lambda path: 1)
    monkeypatch.setattr(run, "extract", lambda *args: pytest.fail("paid call was made"))
    monkeypatch.setattr("sys.argv", ["run", "--method", "llm"])
    with pytest.raises(SystemExit, match="--accept-cost"):
        run.main()
