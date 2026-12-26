"""Write the public plan prices the web app needs to one small file. Reads data/, never private/."""
import argparse
import json
from pathlib import Path

import yaml

from efl.collect import DATA_DIR, load_offers
from efl.load import read_terms
from efl.rank import PROJECT_DIR

APP_DATA = Path(__file__).parent.parent / "app" / "plans.json"
SPECIAL_CASE = {"AE": "AE", "BKV": "BKV", "LLC": "LLC", "NEWENERGY": "NewEnergy"}


def company_name(name):
    """The offer list prints some companies in capitals. Mixed-case names are kept as they are."""
    name = name.strip()
    if not name.isupper():
        return name
    return " ".join(SPECIAL_CASE.get(word, word.capitalize()) for word in name.split())


def export(data_dir, method):
    manifest = json.loads((Path(data_dir) / "manifest.json").read_text())
    offers = {o["idKey"]: o for o in load_offers(Path(data_dir) / f"offers_{manifest['collected']}.csv")}
    rates = yaml.safe_load((PROJECT_DIR / "dbt_project.yml").read_text(encoding="utf-8"))["vars"]
    plans = [{
        "plan_id": plan_id,
        "company": company_name(offers[plan_id]["RepCompany"]),
        "product": offers[plan_id]["Product"].strip(),
        "advertised_cents_1000": round(float(offers[plan_id]["kwh1000"]) * 100, 2),
        "status": status,
        "terms": json.loads(terms),
    } for plan_id, row_method, status, _, terms in read_terms(data_dir, manifest["saved"]) if row_method == method]
    return {
        "collected": manifest["collected"],
        "delivery_fixed_usd": rates["delivery_fixed_usd"],
        "delivery_cents_per_kwh": rates["delivery_cents_per_kwh"],
        "plans": plans,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--method", default="claude_code", help="extraction method to export")
    parser.add_argument("--out", type=Path, default=APP_DATA)
    args = parser.parse_args()
    content = export(DATA_DIR, args.method)
    args.out.write_text(json.dumps(content, indent=1) + "\n", encoding="utf-8")
    print(f"{len(content['plans'])} plans saved to {args.out}")


if __name__ == "__main__":
    main()
