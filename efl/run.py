"""Extract and verify every collected EFL."""
import argparse
import json
from pathlib import Path

import pdfplumber

from efl import extract_llm, extract_rules
from efl.collect import DATA_DIR, MANIFEST
from efl.schema import EflTerms
from efl.verify import USAGE_LEVELS, verify


def page_count(path):
    with pdfplumber.open(path) as pdf:
        return len(pdf.pages)


def cache_path(record, method):
    name = extract_llm.MODEL if method == "llm" else method
    return DATA_DIR / "extracted" / name / f"{record['idKey']}.json"


def is_cached(record):
    path = cache_path(record, "llm")
    return path.exists() and json.loads(path.read_text())["sha256"] == record["sha256"]


def extract(record, method):
    path = cache_path(record, method)
    if method == "llm" and is_cached(record):
        return EflTerms(**json.loads(path.read_text())["terms"])
    if method == "claude_code":
        saved = json.loads(path.read_text())
        if saved["sha256"] != record["sha256"]:
            raise ValueError("PDF changed since it was read")
        return EflTerms(**saved["terms"])
    saved = {"sha256": record["sha256"]}
    if method == "rules":
        terms = extract_rules.extract_terms(extract_rules.read_text(record["pdf"]))
    else:
        terms, usage = extract_llm.extract_terms(record["pdf"])
        saved["cost_usd"] = extract_llm.actual_cost(usage)
        print(f"{record['idKey']}: ${saved['cost_usd']:.4f}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**saved, "terms": terms.model_dump()}, indent=2))
    return terms


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--method", choices=["rules", "llm", "claude_code"], default="rules",
                        help="claude_code loads terms read by Claude in a Claude Code session")
    parser.add_argument("--accept-cost", action="store_true", help="allow paid API calls")
    args = parser.parse_args()

    records = json.loads(Path(MANIFEST).read_text())["saved"]
    if args.method == "llm":
        todo = [r for r in records if not is_cached(r)]
        estimate = extract_llm.estimate_cost([page_count(r["pdf"]) for r in todo])
        print(f"{len(todo)} paid calls to {extract_llm.MODEL}, estimated up to ${estimate:.2f}")
        if todo and not args.accept_cost:
            raise SystemExit("Nothing was sent. Rerun with --accept-cost to continue.")

    results = []
    for record in records:
        listed = {kwh: float(record[f"kwh{kwh}"]) * 100 for kwh in USAGE_LEVELS}
        try:
            result = verify(extract(record, args.method), listed)
        except (RuntimeError, ValueError, FileNotFoundError) as error:  # one unreadable label should not stop the rest
            result = {"status": "needs_review", "levels": {}, "reasons": [f"extraction failed: {error}"]}
        results.append({"idKey": record["idKey"], "company": record["RepCompany"],
                        "product": record["Product"], **result})
        prices = "  ".join(f"{v['computed'] if v['computed'] is not None else '-':>8}/{v['stated'] or '-':<5}"
                           for v in result["levels"].values())
        print(f"{result['status']:<13}{record['RepCompany'][:26]:<27}{prices}")
        for reason in result["reasons"]:
            print(f"{'':<13}- {reason}")

    out = DATA_DIR / f"verified_{args.method}.json"
    out.write_text(json.dumps(results, indent=2))
    passed = sum(r["status"] == "ok" for r in results)
    print(f"\n{passed} of {len(results)} passed, {len(results) - passed} need review ({out})")


if __name__ == "__main__":
    main()
