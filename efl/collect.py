"""Download the Power to Choose offer list and a sample of EFL PDFs."""
import argparse
import csv
import hashlib
import json
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import requests

EXPORT_URL = "https://www.powertochoose.org/en-us/Plan/ExportToCsv"
USER_AGENT = "texas-power-research/0.1"
DELAY_SECONDS = 5
MAX_PDF_BYTES = 10_000_000
DATA_DIR = Path("data")
MANIFEST = DATA_DIR / "manifest.json"


def load_offers(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = [{k.strip("[]"): v for k, v in row.items() if k} for row in csv.DictReader(f)]
    return [r for r in rows if r["idKey"] != "END OF FILE"]


def candidates(offers, tdu):
    """English fixed-rate offers: one per company, then a second each, and so on. Bill credits first."""
    eligible = [
        o for o in offers
        if tdu.lower() in o["TduCompanyName"].lower()
        and o["Language"] == "English"
        and o["RateType"] == "Fixed"
        and o["TimeOfUse"] == "False"
        and o["PrePaid"] == "False"
        and o["FactsURL"].startswith("http")
    ]
    eligible.sort(key=lambda o: (o["MinUsageFeesCredits"] != "TRUE", o["RepCompany"].lower(), int(o["idKey"])))
    seen = Counter()
    rounds = []
    for offer in eligible:
        company = offer["RepCompany"].lower()
        rounds.append((seen[company], offer))
        seen[company] += 1
    return [offer for _, offer in sorted(rounds, key=lambda r: r[0])]


def mix(offers, limit):
    """Interleave credit and non-credit offers so one kind cannot fill the sample."""
    credit = [o for o in offers if o["MinUsageFeesCredits"] == "TRUE"]
    plain = [o for o in offers if o["MinUsageFeesCredits"] != "TRUE"]
    quota = min(len(credit), limit // 2)
    return credit[:quota] + plain + credit[quota:]


class PoliteClient:
    def __init__(self, delay=DELAY_SECONDS):
        self.session = requests.Session()
        self.session.headers["User-Agent"] = USER_AGENT
        self.delay = delay
        self.robots = {}
        self.last_request = {}

    def _request(self, method, url, delay=None):
        host = urlparse(url).netloc
        wait = self.last_request.get(host, float("-inf")) + (delay or self.delay) - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        try:
            return self.session.request(method, url, timeout=60)
        finally:
            self.last_request[host] = time.monotonic()

    def _robots_for(self, url):
        parts = urlparse(url)
        root = f"{parts.scheme}://{parts.netloc}"
        if root not in self.robots:
            parser = RobotFileParser()
            response = self._request("GET", f"{root}/robots.txt")
            is_html = "html" in response.headers.get("Content-Type", "")
            if response.status_code in (401, 403) or response.status_code >= 500:
                parser.parse(["User-agent: *", "Disallow: /"])
            elif response.ok and not is_html:
                parser.parse(response.text.splitlines())
            else:
                parser.parse([])
            self.robots[root] = parser
        return self.robots[root]

    def fetch(self, url, method="GET"):
        robots = self._robots_for(url)
        if not robots.can_fetch(USER_AGENT, url):
            raise PermissionError("blocked by robots.txt")
        response = self._request(method, url, max(self.delay, robots.crawl_delay(USER_AGENT) or 0))
        response.raise_for_status()
        return response.content


def collect(tdu, limit):
    pdf_dir = DATA_DIR / "pdf"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    client = PoliteClient()

    today = datetime.now(timezone.utc).date().isoformat()
    offers_path = DATA_DIR / f"offers_{today}.csv"
    if not offers_path.exists():
        offers_path.write_bytes(client.fetch(EXPORT_URL, method="POST"))
    offers = load_offers(offers_path)
    print(f"{len(offers)} offers in {offers_path}")

    saved, skipped = [], []
    for offer in mix(candidates(offers, tdu), limit):
        if len(saved) == limit:
            break
        record = {k: offer[k] for k in (
            "idKey", "RepCompany", "Product", "TduCompanyName", "kwh500", "kwh1000", "kwh2000",
            "TermValue", "MinUsageFeesCredits", "FactsURL")}
        path = pdf_dir / f"{offer['idKey']}.pdf"
        try:
            if not path.exists():
                content = client.fetch(offer["FactsURL"])
                if not content.startswith(b"%PDF") or len(content) > MAX_PDF_BYTES:
                    raise ValueError("response is not a usable PDF")
                path.write_bytes(content)
        except (requests.RequestException, PermissionError, ValueError) as error:
            skipped.append({**record, "reason": str(error)[:200]})
            print(f"skip  {offer['RepCompany']}: {str(error)[:100]}")
            continue
        saved.append({**record, "pdf": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
        print(f"saved {offer['RepCompany']}: {offer['Product']}")

    MANIFEST.write_text(json.dumps({"collected": today, "saved": saved, "skipped": skipped}, indent=2))
    print(f"{len(saved)} PDFs saved, {len(skipped)} skipped")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tdu", default="CENTERPOINT")
    parser.add_argument("--limit", type=int, default=10)
    args = parser.parse_args()
    collect(args.tdu, args.limit)
