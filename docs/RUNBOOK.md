# Runbook

**SLA**: the sign-off for business day D is written by 06:00 UTC on D+1 (two runs: 23:37 and 04:47 UTC the day before).

| Symptom | Action |
|---|---|
| Day is `BLOCKED` | Open `signoff/<date>.json`, read `blocking`. A real source error: wait for the next run. A real market event: add an entry to `overrides/overrides.yaml` in a pull request (`series`, `date`, `check`, `reason` of at least 15 characters, `reviewer` other than the author, `expires` at most 90 days after the date). CI runs `mdq check-overrides` and rejects a malformed entry. After the expiry the finding comes back. |
| Push alert on your phone | Set the repository secret `MDQ_NTFY_TOPIC` to a topic name of your choice and subscribe to `https://ntfy.sh/<topic>` (free, no account). The alert is sent when the day is `BLOCKED`; a failed alert never fails the run. Without the secret nothing is sent. |
| `incidents` table has a row | A source answered 429/5xx after 4 attempts, or its format changed. Check the `contract` workflow; the report is still produced. |
| `svensson` ERROR | The ECB published curve parameters that do not reproduce its own rates (above 0.1 bp). Report to the ECB data desk; the day stays blocked until reviewed. |
| `cross_source` or `peer_residual` WARN on a volatile day | Usually a real market move (`docs/LABELS.md` has the measured precision of each check). A WARN never blocks; read the confirmed-moves section of the report before deciding. |
| The daily job restores or backfills again | The CI cache (evicted after 7 days without a run) is gone. The job first restores the Parquet copy from the `data` branch (silver observations of ECB, Treasury and FRED, revisions included), then backfills what is missing. Yahoo history is not on the `data` branch (licence) and is fetched again, as-of today. Raw files from before the eviction are lost. |
| The `data` branch is missing or corrupt | The next daily run rebuilds it with `mdq export` and force-pushes a fresh orphan commit. To rebuild locally: `mdq backfill --start 2010-01-01`, then `mdq export`. |
| A series is empty after a source change | `mdq qc` reports a `no_data` ERROR. Fix the connector or the series code in `catalog/series.yaml`; the contract workflow shows which endpoint changed. |
