"""Local web table for filling in and reviewing the correct values of each EFL."""
import argparse
import csv
import html
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from efl.collect import MANIFEST
from efl.sample import sample_ids
from efl.schema import EflTerms
from efl.verify import verify

TRUTH = Path(__file__).parent.parent / "evaluation" / "truth.csv"
FIELDS = {  # column: heading
    "base_charge_usd": "Base charge $/month",
    "energy_tiers": "Energy ¢/kWh",
    "delivery_fixed_usd": "Delivery $/month",
    "delivery_cents_per_kwh": "Delivery ¢/kWh",
    "delivery_included_in_energy": "Delivery bundled? (y)",
    "usage_credits": "Bill credits $",
    "min_usage_fee_usd": "Min usage fee $",
    "min_usage_fee_below_kwh": "Fee below kWh",
    "stated_avg_cents_500": "Avg ¢ at 500",
    "stated_avg_cents_1000": "Avg ¢ at 1000",
    "stated_avg_cents_2000": "Avg ¢ at 2000",
    "term_months": "Term months",
    "termination_fee_usd": "Exit fee $ flat",
    "termination_fee_per_month_usd": "Exit fee $ per month left",
}


def _number(text):
    if not re.fullmatch(r"\d+(\.\d+)?|\.\d+", text := text.strip().replace(",", "")):
        raise ValueError(f"not a number: {text!r}")
    return float(text)


def _ranges(text):
    """'0-1000: 8.5; 1000+: 14' as (low, high, value) tuples."""
    for part in filter(str.strip, text.split(";")):
        match = re.fullmatch(r"\s*([\d,]+)\s*(?:\+|-\s*([\d,]+))\s*:\s*(\S+)\s*", part)
        if not match:
            raise ValueError(f"write ranges like 1000+: 125, got {part.strip()!r}")
        low, high, value = match.groups()
        yield _number(low), high and _number(high), _number(value)


def parse_field(name, text):
    """Typed text as a schema value. Empty means the label does not state it."""
    text = text.strip()
    if name == "usage_credits":
        return [{"amount_usd": v, "min_kwh": low, "max_kwh": high} for low, high, v in _ranges(text)]
    if not text:
        return None
    if name == "energy_tiers":
        tiers = _ranges(text) if ":" in text else [(0, None, _number(text))]
        return [{"from_kwh": low, "to_kwh": high, "cents_per_kwh": v} for low, high, v in tiers]
    if name == "delivery_included_in_energy":
        if text.lower() != "y":
            raise ValueError("type y or leave empty")
        return True
    return _number(text)


def parse_row(row):
    return EflTerms(**{name: parse_field(name, row[name]) for name in FIELDS})


def read_truth(path=TRUTH):
    if not Path(path).exists():
        return {}
    with open(path, encoding="utf-8", newline="") as f:
        return {row["idKey"]: {"human_reviewed": "", **row} for row in csv.DictReader(f)}


def write_truth(rows, path):
    temporary = Path(path).with_suffix(".tmp")
    with open(temporary, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, ["idKey", "sha256", "checked", "human_reviewed", *FIELDS], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows.values())
    temporary.replace(path)


def load_rows(records, path):
    """One row per PDF. A row typed for another version of the PDF starts over."""
    saved = read_truth(path)
    rows = {}
    for r in records:
        row = saved.get(r["idKey"])
        if not row or row["sha256"] != r["sha256"]:
            row = {"idKey": r["idKey"], "sha256": r["sha256"], "checked": "", "human_reviewed": "",
                   **dict.fromkeys(FIELDS, "")}
        rows[r["idKey"]] = row
    return rows


def update_row(row, values):
    """Apply typed values and return a message about anything to look at again. Reviewed implies checked."""
    row.update({name: str(values.get(name, "")).strip() for name in FIELDS})
    row["checked"] = row["human_reviewed"] = ""
    try:
        terms = parse_row(row)
    except ValueError as error:
        return str(error).splitlines()[0]
    reviewed = values.get("human_reviewed")
    if not (values.get("checked") or reviewed):
        return ""
    row["checked"] = "yes"
    row["human_reviewed"] = "yes" if reviewed else ""
    reasons = verify(terms)["reasons"]
    return "saved" if not reasons else "saved, but look again: " + "; ".join(reasons)


