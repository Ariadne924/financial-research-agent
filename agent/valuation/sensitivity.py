"""Compatibility adapter for deterministic DCF sensitivity analysis."""

from computation.sensitivity import (
    DcfSensitivityResult,
    SensitivityMatrix,
    SensitivityMatrixRow,
    SensitivityPoint,
    generate_dcf_sensitivity,
)

__all__ = [
    "DcfSensitivityResult",
    "SensitivityMatrix",
    "SensitivityMatrixRow",
    "SensitivityPoint",
    "generate_dcf_sensitivity",
]
