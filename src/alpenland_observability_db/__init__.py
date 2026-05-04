"""alpenland-observability-db — DB tier of the Alpenland observability stack."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version as _v

from .connector import ObservabilityConnector
from .repository import (
    ExternalCallRecord,
    ExternalCallsRepository,
    MetricSample,
    MetricsRepository,
    RunFinish,
    RunRecord,
    RunsRepository,
)
from .schema import build_metadata

try:
    __version__ = _v("alpenland-observability-db")
except PackageNotFoundError:  # pragma: no cover
    __version__ = "0.0.0+local"

__all__ = [
    "ExternalCallRecord",
    "ExternalCallsRepository",
    "MetricSample",
    "MetricsRepository",
    "ObservabilityConnector",
    "RunFinish",
    "RunRecord",
    "RunsRepository",
    "build_metadata",
    "__version__",
]
