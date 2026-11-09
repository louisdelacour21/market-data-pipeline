# Runbook

**SLA**: the sign-off for business day D is written by 06:00 UTC on D+1 (two runs: 23:37 and 04:47 UTC the day before).

| Symptom | Action |
|---|---|
| Day is `BLOCKED` | Open `signoff/<date>.json`, read `blocking`. A real source error: wait for the next run. A real market event: add an entry to `overrides/overrides.yaml` in a pull request (series, date, check, reason, reviewed_by). |
| `incidents` table has a row | A source answered 429/5xx after 4 attempts, or its format changed. Check the `contract` workflow; the report is still produced. |
| `svensson` ERROR | The ECB published curve parameters that do not reproduce its own rates (above 0.1 bp). Report to the ECB data desk; the day stays blocked until reviewed. |
| Daily job backfills again | The CI cache was evicted. Raw-file history before today is lost; silver is rebuilt as-of today. |
