# Texas Electricity Plan Analyzer

Texas electricity plans are advertised by their price at exactly 1,000 kWh. Many include bill
credits that disappear below that level, so the real cost can be very different. This project reads
the Electricity Facts Label (EFL) of each plan to work out what it costs at any usage.

## Status

Working: collection, a rule-based extractor, price verification, a DuckDB warehouse built with dbt,
and a yearly cost ranking.
Written but not yet run on real labels: the Claude API extractor. Ten labels were read by Claude in an
interactive Claude Code session instead (`--method claude_code`). That is not an automated or blind result.
Planned: accuracy evaluation, Streamlit app, daily runs.

## Usage

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m efl.collect --tdu CENTERPOINT --limit 10
.venv/bin/python -m efl.run --method rules
.venv/bin/python -m efl.run --method llm    # prints a cost estimate, sends nothing
.venv/bin/python -m efl.rank                # needs private/monthly_usage.csv
.venv/bin/python -m pytest
```

The Claude extractor needs `ANTHROPIC_API_KEY` or `ant auth login`
([CLI setup](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)).
Paid calls run only with `--accept-cost`.

## Verification

Average prices at 500, 1,000 and 2,000 kWh are recomputed from the extracted terms and compared with
the label and the Power to Choose listing. A difference above 0.05¢, half of the last printed digit,
or a missing price marks the plan `needs_review`.

## Yearly ranking

`efl.rank` loads the collected files into DuckDB, runs the dbt project in `warehouse/` and ranks plans
by 12 months of usage. Each month includes the energy, base and delivery charges, the minimum usage
fee and any bill credit earned at that month's usage.

- Usage is a CSV with `month` (`2026-01`) and `kwh` columns, covering 12 consecutive months.
- Delivery rates change over time, so labels issued on different dates are not comparable as printed.
  The ranking applies one set of CenterPoint rates to every plan. Verification still uses each label's own.
- An optional `private/current_plan.json` adds your own plan to the ranking.
- Taxes are not included. Tests use made-up usage and compare the SQL with the Python calculation.

## Data

Offers come from the export on [powertochoose.org](https://www.powertochoose.org). The collector
checks `robots.txt` on each host, waits between requests and skips sites that disallow access.
Downloaded files are not included in this repository.

Time-of-use and prepaid plans are not supported yet.
