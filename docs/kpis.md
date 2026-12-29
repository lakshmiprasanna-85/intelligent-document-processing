# KPI definitions

Two kinds of numbers describe this system: **accuracy** (is the extraction right?)
and **operations** (how much human work and failure does it cause?). Accuracy comes
from the evaluation set; operations come from live data.

## Accuracy

| KPI | Definition | Source |
|---|---|---|
| Check accuracy | Matched checks / all checks. A case contributes 5 checks: the four invoice fields and the final job status | `python scripts/run_evaluation.py` |
| Field accuracy | The same ratio per field (`invoice_number`, `customer_name`, `invoice_date`, `total_amount`) | the evaluation script |
| Reader accuracy | The same ratio per reader (`csv`, `xlsx`, `pdf`, `scan_pdf`, `png`) | the evaluation script |

**Release gate:** overall check accuracy must be at least 95% and every case that
ran must match (`tests/test_evaluation.py`). Read the *Limits* section of
`evaluation.md` before quoting these numbers: the set is small and synthetic, so a
high score proves the rules work on those cases, not that real invoices will score the same.

## Operations

Print them with `python manage.py kpi_report` (add `--json` for machine-readable
output). The command covers every user's documents, so run it as an administrator.

| KPI | Formula | Why it matters |
|---|---|---|
| Jobs processed | Jobs with at least one attempt | The denominator for the rates below |
| Straight-through rate | Completed jobs that never entered review / jobs processed | The share of work that needs no human; the main automation benefit |
| Review rate | Jobs that entered review at least once / jobs processed | Human workload. Note it is expected to be high for PDFs, which always need review at the fixed 0.72 confidence |
| Failure rate | Jobs whose latest state is failed / jobs processed | Unreadable or corrupt files; each one appears in the error report |
| Retry rate | Jobs with more than one attempt / jobs processed | Flaky files or transient errors; at most 3 attempts per job |
| Mean extraction time | Start of the latest attempt to its "Extracted N invoice fields" log line | Processing speed, excluding any waiting for a reviewer |
| Mean review turnaround | Entering review to completion, for jobs a reviewer finished | How long documents wait for a person |
| Field correction rate | Fields changed by a reviewer / fields shown, across all review saves | Where the rules are wrong: a high rate means extraction needs work |
| Duplicate invoice numbers flagged | Current extracted fields in the `duplicate` state | Possible double submissions |
| Scheduled task success rate | Succeeded / finished task runs | Health of the automation |
| Reports generated | Count of Excel and PDF reports | Usage |

A rate shows **n/a** when its denominator is zero, so an empty system is never
shown as 0% or 100%.

### Example

Output on a small synthetic scenario (nine documents: five clean, two needing a
correction, one waiting for review and one corrupt file attempted twice):

```
Jobs processed                             9   Jobs that have been attempted at least once.
Straight-through rate                  55.6%   Completed without ever needing review.
Review rate                            33.3%   Jobs that needed a human at least once.
Failure rate                           11.1%   Jobs whose latest state is failed.
Retry rate                             11.1%   Jobs that needed more than one attempt.
Mean extraction time                  0.00 s   Start of the latest attempt to extracted fields.
Mean review turnaround                0.21 s   Entering review to completion.
Field correction rate                  50.0%   Fields a reviewer changed, over fields shown, across 2 review save(s).
Duplicate invoice numbers flagged          0   Current duplicate flags.
Scheduled task success rate              n/a   Finished task runs that succeeded.
Reports generated                          0   Excel and PDF reports, all users.
```

These are demo values from generated data, not results from real invoices.

## Targets

Only the accuracy gate has a target (95%). The operational KPIs have no agreed
targets yet; record a baseline on real documents first, then set them. Suggested
starting points to discuss: failure rate under 5%, and a correction rate that falls
release over release.

## Known measurement limits

- The correction rate is read from the log line a review save writes ("Reviewer saved
  corrections to N of 4 fields"). Changing that wording breaks it; `tests/test_kpis.py`
  will fail if that happens.
- Timings come from log timestamps, so they are only as precise as the database clock.
- Straight-through and review rates use the job log, so they only cover jobs processed
  since the log existed.
