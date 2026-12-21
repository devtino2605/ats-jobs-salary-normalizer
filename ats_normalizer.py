#!/usr/bin/env python3
"""
ats_normalizer.py - Zero-dependency Python 3.10+ library and CLI for normalizing
compensation ranges across Greenhouse, Lever, and Ashby job feeds into annual USD.
"""
from __future__ import annotations

import argparse
import csv
import html
import io
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Mapping, Optional, Tuple

DEFAULT_FX_TO_USD: Dict[str, float] = {
    "USD": 1.0,
    "$": 1.0,
    "US$": 1.0,
    "EUR": 1.08,
    "\u20ac": 1.08,
    "GBP": 1.27,
    "\u00a3": 1.27,
    "CAD": 0.72,
    "CA$": 0.72,
    "C$": 0.72,
    "AUD": 0.65,
    "AU$": 0.65,
    "A$": 0.65,
    "SGD": 0.74,
    "S$": 0.74,
    "CHF": 1.13,
}

CURRENCY_CODE_MAP: Dict[str, str] = {
    "$": "USD",
    "US$": "USD",
    "USD": "USD",
    "\u20ac": "EUR",
    "EUR": "EUR",
    "\u00a3": "GBP",
    "GBP": "GBP",
    "CA$": "CAD",
    "C$": "CAD",
    "CAD": "CAD",
    "AU$": "AUD",
    "A$": "AUD",
    "AUD": "AUD",
    "S$": "SGD",
    "SGD": "SGD",
    "CHF": "CHF",
}

PERIOD_MULTIPLIER: Dict[str, float] = {
    "year": 1.0,
    "yearly": 1.0,
    "annual": 1.0,
    "annually": 1.0,
    "yr": 1.0,
    "pa": 1.0,
    "month": 12.0,
    "monthly": 12.0,
    "mo": 12.0,
    "week": 52.0,
    "weekly": 52.0,
    "wk": 52.0,
    "day": 260.0,
    "daily": 260.0,
    "hour": 2080.0,
    "hourly": 2080.0,
    "hr": 2080.0,
}

_CUR_TOKEN = r"(?:US\$|CA\$|AU\$|C\$|A\$|S\$|USD|EUR|GBP|CAD|AUD|SGD|CHF|[\$\u20ac\u00a3])"
_NUM_TOKEN = r"(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?\s*[kK]|\d{2,6}(?:\.\d+)?)"
_SEP_TOKEN = r"(?:\s*(?:[-\u2013\u2014]|to)\s*)"
_PER_TOKEN = r"(?:\s*(?:/\s*|per\s+|a\s+|p\.?\s*)(?P<per>year|yearly|annual|annually|yr|pa|month|monthly|mo|week|weekly|wk|day|daily|hour|hourly|hr))?"

SALARY_RE = re.compile(
    rf"(?P<cur>{_CUR_TOKEN})\s*(?P<lo>{_NUM_TOKEN})"
    rf"(?:{_SEP_TOKEN}(?:{_CUR_TOKEN}\s*)?(?P<hi>{_NUM_TOKEN}))?"
    rf"{_PER_TOKEN}",
    re.IGNORECASE,
)

HTML_TAG_RE = re.compile(r"<[^>]+>")


@dataclass(frozen=True)
class NormalizedJob:
    ats: str
    job_id: str
    title: str
    location: str
    remote: bool
    source_currency: Optional[str]
    source_period: Optional[str]
    min_usd_annual: Optional[float]
    max_usd_annual: Optional[float]
    extraction_source: str


def _parse_num(raw: str) -> float:
    cleaned = raw.strip().lower().replace(",", "").replace(" ", "")
    if cleaned.endswith("k"):
        return float(cleaned[:-1]) * 1000.0
    return float(cleaned)


def _infer_period(lo: float, explicit_period: Optional[str]) -> str:
    if explicit_period:
        p = explicit_period.strip().lower().rstrip(".")
        if p in PERIOD_MULTIPLIER:
            return p
        for key in PERIOD_MULTIPLIER:
            if key in p:
                return key
    if lo < 300:
        return "hour"
    if lo < 18000:
        return "month"
    return "year"


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    unescaped = html.unescape(raw)
    return HTML_TAG_RE.sub(" ", unescaped)


