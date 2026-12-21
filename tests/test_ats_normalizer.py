import unittest

from ats_normalizer import (
    extract_compensation_details,
    extract_usd_band,
    format_csv,
    normalize_records,
)


class TestAtsSalaryNormalizer(unittest.TestCase):
    def test_annual_usd_and_html_entities(self):
        lo, hi = extract_usd_band("<p>Base pay: $165,000 &ndash; $210,000 per year</p>")
        self.assertEqual((lo, hi), (165000.0, 210000.0))

    def test_gbp_and_eur_k_suffix_conversion(self):
        cur, per, lo, hi = extract_compensation_details("Salary: \u00a3100k - \u00a3120k / yr")
        self.assertEqual(cur, "GBP")
        self.assertEqual(per, "yr")
        self.assertEqual((lo, hi), (127000.0, 152400.0))

        cur_eu, _, lo_eu, hi_eu = extract_compensation_details("Compensation \u20ac80k to \u20ac95k annually")
        self.assertEqual(cur_eu, "EUR")
        self.assertEqual((lo_eu, hi_eu), (86400.0, 102600.0))

    def test_hourly_and_monthly_scaling(self):
        self.assertEqual(extract_usd_band("Contract rate: $85 - $115 / hr"), (176800.0, 239200.0))
        self.assertEqual(extract_usd_band("Day rate: $650 / day"), (169000.0, 169000.0))
        self.assertEqual(extract_usd_band("Pay band: $60 - $75"), (124800.0, 156000.0))
        self.assertEqual(extract_usd_band("Stipend: $8,500 / month"), (102000.0, 102000.0))

    def test_ignores_small_perk_amounts_without_period(self):
        lo, hi = extract_usd_band("Includes a $10 lunch voucher. Base salary is $140,000 - $160,000.")
        self.assertEqual((lo, hi), (140000.0, 160000.0))

    def test_structured_greenhouse_pay_input_ranges(self):
        gh_payload = [
            {
                "id": 99281,
                "title": "Staff Data Engineer",
                "location": {"name": "New York, NY (Hybrid)"},
                "pay_input_ranges": [
                    {"min_cents": 18500000, "max_cents": 22500000, "currency_type": "USD"}
                ],
                "content": "<div>Fallback text $100,000</div>",
            }
        ]
        rows = normalize_records("auto", gh_payload)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["ats"], "greenhouse")
        self.assertEqual(rows[0]["extraction_source"], "structured")
        self.assertEqual(rows[0]["min_usd_annual"], 185000.0)
        self.assertEqual(rows[0]["max_usd_annual"], 225000.0)
        self.assertFalse(rows[0]["remote"])

    def test_structured_lever_and_ashby_payloads(self):
        payloads = [
            {
                "id": "lev-1",
                "text": "Analytics Engineer",
                "categories": {"location": "Toronto, Canada"},
                "workplaceType": "remote",
                "salaryRange": {"min": 130000, "max": 150000, "currency": "CAD", "interval": "per-year-salary"},
            },
            {
                "id": "ash-1",
                "title": "ML Platform Engineer",
                "isRemote": True,
                "locationName": "United States",
                "compensationTierSummary": "$190K - $230K",
            },
        ]
        rows = normalize_records("auto", payloads)
        self.assertEqual(rows[0]["ats"], "lever")
        self.assertTrue(rows[0]["remote"])
        self.assertEqual(rows[0]["source_currency"], "CAD")
        self.assertEqual(rows[0]["min_usd_annual"], 93600.0)
        self.assertEqual(rows[1]["ats"], "ashby")
        self.assertEqual((rows[1]["min_usd_annual"], rows[1]["max_usd_annual"]), (190000.0, 230000.0))

    def test_custom_fx_override_and_csv_export(self):
        rows = normalize_records(
            "greenhouse",
            [{"id": "1", "title": "DE", "location": "Berlin", "content": "EUR 100,000 / year"}],
            fx_rates={"EUR": 1.10},
        )
        self.assertEqual(rows[0]["min_usd_annual"], 110000.0)
        csv_text = format_csv(rows)
        lines = csv_text.strip().split("\n")
        self.assertEqual(len(lines), 2)
        self.assertIn("min_usd_annual", lines[0])
        self.assertIn("110000.0", lines[1])


if __name__ == "__main__":
    unittest.main()
