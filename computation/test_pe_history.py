import unittest

from computation.pe_history import build_pe_history, normalize_pe_history_view


class PeHistoryTest(unittest.TestCase):
    def test_positive_pe_percentile_excludes_invalid_observations(self):
        rows = [
            {"date": "2024-01-01", "pe_ttm": 10.0},
            {"date": "2024-01-02", "pe_ttm": -5.0},
            {"date": "2024-01-03", "pe_ttm": 20.0},
            {"date": "2024-01-04", "pe_ttm": None},
            {"date": "2024-01-05", "pe_ttm": 30.0},
        ]
        result = build_pe_history(rows, source="fixture")

        self.assertEqual(result["current_pe_ttm"], 30.0)
        self.assertEqual(result["valid_sample_count"], 3)
        self.assertEqual(result["excluded_sample_count"], 2)
        self.assertEqual(result["available_period"]["percentile"], 100.0)
        self.assertEqual(result["available_period"]["arithmetic_mean"], 20.0)
        self.assertEqual(
            result["available_period"]["winsorized_arithmetic_mean"],
            20.0,
        )
        self.assertEqual(result["reference_pe_method"], "winsorized_mean_5_95")
        self.assertFalse(result["windows"]["3y"]["available"])

    def test_percentile_is_as_of_latest_date_not_a_future_observation(self):
        rows = [
            {"date": 20240103.0, "pe_ttm": 30.0},
            {"date": 20240101.0, "pe_ttm": 10.0},
            {"date": 20240102.0, "pe_ttm": 20.0},
        ]
        result = build_pe_history(rows, source="fixture")
        self.assertEqual(result["as_of"], "2024-01-03")
        self.assertEqual(result["available_period"]["percentile"], 100.0)

    def test_legacy_cached_view_is_upgraded_without_key_error(self):
        legacy = {
            "current_pe_ttm": 30.0,
            "available_period": {
                "median": 20.0,
                "percentile": 75.0,
            },
        }

        upgraded = normalize_pe_history_view(legacy)

        self.assertEqual(upgraded["reference_pe_mean"], 20.0)
        self.assertEqual(upgraded["reference_pe_method"], "legacy_median_fallback")
        self.assertEqual(upgraded["available_period"]["arithmetic_mean"], 20.0)


if __name__ == "__main__":
    unittest.main()