def _convert_band(
    lo: float,
    hi: float,
    currency_token: str,
    period_token: Optional[str],
    fx_rates: Optional[Mapping[str, float]] = None,
) -> Tuple[Optional[str], Optional[str], Optional[float], Optional[float]]:
    if lo <= 0 or hi <= 0:
        return None, None, None, None
    if hi < lo:
        lo, hi = hi, lo
    rates = DEFAULT_FX_TO_USD if fx_rates is None else fx_rates
    cur_upper = currency_token.strip().upper()
    canonical_cur = CURRENCY_CODE_MAP.get(cur_upper, cur_upper)
    fx = rates.get(cur_upper, rates.get(canonical_cur, 1.0))
    period = _infer_period(lo, period_token)
    mult = PERIOD_MULTIPLIER.get(period, 1.0)
    return (
        canonical_cur,
        period,
        round(lo * mult * fx, 2),
        round(hi * mult * fx, 2),
    )


def extract_compensation_details(
    text: str,
    fx_rates: Optional[Mapping[str, float]] = None,
) -> Tuple[Optional[str], Optional[str], Optional[float], Optional[float]]:
    cleaned = _strip_html(text or "")
    for match in SALARY_RE.finditer(cleaned):
        lo = _parse_num(match.group("lo"))
        hi = _parse_num(match.group("hi")) if match.group("hi") else lo
        if lo < 12 and not match.group("per"):
            continue
        cur, per, min_usd, max_usd = _convert_band(
            lo, hi, match.group("cur"), match.group("per"), fx_rates=fx_rates
        )
        if min_usd is not None:
            return cur, per, min_usd, max_usd
    return None, None, None, None


def extract_usd_band(
    text: str,
    fx_rates: Optional[Mapping[str, float]] = None,
) -> Tuple[Optional[float], Optional[float]]:
    _, _, min_usd, max_usd = extract_compensation_details(text, fx_rates=fx_rates)
    return min_usd, max_usd


def _extract_structured_band(
    item: Mapping[str, object],
    fx_rates: Optional[Mapping[str, float]] = None,
) -> Tuple[Optional[str], Optional[str], Optional[float], Optional[float]]:
    gh_ranges = item.get("pay_input_ranges")
    if isinstance(gh_ranges, list) and gh_ranges:
        first = gh_ranges[0]
        if isinstance(first, Mapping):
            min_c = first.get("min_cents")
            max_c = first.get("max_cents")
            cur = str(first.get("currency_type") or "USD")
            if isinstance(min_c, (int, float)) and min_c > 0:
                lo = float(min_c) / 100.0
                hi = float(max_c) / 100.0 if isinstance(max_c, (int, float)) and max_c > 0 else lo
                return _convert_band(lo, hi, cur, "year", fx_rates=fx_rates)

    lv_range = item.get("salaryRange")
    if isinstance(lv_range, Mapping):
        lo_raw = lv_range.get("min")
        hi_raw = lv_range.get("max")
        if isinstance(lo_raw, (int, float)) and lo_raw > 0:
            lo = float(lo_raw)
            hi = float(hi_raw) if isinstance(hi_raw, (int, float)) and hi_raw > 0 else lo
            cur = str(lv_range.get("currency") or "USD")
            interval = str(lv_range.get("interval") or "")
            period = "hour" if "hour" in interval.lower() else ("month" if "month" in interval.lower() else "year")
            return _convert_band(lo, hi, cur, period, fx_rates=fx_rates)

    for ashby_key in ("compensationTierSummary", "compensationSummary"):
        summary = item.get(ashby_key)
        if isinstance(summary, str) and summary.strip():
            cur, per, lo_u, hi_u = extract_compensation_details(summary, fx_rates=fx_rates)
            if lo_u is not None:
                return cur, per, lo_u, hi_u

    return None, None, None, None


def detect_ats_provider(item: Mapping[str, object], fallback: str = "generic") -> str:
    if "pay_input_ranges" in item or ("absolute_url" in item and isinstance(item.get("location"), Mapping)):
        return "greenhouse"
    if "salaryRange" in item or "hostedUrl" in item or ("categories" in item and isinstance(item.get("categories"), Mapping)):
        return "lever"
    if "compensationTierSummary" in item or "isRemote" in item or "jobUrl" in item:
        return "ashby"
    return fallback


