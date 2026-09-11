import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from computation.ml_benchmark import (
    BenchmarkConfig,
    TemporalDataset,
    build_annual_risk_dataset,
    run_project_risk_benchmark,
    run_temporal_benchmark,
)


class BadRegressor:
    def fit(self, features, target):
        return self

    def predict(self, features):
        return np.full(len(features), 1_000_000.0)


class QuadraticRegressor:
    def fit(self, features, target):
        x = np.asarray(features)[:, 0]
        design = np.column_stack([np.ones(len(x)), x, x**2])
        self.coefficients = np.linalg.lstsq(design, target, rcond=None)[0]
        return self

    def predict(self, features):
        x = np.asarray(features)[:, 0]
        design = np.column_stack([np.ones(len(x)), x, x**2])
        return design @ self.coefficients


class MlBenchmarkTests(unittest.TestCase):
    def test_regression_baseline_is_ridge_and_folds_are_chronological(self):
        x = np.arange(30, dtype=float)
        dataset = TemporalDataset(
            dates=[f"2024-01-{index + 1:02d}" for index in range(30)],
            features=[[value] for value in x],
            target=(2 * x + 1).tolist(),
            feature_names=["driver"],
            target_name="next_profit_growth",
            task_kind="regression",
        )

        report = run_temporal_benchmark(
            dataset,
            BenchmarkConfig(min_train_size=15, test_window=5, step=5),
        )

        self.assertEqual(report.status, "completed")
        self.assertEqual(report.baseline.model_name, "ridge_regression")
        self.assertLess(report.baseline.metrics["rmse"], 2.0)
        self.assertTrue(all(fold.train_end < fold.test_start for fold in report.folds))
        self.assertFalse(report.promotion.allowed)

    def test_classification_baseline_is_l2_logistic(self):
        feature = np.array([-1.0, 1.0] * 20)
        dataset = TemporalDataset(
            dates=[f"2024-{index // 28 + 1:02d}-{index % 28 + 1:02d}" for index in range(40)],
            features=[[value, index / 40] for index, value in enumerate(feature)],
            target=[0, 1] * 20,
            feature_names=["signal", "time"],
            target_name="risk_event",
            task_kind="classification",
        )

        report = run_temporal_benchmark(
            dataset,
            BenchmarkConfig(min_train_size=20, test_window=5, step=5),
        )

        self.assertEqual(report.status, "completed")
        self.assertEqual(report.baseline.model_name, "l2_logistic_regression")
        self.assertGreater(report.baseline.metrics["accuracy"], 0.9)
        self.assertIn("log_loss", report.baseline.metrics)

    def test_candidate_must_beat_ridge_out_of_sample_before_promotion(self):
        x = np.linspace(-3, 3, 60)
        dataset = TemporalDataset(
            dates=[f"2024-{index // 28 + 1:02d}-{index % 28 + 1:02d}" for index in range(60)],
            features=[[value] for value in x],
            target=(x**2).tolist(),
            feature_names=["nonlinear_driver"],
            target_name="next_profit_growth",
            task_kind="regression",
        )
        config = BenchmarkConfig(
            min_train_size=30,
            test_window=10,
            step=10,
            minimum_improvement=0.05,
        )

        weak = run_temporal_benchmark(
            dataset,
            config,
            candidate_factory=BadRegressor,
            candidate_name="bad_candidate",
        )
        strong = run_temporal_benchmark(
            dataset,
            config,
            candidate_factory=QuadraticRegressor,
            candidate_name="quadratic_candidate",
        )

        self.assertFalse(weak.promotion.allowed)
        self.assertTrue(strong.promotion.allowed)
        self.assertGreaterEqual(
            strong.promotion.relative_improvement,
            config.minimum_improvement,
        )

    def test_insufficient_samples_return_a_structured_gap(self):
        dataset = TemporalDataset(
            dates=["2021", "2022", "2023", "2024"],
            features=[[1.0], [2.0], [3.0], [4.0]],
            target=[1.0, 2.0, 3.0, 4.0],
            feature_names=["driver"],
            target_name="next_profit_growth",
            task_kind="regression",
        )

        report = run_temporal_benchmark(dataset)

        self.assertEqual(report.status, "insufficient_data")
        self.assertFalse(report.promotion.allowed)
        self.assertIn("至少", report.gaps[0])

    def test_project_annual_dataset_uses_t_features_for_t_plus_one_target(self):
        reports = []
        for year in range(2021, 2026):
            reports.append(
                {
                    "year": year,
                    "headline_fields": {
                        "revenue": {"yoy": float(year - 2020), "value": 100 + year},
                        "net_profit_attr": {"yoy": float(year - 2022), "value": 10 + year},
                        "net_profit_deducted": {"yoy": float(year - 2023), "value": year - 2023},
                        "op_cash_flow": {"yoy": float(year - 2021), "value": year - 2022},
                    },
                }
            )
        dataset = build_annual_risk_dataset({"reports": reports}, "regression")

        self.assertEqual(dataset.dates, ["2021", "2022", "2023", "2024"])
        self.assertEqual(dataset.target[-1], 3.0)
        self.assertEqual(dataset.target_name, "next_period_net_profit_yoy_pct")
        self.assertEqual(len(dataset.features), 4)

    def test_real_project_entrypoint_writes_an_honest_readiness_report(self):
        payload = {
            "reports": [
                {
                    "year": year,
                    "headline_fields": {
                        key: {"yoy": float(year), "value": float(year)}
                        for key in (
                            "revenue",
                            "net_profit_attr",
                            "net_profit_deducted",
                            "op_cash_flow",
                        )
                    },
                }
                for year in range(2021, 2026)
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "consolidated.json"
            output = root / "benchmark.json"
            source.write_text(json.dumps(payload), encoding="utf-8")

            report = run_project_risk_benchmark(source, output)

            self.assertEqual(report.status, "insufficient_data")
            self.assertTrue(output.is_file())
            self.assertEqual(report.configuration.min_train_size, 40)
            self.assertIsNotNone(report.source_sha256)
            self.assertEqual(
                json.loads(output.read_text(encoding="utf-8"))["status"],
                "insufficient_data",
            )


if __name__ == "__main__":
    unittest.main()
