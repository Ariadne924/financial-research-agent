"""Leakage-resistant benchmark gate for financial prediction candidates.

Ridge regression is the continuous-target baseline.  L2-regularized logistic
regression is the binary-target baseline.  More complex models such as XGBoost
enter through ``candidate_factory`` and cannot be promoted unless they improve
the primary out-of-sample loss by a declared margin.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal, Protocol

import numpy as np
from pydantic import BaseModel, Field, model_validator

from config import settings

TaskKind = Literal["regression", "classification"]


class ModelAdapter(Protocol):
    """Minimal internal seam implemented by candidate estimators."""

    def fit(self, features: np.ndarray, target: np.ndarray) -> Any: ...

    def predict(self, features: np.ndarray) -> np.ndarray: ...


CandidateFactory = Callable[[], ModelAdapter]


class TemporalDataset(BaseModel):
    """Point-in-time feature rows and their future target in chronological order."""

    dates: list[str]
    features: list[list[float]]
    target: list[float]
    feature_names: list[str]
    target_name: str
    task_kind: TaskKind

    @model_validator(mode="after")
    def validate_shape_and_time(self):
        row_count = len(self.dates)
        if len(self.features) != row_count or len(self.target) != row_count:
            raise ValueError("dates、features 和 target 的行数必须一致。")
        if self.dates != sorted(self.dates) or len(set(self.dates)) != row_count:
            raise ValueError("日期必须严格递增，禁止随机打乱时间序列。")
        if self.features and any(len(row) != len(self.feature_names) for row in self.features):
            raise ValueError("每行特征数必须与 feature_names 一致。")
        values = [value for row in self.features for value in row] + self.target
        if values and not np.isfinite(np.asarray(values, dtype=float)).all():
            raise ValueError("训练数据不能包含 NaN 或无穷值。")
        if self.task_kind == "classification" and not set(self.target) <= {0.0, 1.0}:
            raise ValueError("二分类目标只能是 0/1。")
        return self


class BenchmarkConfig(BaseModel):
    """Reproducible walk-forward and promotion policy."""

    min_train_size: int = Field(default=40, ge=4)
    test_window: int = Field(default=10, ge=1)
    step: int = Field(default=10, ge=1)
    ridge_alpha: float = Field(default=1.0, gt=0)
    logistic_l2: float = Field(default=1.0, gt=0)
    logistic_max_iter: int = Field(default=100, ge=10)
    minimum_improvement: float = Field(default=0.05, ge=0, lt=1)
    catastrophic_fold_ratio: float = Field(default=1.5, ge=1)


class FoldWindow(BaseModel):
    """One expanding-window split and its independently computed metrics."""

    train_start: str
    train_end: str
    test_start: str
    test_end: str
    train_size: int
    test_size: int
    baseline_metrics: dict[str, float]
    candidate_metrics: dict[str, float] | None = None


class ModelScore(BaseModel):
    """Aggregated out-of-sample result for one model."""

    model_name: str
    primary_metric: Literal["rmse", "log_loss"]
    metrics: dict[str, float]
    prediction_count: int


class PromotionDecision(BaseModel):
    """Whether a candidate may feed production risk conclusions."""

    allowed: bool = False
    relative_improvement: float | None = None
    minimum_improvement: float
    reason: str


class BenchmarkReport(BaseModel):
    """Serializable model-readiness contract for tests, logs, and audit UI."""

    schema_version: int = 1
    status: Literal["completed", "insufficient_data"]
    task_kind: TaskKind
    sample_count: int
    feature_names: list[str]
    target_name: str
    dataset_start: str | None = None
    dataset_end: str | None = None
    configuration: BenchmarkConfig
    source_path: str | None = None
    source_sha256: str | None = None
    split_policy: str = "expanding_window_no_shuffle"
    preprocessing_policy: str = "fit_standardization_on_each_training_fold_only"
    folds: list[FoldWindow] = Field(default_factory=list)
    baseline: ModelScore | None = None
    candidate: ModelScore | None = None
    promotion: PromotionDecision
    gaps: list[str] = Field(default_factory=list)


class _RidgeRegressor:
    def __init__(self, alpha: float) -> None:
        self.alpha = alpha

    def fit(self, features: np.ndarray, target: np.ndarray) -> _RidgeRegressor:
        self.mean = features.mean(axis=0)
        self.scale = features.std(axis=0)
        self.scale[self.scale == 0] = 1.0
        standardized = (features - self.mean) / self.scale
        self.target_mean = float(target.mean())
        penalty = self.alpha * np.eye(standardized.shape[1])
        self.coefficients = np.linalg.solve(
            standardized.T @ standardized + penalty,
            standardized.T @ (target - self.target_mean),
        )
        return self

    def predict(self, features: np.ndarray) -> np.ndarray:
        standardized = (features - self.mean) / self.scale
        return self.target_mean + standardized @ self.coefficients


class _L2LogisticRegressor:
    def __init__(self, l2: float, max_iter: int) -> None:
        self.l2 = l2
        self.max_iter = max_iter

    def fit(self, features: np.ndarray, target: np.ndarray) -> _L2LogisticRegressor:
        self.mean = features.mean(axis=0)
        self.scale = features.std(axis=0)
        self.scale[self.scale == 0] = 1.0
        standardized = (features - self.mean) / self.scale
        design = np.column_stack([np.ones(len(standardized)), standardized])
        coefficients = np.zeros(design.shape[1])
        penalty = np.diag([0.0] + [self.l2] * standardized.shape[1])
        for _ in range(self.max_iter):
            logits = np.clip(design @ coefficients, -35, 35)
            probability = 1 / (1 + np.exp(-logits))
            weights = np.clip(probability * (1 - probability), 1e-8, None)
            gradient = design.T @ (probability - target) + penalty @ coefficients
            hessian = design.T @ (design * weights[:, None]) + penalty
            update = np.linalg.pinv(hessian) @ gradient
            coefficients -= update
            if np.linalg.norm(update) < 1e-8:
                break
        self.coefficients = coefficients
        return self

    def predict_proba(self, features: np.ndarray) -> np.ndarray:
        standardized = (features - self.mean) / self.scale
        design = np.column_stack([np.ones(len(standardized)), standardized])
        logits = np.clip(design @ self.coefficients, -35, 35)
        return 1 / (1 + np.exp(-logits))

    def predict(self, features: np.ndarray) -> np.ndarray:
        return (self.predict_proba(features) >= 0.5).astype(float)


def _metrics(task_kind: TaskKind, actual: np.ndarray, predicted: np.ndarray) -> dict[str, float]:
    if task_kind == "regression":
        error = predicted - actual
        return {
            "rmse": round(float(np.sqrt(np.mean(error**2))), 8),
            "mae": round(float(np.mean(np.abs(error))), 8),
        }
    probability = np.clip(predicted, 1e-9, 1 - 1e-9)
    labels = (probability >= 0.5).astype(float)
    return {
        "log_loss": round(
            float(-np.mean(actual * np.log(probability) + (1 - actual) * np.log(1 - probability))),
            8,
        ),
        "brier_score": round(float(np.mean((probability - actual) ** 2)), 8),
        "accuracy": round(float(np.mean(labels == actual)), 8),
    }


def _predict_candidate(
    model: ModelAdapter,
    features: np.ndarray,
    task_kind: TaskKind,
) -> np.ndarray:
    if task_kind == "classification" and callable(getattr(model, "predict_proba", None)):
        probability = np.asarray(model.predict_proba(features), dtype=float)
        return probability[:, 1] if probability.ndim == 2 else probability
    return np.asarray(model.predict(features), dtype=float)


def _insufficient_report(
    dataset: TemporalDataset,
    config: BenchmarkConfig,
    gap: str,
) -> BenchmarkReport:
    return BenchmarkReport(
        status="insufficient_data",
        task_kind=dataset.task_kind,
        sample_count=len(dataset.dates),
        feature_names=dataset.feature_names,
        target_name=dataset.target_name,
        dataset_start=dataset.dates[0] if dataset.dates else None,
        dataset_end=dataset.dates[-1] if dataset.dates else None,
        configuration=config,
        promotion=PromotionDecision(
            minimum_improvement=config.minimum_improvement,
            reason="样本不足，禁止训练或上线候选模型。",
        ),
        gaps=[gap],
    )


def run_temporal_benchmark(
    dataset: TemporalDataset,
    config: BenchmarkConfig | None = None,
    *,
    candidate_factory: CandidateFactory | None = None,
    candidate_name: str | None = None,
) -> BenchmarkReport:
    """Evaluate a baseline and optional candidate with expanding windows.

    Candidate adapters are instantiated and fitted independently inside every
    fold.  Supplying precomputed full-sample predictions is intentionally not
    supported because it would make target leakage easy to hide.
    """
    config = config or BenchmarkConfig()
    required = config.min_train_size + config.test_window
    if len(dataset.dates) < required:
        return _insufficient_report(
            dataset,
            config,
            f"至少需要 {required} 个按时间排列的样本，当前仅 {len(dataset.dates)} 个。",
        )

    features = np.asarray(dataset.features, dtype=float)
    target = np.asarray(dataset.target, dtype=float)
    baseline_actual: list[float] = []
    baseline_predictions: list[float] = []
    candidate_predictions: list[float] = []
    folds: list[FoldWindow] = []
    primary_metric = "rmse" if dataset.task_kind == "regression" else "log_loss"

    for train_end in range(
        config.min_train_size,
        len(dataset.dates) - config.test_window + 1,
        config.step,
    ):
        test_end = train_end + config.test_window
        train_x, train_y = features[:train_end], target[:train_end]
        test_x, test_y = features[train_end:test_end], target[train_end:test_end]
        if dataset.task_kind == "classification" and len(set(train_y)) < 2:
            return _insufficient_report(
                dataset,
                config,
                "最早训练窗只有一个类别，无法识别二分类决策边界。",
            )

        if dataset.task_kind == "regression":
            baseline_model: Any = _RidgeRegressor(config.ridge_alpha)
            baseline_name = "ridge_regression"
        else:
            baseline_model = _L2LogisticRegressor(
                config.logistic_l2,
                config.logistic_max_iter,
            )
            baseline_name = "l2_logistic_regression"
        baseline_model.fit(train_x, train_y)
        if dataset.task_kind == "classification":
            baseline_pred = baseline_model.predict_proba(test_x)
        else:
            baseline_pred = baseline_model.predict(test_x)
        baseline_fold_metrics = _metrics(dataset.task_kind, test_y, baseline_pred)

        candidate_fold_metrics = None
        if candidate_factory is not None:
            candidate_model = candidate_factory()
            candidate_model.fit(train_x, train_y)
            candidate_pred = _predict_candidate(candidate_model, test_x, dataset.task_kind)
            candidate_fold_metrics = _metrics(dataset.task_kind, test_y, candidate_pred)
            candidate_predictions.extend(candidate_pred.tolist())

        baseline_actual.extend(test_y.tolist())
        baseline_predictions.extend(baseline_pred.tolist())
        folds.append(
            FoldWindow(
                train_start=dataset.dates[0],
                train_end=dataset.dates[train_end - 1],
                test_start=dataset.dates[train_end],
                test_end=dataset.dates[test_end - 1],
                train_size=train_end,
                test_size=len(test_y),
                baseline_metrics=baseline_fold_metrics,
                candidate_metrics=candidate_fold_metrics,
            )
        )

    actual = np.asarray(baseline_actual)
    baseline_metrics = _metrics(
        dataset.task_kind,
        actual,
        np.asarray(baseline_predictions),
    )
    baseline_score = ModelScore(
        model_name=baseline_name,
        primary_metric=primary_metric,
        metrics=baseline_metrics,
        prediction_count=len(actual),
    )

    candidate_score = None
    if candidate_factory is None:
        promotion = PromotionDecision(
            minimum_improvement=config.minimum_improvement,
            reason="仅建立了线性基线，尚未提交候选模型。",
        )
    else:
        candidate_metrics = _metrics(
            dataset.task_kind,
            actual,
            np.asarray(candidate_predictions),
        )
        candidate_score = ModelScore(
            model_name=candidate_name or "candidate_model",
            primary_metric=primary_metric,
            metrics=candidate_metrics,
            prediction_count=len(actual),
        )
        baseline_loss = baseline_metrics[primary_metric]
        candidate_loss = candidate_metrics[primary_metric]
        relative = (baseline_loss - candidate_loss) / baseline_loss if baseline_loss > 0 else 0.0
        catastrophic_folds = sum(
            fold.candidate_metrics is not None
            and fold.candidate_metrics[primary_metric]
            > fold.baseline_metrics[primary_metric] * config.catastrophic_fold_ratio
            for fold in folds
        )
        allowed = relative >= config.minimum_improvement and catastrophic_folds == 0
        promotion = PromotionDecision(
            allowed=allowed,
            relative_improvement=round(float(relative), 8),
            minimum_improvement=config.minimum_improvement,
            reason=(
                "候选模型达到样本外改善门槛，且无灾难性退化窗口。"
                if allowed
                else (
                    f"候选模型未同时满足 {config.minimum_improvement:.1%} 最低改善"
                    f"和窗口稳定性要求；灾难性退化窗口 {catastrophic_folds} 个。"
                )
            ),
        )

    return BenchmarkReport(
        status="completed",
        task_kind=dataset.task_kind,
        sample_count=len(dataset.dates),
        feature_names=dataset.feature_names,
        target_name=dataset.target_name,
        dataset_start=dataset.dates[0] if dataset.dates else None,
        dataset_end=dataset.dates[-1] if dataset.dates else None,
        configuration=config,
        folds=folds,
        baseline=baseline_score,
        candidate=candidate_score,
        promotion=promotion,
    )


def _field(report: dict, name: str, key: str) -> float | None:
    value = report.get("headline_fields", {}).get(name, {}).get(key)
    return None if value is None else float(value)


def build_annual_risk_dataset(payload: dict, task_kind: TaskKind) -> TemporalDataset:
    """Create t-to-t+1 samples from annual report facts without look-ahead."""
    reports = sorted(payload.get("reports", []), key=lambda item: item["year"])
    dates: list[str] = []
    features: list[list[float]] = []
    target: list[float] = []
    for current, future in zip(reports, reports[1:], strict=False):
        current_values = [
            _field(current, "revenue", "yoy"),
            _field(current, "net_profit_attr", "yoy"),
            _field(current, "net_profit_deducted", "yoy"),
            _field(current, "op_cash_flow", "yoy"),
            _field(current, "net_profit_deducted", "value"),
            _field(current, "op_cash_flow", "value"),
        ]
        future_profit_yoy = _field(future, "net_profit_attr", "yoy")
        future_cash = _field(future, "op_cash_flow", "value")
        if any(value is None for value in current_values):
            continue
        if future_profit_yoy is None or future_cash is None:
            continue
        dates.append(str(current["year"]))
        features.append(
            [
                *[float(value) for value in current_values[:4]],
                float(current_values[4] > 0),
                float(current_values[5] > 0),
            ]
        )
        target.append(
            future_profit_yoy
            if task_kind == "regression"
            else float(future_profit_yoy < 0 or future_cash < 0)
        )
    return TemporalDataset(
        dates=dates,
        features=features,
        target=target,
        feature_names=[
            "revenue_yoy_pct",
            "net_profit_yoy_pct",
            "deducted_profit_yoy_pct",
            "operating_cash_flow_yoy_pct",
            "deducted_profit_positive",
            "operating_cash_flow_positive",
        ],
        target_name=(
            "next_period_net_profit_yoy_pct"
            if task_kind == "regression"
            else "next_period_financial_risk_event"
        ),
        task_kind=task_kind,
    )


def run_project_risk_benchmark(
    source_path: Path = settings.OUTPUT_DIR / "consolidated.json",
    output_path: Path = settings.OUTPUT_DIR / "risk_model_benchmark.json",
    *,
    task_kind: TaskKind = "regression",
    config: BenchmarkConfig | None = None,
    candidate_factory: CandidateFactory | None = None,
    candidate_name: str | None = None,
) -> BenchmarkReport:
    """Evaluate the current project dataset and persist the readiness contract."""
    payload = json.loads(Path(source_path).read_text(encoding="utf-8"))
    dataset = build_annual_risk_dataset(payload, task_kind)
    report = run_temporal_benchmark(
        dataset,
        config,
        candidate_factory=candidate_factory,
        candidate_name=candidate_name,
    )
    source_bytes = Path(source_path).read_bytes()
    report = report.model_copy(
        update={
            "source_path": str(source_path),
            "source_sha256": hashlib.sha256(source_bytes).hexdigest(),
        }
    )
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return report


if __name__ == "__main__":
    result = run_project_risk_benchmark()
    print(json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2))