def normalize_records(
    ats: str,
    items: Iterable[Mapping[str, object]],
    fx_rates: Optional[Mapping[str, float]] = None,
) -> List[Dict[str, object]]:
    out: List[Dict[str, object]] = []
    for it in items:
        provider = detect_ats_provider(it, fallback=ats) if ats == "auto" else ats
        title = str(it.get("title") or it.get("text") or "").strip()

        loc = it.get("location")
        if isinstance(loc, Mapping):
            loc_str = str(loc.get("name") or "")
        elif isinstance(loc, str):
            loc_str = loc
        else:
            loc_str = ""
        if not loc_str:
            cats = it.get("categories")
            if isinstance(cats, Mapping) and cats.get("location"):
                loc_str = str(cats.get("location"))
        loc_str = (loc_str or str(it.get("locationName") or "Unspecified")).strip()

        workplace = str(it.get("workplaceType") or "").lower()
        is_remote = (
            "remote" in loc_str.lower()
            or workplace == "remote"
            or bool(it.get("isRemote"))
        )

        cur, per, lo, hi = _extract_structured_band(it, fx_rates=fx_rates)
        source_kind = "structured"
        if lo is None:
            blob = " ".join(
                [
                    title,
                    str(it.get("content") or ""),
                    str(it.get("descriptionPlain") or ""),
                    str(it.get("description") or ""),
                    str(it.get("additionalPlain") or ""),
                ]
            )
            cur, per, lo, hi = extract_compensation_details(blob, fx_rates=fx_rates)
            source_kind = "text" if lo is not None else "none"

        out.append(
            asdict(
                NormalizedJob(
                    ats=provider,
                    job_id=str(it.get("id") or ""),
                    title=title,
                    location=loc_str,
                    remote=is_remote,
                    source_currency=cur,
                    source_period=per,
                    min_usd_annual=lo,
                    max_usd_annual=hi,
                    extraction_source=source_kind,
                )
            )
        )
    return out


def format_csv(rows: Iterable[Mapping[str, object]]) -> str:
    rows_list = list(rows)
    fieldnames = [
        "ats",
        "job_id",
        "title",
        "location",
        "remote",
        "source_currency",
        "source_period",
        "min_usd_annual",
        "max_usd_annual",
        "extraction_source",
    ]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    for row in rows_list:
        writer.writerow({k: row.get(k) for k in fieldnames})
    return buf.getvalue()


def _load_payload(path: Path) -> List[Mapping[str, object]]:
    raw = path.read_text(encoding="utf-8").strip()
    if not raw:
        return []
    if raw.startswith("["):
        return json.loads(raw)
    if raw.startswith("{"):
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            for key in ("jobs", "postings", "data", "results"):
                if isinstance(parsed.get(key), list):
                    return parsed[key]
            return [parsed]
    return [json.loads(line) for line in raw.splitlines() if line.strip()]


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="Normalize Greenhouse, Lever, and Ashby job compensation feeds into annual USD."
    )
    ap.add_argument("--input", type=Path, help="Path to JSON array, ATS response object, or JSONL file")
    ap.add_argument("--ats", default="auto", help="Provider label (auto, greenhouse, lever, ashby)")
    ap.add_argument("--format", choices=("json", "csv"), default="json", help="Output format")
    ap.add_argument("--demo", action="store_true", help="Run built-in sample normalization")
    args = ap.parse_args(argv)

    if args.input:
        records = _load_payload(args.input)
    else:
        records = [
            {
                "id": "gh-101",
                "title": "Senior Systems Engineer",
                "location": {"name": "Remote - US"},
                "content": "<p>Base compensation: $165,000 &ndash; $210,000 per year + equity.</p>",
            },
            {
                "id": "lv-202",
                "text": "Quant Developer",
                "categories": {"location": "London (Remote)"},
                "descriptionPlain": "Base range \u00a3110k - \u00a3140k / yr",
            },
            {
                "id": "ab-303",
                "title": "Contract Rust Engineer",
                "isRemote": True,
                "locationName": "Distributed",
                "compensationTierSummary": "$85 - $115 / hr",
            },
        ]

    rows = normalize_records(args.ats, records)
    if args.format == "csv":
        sys.stdout.write(format_csv(rows))
    else:
        print(json.dumps(rows, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
