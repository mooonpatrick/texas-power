"""Score extracted terms against the answers in evaluation/truth.csv, field by field."""
import argparse
import json
from pathlib import Path

from efl.collect import DATA_DIR
from efl.label import FIELDS, TRUTH, parse_row, read_truth
from efl.sample import DEVELOPMENT_IDS, sample_ids
from efl.schema import EflTerms


def normalize(value):
    """Comparable form. No credits, and delivery not bundled, both count as not stated."""
    if value is None or value is False or value == []:
        return None
    if isinstance(value, list):
        return sorted((tuple(sorted((k, normalize(v) or 0, v is None) for k, v in item.items())) for item in value))
    return round(float(value), 6)


def score(pairs):
    """pairs of (truth, extracted) terms. Counts per field."""
    result = {}
    for name in FIELDS:
        counts = {"labels": len(pairs), "correct": 0, "stated": 0, "stated_correct": 0, "missed": 0, "wrong": 0}
        for truth, extracted in pairs:
            expected = normalize(truth.model_dump()[name])
            actual = normalize(extracted.model_dump()[name])
            correct = expected == actual
            counts["correct"] += correct
            counts["stated"] += expected is not None
            counts["stated_correct"] += correct and expected is not None
            counts["missed"] += not correct and actual is None
            counts["wrong"] += not correct and actual is not None
        result[name] = counts
    return result


def load_pairs(truth_rows, folder):
    """Checked rows with an extraction of the same PDF, and how many checked rows have none."""
    pairs, missing = [], 0
    for row in truth_rows:
        path = Path(folder) / f"{row['idKey']}.json"
        saved = json.loads(path.read_text()) if path.exists() else {}
        if saved.get("sha256") != row["sha256"]:
            missing += 1
            continue
        pairs.append((parse_row(row), EflTerms(**saved["terms"])))
    return pairs, missing


def percent(part, whole):
    return f"{100 * part / whole:.0f}%" if whole else "-"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--truth", type=Path, default=TRUTH)
    parser.add_argument("--extracted", type=Path, default=DATA_DIR / "extracted")
    parser.add_argument("--methods", nargs="+", default=["rules", "claude_code"])
    args = parser.parse_args()

    checked = [row for row in read_truth(args.truth).values() if row["checked"]]
    groups = {"Random sample of new labels": sample_ids(),
              "First labels, seen while writing the rules": DEVELOPMENT_IDS}
    for title, ids in groups.items():
        rows = [r for r in checked if r["idKey"] in ids]
        reviewed = sum(bool(r["human_reviewed"]) for r in rows)
        print(f"\n{title}: {len(rows)} of {len(ids)} filled in, {reviewed} human reviewed")
        for method in args.methods:
            pairs, missing = load_pairs(rows, args.extracted / method)
            print(f"\n  {method}: {len(pairs)} scored" + (f", {missing} not extracted yet" if missing else ""))
            if not pairs:
                continue
            print(f"  {'field':<32}{'accuracy':>9}{'when stated':>18}{'missed':>8}{'wrong':>7}")
            fields = score(pairs)
            total = {key: sum(c[key] for c in fields.values()) for key in next(iter(fields.values()))}
            for name, c in {**fields, "all fields": total}.items():
                stated = f"{percent(c['stated_correct'], c['stated'])} ({c['stated_correct']}/{c['stated']})"
                print(f"  {name:<32}{percent(c['correct'], c['labels']):>9}{stated:>18}{c['missed']:>8}{c['wrong']:>7}")


if __name__ == "__main__":
    main()
