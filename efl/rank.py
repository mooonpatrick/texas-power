"""Rank plans by what they would cost over 12 months of real usage."""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import duckdb

from efl.collect import DATA_DIR
from efl.load import load

PROJECT_DIR = Path(__file__).parent.parent / "warehouse"


def build(db_path, method, **variables):
    command = [sys.executable, "-m", "dbt.cli.main", "build", "--project-dir", PROJECT_DIR,
               "--profiles-dir", PROJECT_DIR, "--vars", json.dumps({"extraction_method": method, **variables})]
    env = {**os.environ, "TEXAS_POWER_DB": str(Path(db_path).resolve())}
    result = subprocess.run(command, env=env, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(f"dbt build failed\n{result.stdout[-3000:]}{result.stderr[-1000:]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--usage", default="private/monthly_usage.csv", help="CSV with month and kwh columns")
    parser.add_argument("--current-plan", default="private/current_plan.json", help="skipped if missing")
    parser.add_argument("--db", default=DATA_DIR / "texas_power.duckdb")
    parser.add_argument("--method", default="claude_code", help="extraction method to rank")
    args = parser.parse_args()

    current_plan = args.current_plan if Path(args.current_plan).exists() else None
    load(args.db, DATA_DIR, args.usage, current_plan)
    build(args.db, args.method)
    with duckdb.connect(str(args.db), read_only=True) as con:
        rows = con.execute("""
            select cost_rank, company, product, annual_cost_usd, avg_cents_per_kwh, savings_vs_current_usd,
                   credit_months, near_credit_threshold_months, term_months, verification_status, is_current
            from marts.plan_ranking order by cost_rank nulls last, company""").fetchall()
    print(f"{'rank':<5}{'company':<28}{'product':<38}{'year $':>9}{'c/kWh':>7}{'saves $':>9}{'credit':>7}{'near':>5}{'term':>5}  status")
    for rank, company, product, cost, cents, saves, credit, near, term, status, is_current in rows:
        cost = "-" if cost is None else f"{cost:.2f}"
        cents = "-" if cents is None else f"{cents:.2f}"
        saves = "-" if saves is None else f"{saves:.2f}"
        status += "  <- current plan" if is_current else ""
        print(f"{rank or '-':<5}{company[:26]:<28}{product[:36]:<38}{cost:>9}{cents:>7}{saves:>9}{credit:>7}{near:>5}{term or '-':>5}  {status}")


if __name__ == "__main__":
    main()
