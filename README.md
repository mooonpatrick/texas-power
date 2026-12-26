# Texas Electricity Plan Analyzer

Texas electricity plans are advertised by their price at exactly 1,000 kWh. Many include bill
credits that disappear below that level, so the real cost can be very different. This project reads
the Electricity Facts Label (EFL) of each plan to work out what it costs at any usage.

## Result: the cheapest advertised plans cost the most at 300 kWh

For a home that uses 300 kWh every month, the three plans with the lowest advertised prices are the three most
expensive of the 29 compared. Each depends on a $125 bill credit, paid only in months with at least 1,000 kWh.

![The Streamlit page at 300 kWh a month: the bill for Budget Power Prime 12 falls from $186.13 at 999 kWh to $61.31 at 1,000 kWh](docs/app.jpg)

| Plan | Advertised price at 1,000 kWh | Advertised rank | Cost per year at 300 kWh | Actual rank |
|---|---:|---:|---:|---:|
| Energy Texas No Bull 12 * | 11.8¢ | 4 (tie) | $425.73 | 1 (tie) |
| Rhythm Digital Choice 12 * | 11.8¢ | 4 (tie) | $425.73 | 1 (tie) |
| Budget Power No Gimmicks 12 | 11.8¢ | 4 (tie) | $467.55 | 3 |
| Varsity Energy TOUCHDOWN 12 | 12.1¢ | 7 | $475.00 | 4 |
| … | | | | |
| Budget Power Prime 12 | **6.1¢** | **1** | **$711.88** | **27** |
| Gexa Energy Gexa Choice Plus 12 | **6.3¢** | **2** | **$719.44** | **28** |
| Chariot Energy GridPlus 12 | **6.9¢** | **3** | **$741.04** | **29** |

\* Includes a $5 monthly credit that requires autopay and paperless billing.

- The usage is an example, 300 kWh in each of 12 months, not a real household.
- Claude read the prices from the PDFs. A person has checked 24 of the 50 labels, which cover 12 of the 29 plans
  ranked here. A person also checked the two cheapest and the three most expensive plans in the table: their energy
  and delivery charges, credits, average prices and contract length, but not their termination fees.
- The 50 labels are a sample from the CenterPoint area, collected on 2026-12-26, not the whole market. The table
  ranks 29 of them. Another 13 are contracts under 12 months, ranked apart. The other 8 are left out because their
  recomputed prices did not match the label within 0.05¢ or could not be checked.
- Three of the excluded plans have the same $125 credit. They differ from the label by 0.061¢, just over the limit, and would cost about $870 a year.
- Every plan uses the same delivery rates ($4.90 a month plus 6.5611¢ per kWh). Taxes are not included.

Reproduce it with `python -m efl.rank --flat-kwh 300 --verified-only` after collecting and extracting the labels.

## Status

Collection, the rule-based extractor, price verification, the DuckDB warehouse built with dbt, the yearly ranking
and the Streamlit page all work. The Claude API extractor is written but has not been run on real labels. Claude
read the 50 labels in an interactive Claude Code session instead (`--method claude_code`), so those results are not
automated.

Field accuracy was measured on 24 labels. Claude filled in the answers and a person checked them against the PDFs.
The other 26 labels are not scored. A person has partly checked five of them, as described above.

Daily runs are planned.

## Usage

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m efl.collect --tdu CENTERPOINT --limit 10
.venv/bin/python -m efl.run --method rules
.venv/bin/python -m efl.run --method llm    # prints a cost estimate, sends nothing
.venv/bin/python -m efl.rank                # needs private/monthly_usage.csv
.venv/bin/python -m efl.rank --flat-kwh 300 --verified-only   # example usage, no private files
.venv/bin/python -m efl.label               # table for reviewing the answers, saved to evaluation/truth.csv
.venv/bin/python -m efl.evaluate            # field accuracy against those values
.venv/bin/python -m efl.export_app          # updates app/plans.json, the public prices the page reads
.venv/bin/python -m pytest
```

The web page needs no collected data, because its prices are in the repository:

```bash
.venv/bin/python -m streamlit run app/streamlit_app.py
```

The Claude extractor needs `ANTHROPIC_API_KEY` or `ant auth login`
([CLI setup](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)).
Paid calls run only with `--accept-cost`.

## Verification

Average prices at 500, 1,000 and 2,000 kWh are recomputed from the extracted terms and compared with
the label and the Power to Choose listing. Like the labels, the check includes autopay credits and 1/12 of a
required sign-up fee. A difference above 0.05¢, half of the last printed digit,
or a missing price marks the plan `needs_review`.

## Accuracy

| Method | All fields | Fields the label states | Missed | Wrong |
|---|---:|---:|---:|---:|
| Rules | 88% (294/336) | 80% (169/210) | 41 | 1 |
| Claude, in a Claude Code session | 100% (336/336) | 100% (210/210) | 0 | 0 |

"All fields" also counts a field left empty when the label does not state it, so the second column is the
stricter one.

- The Claude score may be higher than its real accuracy. Claude filled in the answers in `evaluation/truth.csv`
  first. A person then compared all 24 labels with the PDFs and changed nothing. Because the answers were not typed
  independently, a mistake Claude made both times could have been overlooked.
- Autopay credits and sign-up fees are not scored.

`efl.label` shows each PDF next to its answers and never displays extracted values. A person ticks
"Human reviewed" after comparing a row with the PDF, which fills the `human_reviewed` column.
`efl.evaluate` reports accuracy per field, the share found when the label states a value, and how many
were missed or wrong.

The sample is small. Fifty labels from 25 companies were collected, and accuracy is measured on 24 of them, with 14
fields each. They are one random label per company, drawn with a fixed seed before any new label was extracted
(`evaluation/sample.json`). The other 26 are not scored.

- The first ten labels were seen while the rules were being written. They are not in the sample and are
  scored apart. Nine of the 24 sample labels come from companies among those ten, with similar layouts.
- Claude read the 40 new labels without running the rules on them or opening the answers.
- With 24 labels, one label moves a field by about 4 percentage points.

## Yearly ranking

`efl.rank` loads the collected files into DuckDB, runs the dbt project in `warehouse/` and ranks plans
by 12 months of usage. Each month includes the energy, base and delivery charges, the minimum usage
fee and any bill credit earned at that month's usage.

- Autopay is assumed to stay on, so autopay credits count and fees for not using it do not. A required sign-up
  fee is added once. Neither field is part of the accuracy score.
- Contracts under 12 months are ranked apart, because the price after they end is unknown.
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
