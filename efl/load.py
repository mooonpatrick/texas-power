"""Load collected files into the raw schema of a DuckDB database."""
import csv
import json
import re
from pathlib import Path

import duckdb

from efl.collect import load_offers
from efl.schema import EflTerms
from efl.verify import USAGE_LEVELS, verify

OFFER_COLUMNS = {
    "idKey": "id_key", "TduCompanyName": "tdu", "RepCompany": "company", "Product": "product",
    "RateType": "rate_type", "Language": "language", "TermValue": "term_months",
    "kwh500": "listed_usd_500", "kwh1000": "listed_usd_1000", "kwh2000": "listed_usd_2000",
}

CURRENT = "current"


def read_usage(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = [(r["month"].strip(), float(r["kwh"]), r.get("source") or None, r.get("note") or None)
                for r in csv.DictReader(f)]
    for month, kwh, *_ in rows:
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month):
            raise ValueError(f"month must look like 2026-01, got {month!r}")
        if not 0 <= kwh < float("inf"):
            raise ValueError(f"kwh for {month} must be zero or more")
    return rows


def flat_usage(kwh):
    """Example usage: the same kWh in each month of a year."""
    if not 0 < kwh < float("inf"):
        raise ValueError("flat usage must be more than zero")
    return [(f"2026-{month:02d}", kwh, "flat example", None) for month in range(1, 13)]


def read_terms(data_dir, records):
    rows = []
    for folder in sorted((Path(data_dir) / "extracted").iterdir()):
        for record in records:
            path = folder / f"{record['idKey']}.json"
            if not path.exists():
                continue
            saved = json.loads(path.read_text())
            if saved["sha256"] != record["sha256"]:
                continue
            terms = EflTerms(**saved["terms"])
            listed = {kwh: float(record[f"kwh{kwh}"]) * 100 for kwh in USAGE_LEVELS}
            result = verify(terms, listed)
            rows.append((record["idKey"], folder.name, result["status"], "; ".join(result["reasons"]),
                         terms.model_dump_json()))
    return rows


def read_current_plan(path, collected):
    """The user's own plan as one offer row and one terms row."""
    plan = json.loads(Path(path).read_text())
    terms = EflTerms(**plan["terms"])
    offer = {"id_key": CURRENT, "tdu": plan["tdu"], "company": plan["company"], "product": plan["product"]}
    offer_row = (*(offer.get(c) for c in OFFER_COLUMNS.values()), collected)
    result = verify(terms)
    return offer_row, (CURRENT, CURRENT, result["status"], "; ".join(result["reasons"]), terms.model_dump_json())


def _replace_table(con, name, columns, rows):
    con.execute(f"create or replace table raw.{name} ({columns})")
    if rows:
        con.executemany(f"insert into raw.{name} values ({', '.join('?' * len(rows[0]))})", rows)


def load(db_path, data_dir, usage_rows, current_plan_path=None):
    data_dir = Path(data_dir)
    manifest = json.loads((data_dir / "manifest.json").read_text())
    collected = manifest["collected"]
    offers = load_offers(data_dir / f"offers_{collected}.csv")
    offer_rows = [(*(o[c] for c in OFFER_COLUMNS), collected) for o in offers]
    term_rows = read_terms(data_dir, manifest["saved"])
    if current_plan_path:
        offer_row, term_row = read_current_plan(current_plan_path, collected)
        offer_rows.append(offer_row)
        term_rows.append(term_row)

    with duckdb.connect(str(db_path)) as con:
        con.execute("begin")
        con.execute("create schema if not exists raw")
        _replace_table(con, "offers", ", ".join(f"{c} varchar" for c in OFFER_COLUMNS.values())
                       + ", collected_on date", offer_rows)
        _replace_table(con, "efl_terms", "id_key varchar, method varchar, status varchar, reasons varchar, terms json", term_rows)
        _replace_table(con, "monthly_usage", "month varchar, kwh double, source varchar, note varchar", usage_rows)
        con.execute("commit")
