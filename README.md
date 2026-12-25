# ats-jobs-salary-normalizer

Zero-dependency Python 3.10+ library and CLI for extracting and normalizing job compensation bands across **Greenhouse**, **Lever**, and **Ashby** feeds into tabular annual USD records.

Public ATS endpoints mix structured fields (`pay_input_ranges` in cents on Greenhouse, `salaryRange` objects on Lever, `compensationTierSummary` strings on Ashby) with unstandardized HTML/text descriptions (`$165,000 - $210,000`, `£110k - £140k / yr`, `$85/hr`, `CA$130,000`). This module resolves structured fields first, falls back to HTML-unescaped text parsing, scales hourly/weekly/monthly pay to a 2,080-hour annual baseline, and outputs clean dictionaries ready for `pandas.DataFrame` or `polars.DataFrame`.

## Installation

```bash
pip install git+https://github.com/devtino2605/ats-jobs-salary-normalizer.git
```

Or copy `ats_normalizer.py` directly into an ETL pipeline (Python standard library only).

## Python Usage (Pandas / Polars / DuckDB Ready)

```python
import pandas as pd
from ats_normalizer import normalize_records

postings = [
    {
        "id": 99281,
        "title": "Staff Data Engineer",
        "location": {"name": "Remote - US"},
        "pay_input_ranges": [{"min_cents": 18500000, "max_cents": 22500000, "currency_type": "USD"}],
    },
    {
        "id": "lv-202",
        "text": "Analytics Engineer",
        "categories": {"location": "London (Remote)"},
        "descriptionPlain": "Base range £110k - £140k / yr",
    },
]

df = pd.DataFrame(normalize_records("auto", postings))
print(df[["ats", "title", "source_currency", "min_usd_annual", "max_usd_annual", "extraction_source"]])
```

Pass `fx_rates={"EUR": 1.09, "GBP": 1.28, ...}` to `normalize_records()` or `extract_usd_band()` to pin historical FX rates for reproducible warehouse backfills.

## CLI Usage

```bash
# Run built-in verification sample
python ats_normalizer.py --demo

# Convert a saved Greenhouse / Lever / Ashby JSON or JSONL dump directly to CSV
python ats_normalizer.py --input boards_dump.json --format csv > normalized_jobs.csv
```

## Running Tests

```bash
python -m unittest discover -s tests -v
```

## Limitations

- Built-in FX table uses static reference rates (`USD`, `EUR`, `GBP`, `CAD`, `AUD`, `SGD`, `CHF`) so offline runs remain deterministic; pass `fx_rates` for live or date-pinned FX conversion.
- Equity grants, sign-on bonuses, and variable OTE percentages are excluded from `min_usd_annual` / `max_usd_annual` base figures.

## Related Datasets & Bundles

Companion developer utilities and standalone packs are available on the [IndieForge Store](https://indieforge-store.hoaicoder0503.workers.dev) with instant USDC (Base / Polygon / Arbitrum) or direct PayPal USD (`hoaicalm@gmail.com`) checkout:

- **Storefront Catalog (USDC & PayPal USD):** [https://indieforge-store.hoaicoder0503.workers.dev](https://indieforge-store.hoaicoder0503.workers.dev)
- **Direct PayPal Support (`hoaicalm@gmail.com`):** Available for instant USD checkout on all IndieForge packs ($4.74–$11.40).

## License

MIT
