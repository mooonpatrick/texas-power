from types import SimpleNamespace

import pytest

from efl.collect import PoliteClient, candidates, mix


def make_offer(company, **overrides):
    return {"idKey": "1", "RepCompany": company, "TduCompanyName": "CENTERPOINT ENERGY", "Language": "English",
            "RateType": "Fixed", "TimeOfUse": "False", "PrePaid": "False", "MinUsageFeesCredits": "FALSE",
            "FactsURL": "https://example.com/a.pdf", **overrides}


def test_companies_take_turns_and_filters():
    offers = [make_offer("A"), make_offer("a", idKey="2"), make_offer("B", Language="Spanish"),
              make_offer("C", RateType="Variable"), make_offer("D", TduCompanyName="ONCOR")]
    assert [o["idKey"] for o in candidates(offers + [make_offer("E", idKey="3")], "centerpoint")] == ["1", "3", "2"]


def test_mix_keeps_both_kinds():
    credit = [make_offer(f"c{i}", MinUsageFeesCredits="TRUE") for i in range(8)]
    plain = [make_offer(f"p{i}") for i in range(8)]
    kinds = [o["MinUsageFeesCredits"] for o in mix(credit + plain, 10)[:10]]
    assert kinds.count("TRUE") == 5


def make_client(status, body, content_type="text/plain"):
    client = PoliteClient(delay=0)

    def request(method, url, timeout):
        is_robots = url.endswith("/robots.txt")
        return SimpleNamespace(
            status_code=status if is_robots else 200, ok=not is_robots or status < 400, text=body,
            content=b"%PDF", headers={"Content-Type": content_type}, raise_for_status=lambda: None)

    client.session = SimpleNamespace(request=request)
    return client


@pytest.mark.parametrize("status, body", [(200, "User-agent: *\nDisallow: /"), (403, ""), (503, "")])
def test_blocked_by_robots(status, body):
    with pytest.raises(PermissionError):
        make_client(status, body).fetch("https://example.com/a.pdf")


@pytest.mark.parametrize("status, body, kind", [
    (200, "User-agent: *\nDisallow: /private", "text/plain"), (404, "", "text/plain"), (200, "<html>", "text/html")])
def test_allowed_by_robots(status, body, kind):
    assert make_client(status, body, kind).fetch("https://example.com/a.pdf") == b"%PDF"
