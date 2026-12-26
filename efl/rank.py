"""Rank plans by what they would cost over 12 months of usage, next to their advertised 1,000 kWh price."""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import duckdb

from efl.collect import DATA_DIR
from efl.load import flat_usage, load, read_usage

PROJECT_DIR = Path(__file__).parent.parent / "warehouse"


def build(db_path, method, **variables):
    command = [sys.executable, "-m", "dbt.cli.main", "build", "--project-dir", PROJECT_DIR,
               "--profiles-dir", PROJECT_DIR, "--vars", json.dumps({"extraction_method": method, **variables})]
    env = {**os.environ, "TEXAS_POWER_DB": str(Path(db_path).resolve())}
    result = subprocess.run(command, env=env, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"dbt build failed\n{result.stdout[-3000:]}{result.stderr[-1000:]}")


def print_plans(title, rows):
    print(f"\n{title}: {len(rows)}")
    print(f"{'rank':<5}{'ad rank':<8}{'ad c':>6}  {'company':<28}{'product':<38}{'year $':>9}{'c/kWh':>7}{'saves $':>9}{'credit':>7}{'near':>5}{'term':>5}  status")
    for _, rank, ad_rank, ad_cents, company, product, cost, cents, saves, credit, near, term, status, is_current in rows:
        cost = "-" if cost is None else f"{cost:.2f}"
        cents = "-" if cents is None else f"{cents:.2f}"
        ad_cents = "-" if ad_cents is None else f"{ad_cents:.1f}"
        saves = "-" if saves is None else f"{saves:.2f}"
        status += "  <- current plan" if is_current else ""
        print(f"{rank or '-':<5}{ad_rank or '-':<8}{ad_cents:>6}  {company[:26]:<28}{product[:36]:<38}{cost:>9}{cents:>7}{saves:>9}{credit:>7}{near:>5}{term or '-':>5}  {status}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    usage = parser.add_mutually_exclusive_group()
    usage.add_argument("--usage", default="private/monthly_usage.csv", help="CSV with month and kwh columns")
    usage.add_argument("--flat-kwh", type=float, metavar="KWH",
                       help="example usage: the same kWh every month. Reads nothing from private/")
    parser.add_argument("--current-plan", default="private/current_plan.json", help="skipped if missing")
    parser.add_argument("--verified-only", action="store_true", help="leave out plans marked needs_review")
    parser.add_argument("--db", help="default: data/texas_power.duckdb, or data/flat_usage.duckdb with --flat-kwh")
    parser.add_argument("--method", default="claude_code", help="extraction method to rank")
    args = parser.parse_args()

    if args.flat_kwh is not None:
        usage_rows, current_plan, name = flat_usage(args.flat_kwh), None, "flat_usage.duckdb"
    else:
        usage_rows, name = read_usage(args.usage), "texas_power.duckdb"
        current_plan = args.current_plan if Path(args.current_plan).exists() else None
    db_path = args.db or DATA_DIR / name
    load(db_path, DATA_DIR, usage_rows, current_plan)
    build(db_path, args.method, verified_only=args.verified_only)
    with duckdb.connect(str(db_path), read_only=True) as con:
        rows = con.execute("""
            select is_full_year, cost_rank, advertised_rank, advertised_cents_1000, company, product, annual_cost_usd,
                   avg_cents_per_kwh, savings_vs_current_usd,
                   credit_months, near_credit_threshold_months, term_months, verification_status, is_current
            from marts.plan_ranking order by is_full_year desc, cost_rank nulls last, company""").fetchall()
        left_out = con.execute("""
            select o.company, o.product, t.reasons
            from raw.efl_terms as t inner join raw.offers as o using (id_key)
            where t.method = ? and t.status <> 'ok' order by t.reasons, o.company""", [args.method]).fetchall()
    print_plans("Contracts of 12 months or more", [row for row in rows if row[0]])
    print_plans("Shorter contracts, ranked apart. The price after they end is unknown, so the year assumes it stays",
                [row for row in rows if not row[0]])
    if args.verified_only:
        print(f"\n{len(left_out)} plans left out, not verified:")
        for company, product, reasons in left_out:
            print(f"  {company[:26]:<28}{product[:36]:<38}{reasons}")


if __name__ == "__main__":
    main()