PAGE = """<!doctype html><meta charset="utf-8"><title>EFL answers</title>
<style>
body{margin:0;font:13px system-ui;height:100vh;display:flex;flex-direction:column}
p{margin:6px 10px}#table{flex:1;overflow:auto}iframe{height:55vh;border:0;border-top:3px solid #888}
table{border-collapse:collapse}th,td{border:1px solid #ccc;padding:3px 5px;text-align:left}
thead th{position:sticky;top:0;background:#eee;z-index:2;min-width:70px}
tbody th{position:sticky;left:0;background:#fff;min-width:210px;font-weight:400}
input[type=text]{width:72px}input.wide{width:150px}tr.done>*{background:#fff6d6}tr.reviewed>*{background:#e5f5e5}tr.sample>th{font-weight:600}tr.open>th{outline:2px solid #06c}
.msg{color:#b00;max-width:250px}
</style>
<p>Click a plan to open its PDF below. Type only what the label prints. <b>Leave a cell empty if the label does not
state it or says there is no such fee</b>, and type 0 only if it prints 0. Tick <b>Filled in</b> when the row is
complete. Tick <b>Human reviewed</b> only after a person has compared every cell with the PDF. Editing a cell clears both.
<span id="count"></span><br>
Tiers: <code>0-1000: 8.5; 1000+: 14</code> &nbsp; Credits: <code>1000+: 125; 1000-1500: 50</code>
("exceeds 999 kWh" is <code>1000+</code>). Skip one-time, optional and autopay credits.</p>
<div id="table"><table><thead><tr><th>Plan</th>HEADINGS<th>Filled in</th><th>Human reviewed</th></tr></thead><tbody>ROWS</tbody></table></div>
<iframe name="pdf"></iframe>
<script>
const count = () => document.getElementById('count').textContent =
  document.querySelectorAll('tr.sample.done').length + ' of ' + document.querySelectorAll('tr.sample').length +
  ' sample labels filled in, ' + document.querySelectorAll('tr.sample.reviewed').length + ' human reviewed. Rows below them are optional and not scored with the sample.'
count()
document.querySelectorAll('tbody tr').forEach(tr => {
  tr.querySelector('a').onclick = () => {
    document.querySelectorAll('tr.open').forEach(x => x.classList.remove('open')); tr.classList.add('open') }
  tr.onchange = async e => {
    const box = tr.querySelector('[name=checked]'), reviewed = tr.querySelector('[name=human_reviewed]')
    const msg = tr.querySelector('.msg')
    if (e.target.type === 'text') box.checked = reviewed.checked = false
    if (e.target === reviewed && reviewed.checked) box.checked = true
    if (!box.checked) reviewed.checked = false
    const values = {checked: box.checked, human_reviewed: reviewed.checked}
    tr.querySelectorAll('[type=text]').forEach(i => values[i.name] = i.value)
    try {
      const r = await fetch('/save/' + tr.id, {method: 'POST', headers: {'Content-Type': 'application/json'},
                                               body: JSON.stringify(values)})
      if (!r.ok) throw 0
      const reply = await r.json()
      box.checked = reply.checked; reviewed.checked = reply.human_reviewed; msg.textContent = reply.message
    } catch { box.checked = reviewed.checked = false; msg.textContent = 'NOT SAVED: is the program still running?' }
    tr.classList.toggle('done', box.checked); tr.classList.toggle('reviewed', reviewed.checked); count()
  }
})
</script>"""


def render(records, rows, sample):
    body = []
    for r in sorted(records, key=lambda r: (r["idKey"] not in sample, r["RepCompany"].lower())):
        row = rows[r["idKey"]]
        cells = "".join(
            f'<td><input type="text" name="{name}" value="{html.escape(row[name])}"'
            f'{" class=wide" if name in ("energy_tiers", "usage_credits") else ""}></td>' for name in FIELDS)
        in_sample = r["idKey"] in sample
        classes = " ".join(["sample"] * in_sample + ["done"] * bool(row["checked"])
                           + ["reviewed"] * bool(row["human_reviewed"]))
        body.append(
            f'<tr id="{r["idKey"]}" class="{classes}"><th><a target="pdf" '
            f'href="/pdf/{r["idKey"]}">{html.escape(r["RepCompany"])}</a><br>{html.escape(r["Product"])} ({"check" if in_sample else "optional"})<div class="msg"></div></th>'
            f'{cells}<td><input type="checkbox" name="checked"{" checked" if row["checked"] else ""}></td>'
            f'<td><input type="checkbox" name="human_reviewed"{" checked" if row["human_reviewed"] else ""}></td></tr>')
    headings = "".join(f"<th>{h}</th>" for h in FIELDS.values())
    return PAGE.replace("HEADINGS", headings).replace("ROWS", "\n".join(body))


def make_handler(records, path):
    pdfs = {r["idKey"]: r["pdf"] for r in records}
    rows = load_rows(records, path)
    sample = set(sample_ids())

    class Handler(BaseHTTPRequestHandler):
        def reply(self, body, content_type):
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            plan_id = self.path.removeprefix("/pdf/")
            if self.path == "/":
                self.reply(render(records, rows, sample).encode(), "text/html; charset=utf-8")
            elif plan_id in pdfs:
                self.reply(Path(pdfs[plan_id]).read_bytes(), "application/pdf")
            else:
                self.send_error(404)

        def do_POST(self):
            row = rows.get(self.path.removeprefix("/save/"))
            if row is None or self.headers.get("Content-Type") != "application/json":
                return self.send_error(400)
            message = update_row(row, json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            write_truth(rows, path)
            self.reply(json.dumps({"checked": bool(row["checked"]), "human_reviewed": bool(row["human_reviewed"]),
                                   "message": message}).encode(), "application/json")

        def log_message(self, *args):
            pass

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--truth", type=Path, default=TRUTH)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    records = json.loads(MANIFEST.read_text())["saved"]
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(records, args.truth))
    print(f"{len(records)} labels. Open http://127.0.0.1:{args.port} (Ctrl-C to stop). Saving to {args.truth}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
