#!/usr/bin/env python3
"""
ATS Jobs & Salary Band Normalizer (Zero-Dependency Python 3.10+ SDK & CLI)
Normalizes public job postings and compensation bands across Greenhouse, Lever, and Ashby JSON feeds into unified annual USD bands.
"""
import argparse
import json
import re
from dataclasses import dataclass, asdict
from typing import Iterable, List, Optional

FX_TO_USD = {
    "USD": 1.0, "$": 1.0, "EUR": 1.08, "â‚¬": 1.08,
    "GBP": 1.27, "Â£": 1.27, "CAD": 0.72, "AUD": 0.65, "SGD": 0.74,
}

PERIOD_MULTIPLIER = {
    "year": 1.0, "annual": 1.0, "yr": 1.0,
    "month": 12.0, "mo": 12.0,
    "hour": 2080.0, "hr": 2080.0,
}

SALARY_RE = re.compile(
    r"(?P<cur>USD|EUR|GBP|CAD|AUD|SGD|[$â‚¬Â£])\s*(?P<lo>\d{2,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?k)"
    r"(?:\s*[-â€“to]+\s*(?:USD|EUR|GBP|CAD|AUD|SGD|[$â‚¬Â£])?\s*(?P<hi>\d{2,3}(?:,\d{3})*(?:\.\d+)?|\d+(?:\.\d+)?k))?"
    r"(?:\s*(?:/|per\s+)(?P<per>year|annual|yr|month|mo|hour|hr))?",
    re.IGNORECASE,
)

@dataclass
class NormalizedJob:
    ats: str
    job_id: str
    title: str
    location: str
    remote: bool
    min_usd_annual: Optional[float]
    max_usd_annual: Optional[float]

def _parse_num(raw: str) -> float:
    s = raw.strip().lower().replace(",", "")
    if s.endswith("k"):
        return float(s[:-1]) * 1000.0
    return float(s)

def extract_usd_band(text: str):
    m = SALARY_RE.search(text or "")
    if not m:
        return None, None
    cur = m.group("cur").upper()
    fx = FX_TO_USD.get(cur, 1.0)
    lo = _parse_num(m.group("lo"))
    hi = _parse_num(m.group("hi")) if m.group("hi") else lo
    per = (m.group("per") or ("hour" if lo < 250 else "year")).lower()
    mult = PERIOD_MULTIPLIER.get(per, 1.0)
    return round(lo * mult * fx, 2), round(hi * mult * fx, 2)

def normalize_records(ats: str, items: Iterable[dict]) -> List[dict]:
    out = []
    for it in items:
        title = str(it.get("title") or it.get("text") or "")
        loc = it.get("location")
        if isinstance(loc, dict):
            loc = loc.get("name") or ""
        loc = str(loc or it.get("locationName") or "Unspecified")
        blob = " ".join([title, str(it.get("content") or it.get("descriptionPlain") or "")])
        lo, hi = extract_usd_band(blob)
        out.append(asdict(NormalizedJob(
            ats=ats,
            job_id=str(it.get("id") or ""),
            title=title,
            location=loc,
            remote=("remote" in loc.lower() or bool(it.get("isRemote"))),
            min_usd_annual=lo,
            max_usd_annual=hi,
        )))
    return out

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Normalize Greenhouse / Lever / Ashby job JSON feeds")
    ap.add_argument("--demo", action="store_true", help="Run built-in normalization self-test")
    args = ap.parse_args()
    sample = [
        {"id": "gh-101", "title": "Senior Systems Engineer", "location": {"name": "Remote - US"}, "content": "Compensation: $165,000 - $210,000 per year"},
        {"id": "lv-202", "title": "Quant Developer", "locationName": "London (Remote)", "descriptionPlain": "Base range Â£110k - Â£140k / yr"},
        {"id": "ab-303", "title": "Contract Rust Engineer", "locationName": "Remote", "descriptionPlain": "Rate: $85 - $115 per hour"},
    ]
    rows = normalize_records("multi-ats-demo", sample)
    assert rows[0]["min_usd_annual"] == 165000.0 and rows[0]["max_usd_annual"] == 210000.0
    assert rows[2]["min_usd_annual"] == 176800.0
    print(json.dumps(rows, indent=2))
