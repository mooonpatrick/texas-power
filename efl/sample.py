"""Pick the labels to check by hand: one random new label per company."""
import json
import random
from pathlib import Path

from efl.collect import MANIFEST

SAMPLE = Path(__file__).parent.parent / "evaluation" / "sample.json"
SEED = 20261226
# Labels seen while the rules were being written, so their scores are reported separately
DEVELOPMENT_IDS = {"16509", "18423", "24328", "27821", "29410", "34634", "35777", "36117", "36178", "36372"}


def pick(records, seed=SEED):
    by_company = {}
    for r in sorted(records, key=lambda r: int(r["idKey"])):
        if r["idKey"] not in DEVELOPMENT_IDS:
            by_company.setdefault(r["RepCompany"].lower(), []).append(r["idKey"])
    rng = random.Random(seed)
    return [rng.choice(by_company[company]) for company in sorted(by_company)]


def sample_ids():
    return json.loads(SAMPLE.read_text())["ids"]


def main():
    if SAMPLE.exists():
        raise SystemExit(f"{SAMPLE} exists. The sample is fixed before results are seen, so it is not redrawn.")
    ids = pick(json.loads(MANIFEST.read_text())["saved"])
    SAMPLE.parent.mkdir(exist_ok=True)
    SAMPLE.write_text(json.dumps({"seed": SEED, "rule": "one random new label per company", "ids": ids}, indent=2) + "\n")
    print(f"{len(ids)} labels picked ({SAMPLE})")


if __name__ == "__main__":
    main()
