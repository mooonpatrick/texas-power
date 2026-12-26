# Texas Electricity Plan Analyzer

Computes what Texas electricity plans really cost at a given usage, from Power to Choose offers and EFL PDFs.

## Rules
- Never use an employer's code, data or accounts.
- Never commit addresses, account or meter numbers, bills, usage files, API keys or anything in `data/`.
- State the cost before running anything paid. Claude API calls need `--accept-cost`.
- Report only numbers produced by an actual run.
- Extraction: use null for values the label does not state. Never guess.
- Verification: do not raise the 0.05¢ tolerance to make a plan pass. Mark it `needs_review`.
- Ranking: price every plan with the same delivery rates, set in `warehouse/dbt_project.yml`.
- Collection: check `robots.txt`, wait between requests, skip sites that disallow access.
- Write code, comments, docs, commit messages and UI text in English. Comment only where needed.
- Commit or push only when asked.

## Commands
- `python -m efl.collect`
- `python -m efl.run --method rules`
- `python -m efl.rank` (reads `private/`, runs dbt in `warehouse/`)
- `python -m pytest`
