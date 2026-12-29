# Accuracy evaluation (Week 4)

The evaluation set measures extraction accuracy on a fixed set of synthetic
documents (see *Limits* below). It is the release gate for Week 4: a build is only shippable when
every case matches its expected values and overall check accuracy is at least
**95%**.

## How it runs

```
python scripts/run_evaluation.py
python scripts/run_evaluation.py --json evaluation-report.json
python scripts/run_evaluation.py --min-accuracy 0.95
```

The script uses the in-memory test database and a temporary private-storage
folder, so it never touches development data. It exits non-zero when a case
mismatches or overall check accuracy falls below the threshold. The same set runs
under pytest as `tests/test_evaluation.py`.

## What a case checks

Each case is built at run time, so no binary fixtures are committed. A case
declares:

- `kind` - the reader under test: `csv`, `xlsx`, `pdf`, `scan_pdf` or `png`.
- `expected` - the normalized value every field must produce (`""` means the
  pipeline must not invent a usable value).
- `expected_status` - the job status the case must end in.
- `requires_ocr` - skipped (not failed) when Tesseract is not installed.

Every case contributes five checks: the four invoice fields plus the job
status. The score for a case is `matched/5`, and the aggregate below is the
share of checks that matched.

## Cases

| Case | Kind | What it pins |
|---|---|---|
| `csv-clean` | CSV | Baseline spreadsheet extraction and auto-completion |
| `xlsx-typed-cells` | Excel | Real date and number cells, alias headers |
| `pdf-text-layer` | PDF | Text-layer extraction at 0.72 confidence, so review |
| `scanned-pdf` | Scanned PDF | OCR path, review required (skipped without Tesseract) |
| `png-scan` | PNG | OCR path for images (skipped without Tesseract) |
| `csv-date-dmy` | CSV | `dd/mm/yyyy` becomes ISO `yyyy-mm-dd` |
| `csv-currency-total` | CSV | `₹1,250.75` becomes `1250.75` |
| `csv-zero-total` | CSV | Zero is a valid amount, not a defect |
| `csv-unicode-name` | CSV | Non-ASCII customer names survive unchanged |
| `pdf-currency-total` | PDF | Currency symbol before the amount is tolerated |
| `pdf-quantity-before-total` | PDF | `Total items` and `Total weight` lines are never read as the amount |
| `csv-defects` | CSV | Short name, bad date and non-numeric amount are flagged |
| `csv-negative-total` | CSV | Negative amount is rejected |
| `csv-future-date` | CSV | Future invoice date is rejected |
| `csv-missing-total` | CSV | An absent optional field still needs review |
| `xlsx-formula-cells` | Excel | A formula cell is never evaluated |

## Metrics

The runner reports three views so a regression can be located quickly:

- **Per case** - `matched/checked` and `ok`/`MISMATCH`, with every mismatched
  field printed as `expected X, got Y`.
- **Per field** - accuracy for `invoice_number`, `customer_name`,
  `invoice_date` and `total_amount`.
- **Per reader** - accuracy for each input kind, which shows whether a problem
  is in one reader (for example OCR) or in normalization shared by all readers.

`--json` writes the same data as machine-readable JSON so CI can archive it or
a later run can compare against it.

## Current result

On a machine without Tesseract (the two OCR cases are skipped):

```
cases passed: 14/14
check accuracy: 70/70 (100%)
release threshold: 95%
```

With Tesseract installed the two OCR cases run as well: 16/16 cases and 80
checks.

## Release gate

`tests/test_evaluation.py::test_check_accuracy_above_the_release_gate` fails the
build when either condition is false:

1. every case that ran has no mismatches, and
2. overall check accuracy is at least `MIN_CHECK_ACCURACY` (0.95).

Lowering the threshold requires a documented reason in this file and in the
changelog, because it weakens the release gate.

## Limits

A score of 100% here means the pipeline handles every case in this file. It is
not an estimate of accuracy on real invoices:

- The cases are synthetic and were written by the same team that wrote the
  extraction rules, so they favour the rules.
- The scanned PDF and PNG cases are clean rendered text. They do not cover blur,
  skew, noise, stamps, handwriting or multi-column layouts.
- There are 16 cases and 80 checks, which is too few to claim a precise rate.
- Only the first data row of a CSV or Excel file is read.

Before relying on the numbers with real documents, add a sample of real (or
realistically degraded) invoices and re-run the evaluation.
