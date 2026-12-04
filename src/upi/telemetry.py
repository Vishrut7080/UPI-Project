"""Lightweight structured request tracing and /metrics aggregation.

Design rules:
  - Every HTTP request gets a short request_id returned in X-Request-ID and logged as JSON.
  - /metrics aggregates latency, estimated model cost, error counts, and cache hits by route
    (never creating per-request_id metric series to avoid unbounded cardinality).
"""
from __future__ import annotations

import json
import logging
import math
import threading
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("upi.telemetry")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
logger.setLevel(logging.INFO)
logger.propagate = False


def new_request_id(header_val: str | None = None) -> str:
    """Use a safe caller-provided X-Request-ID (<= 32 alnum/-/_ chars) or generate one."""
    if header_val:
        cleaned = header_val.strip()
        if 1 <= len(cleaned) <= 32 and all(c.isalnum() or c in "-_" for c in cleaned):
            return cleaned
    return uuid.uuid4().hex[:12]


def log_trace_event(
    *,
    request_id: str,
    route: str,
    method: str,
    status_code: int,
    latency_ms: float,
    cost_usd: float = 0.0,
    row_ids: list[str] | None = None,
    detail: str = "",
) -> None:
    """Emit one structured JSON log line linking request_id to lookup/retrieval artifacts."""
    payload = {
        "event": "api_request",
        "request_id": request_id,
        "route": route,
        "method": method,
        "status_code": status_code,
        "latency_ms": round(latency_ms, 2),
        "cost_usd": round(cost_usd, 6),
        "row_ids": row_ids or [],
        "detail": detail,
    }
    logger.info(json.dumps(payload))


@dataclass
class MetricsStore:
    """Thread-safe in-memory telemetry accumulator for /metrics."""

    _lock: threading.Lock = field(default_factory=threading.Lock)
    requests_total: int = 0
    errors_4xx: int = 0
    errors_5xx: int = 0
    total_cost_usd: float = 0.0
    cache_hits: int = 0
    cache_misses: int = 0
    latencies_ms: list[float] = field(default_factory=list)
    by_route: dict[str, dict[str, Any]] = field(
        default_factory=lambda: defaultdict(
            lambda: {"requests": 0, "errors_4xx": 0, "errors_5xx": 0, "cost_usd": 0.0}
        )
    )

    def record(
        self,
        *,
        route: str,
        status_code: int,
        latency_ms: float,
        cost_usd: float = 0.0,
        cache_hit: bool | None = None,
    ) -> None:
        with self._lock:
            self.requests_total += 1
            if 400 <= status_code < 500:
                self.errors_4xx += 1
            elif status_code >= 500:
                self.errors_5xx += 1
            self.total_cost_usd += float(cost_usd)
            self.latencies_ms.append(float(latency_ms))
            if len(self.latencies_ms) > 5000:
                self.latencies_ms = self.latencies_ms[-5000:]

            if cache_hit is True:
                self.cache_hits += 1
            elif cache_hit is False:
                self.cache_misses += 1

            bucket = self.by_route[route]
            bucket["requests"] += 1
            if 400 <= status_code < 500:
                bucket["errors_4xx"] += 1
            elif status_code >= 500:
                bucket["errors_5xx"] += 1
            bucket["cost_usd"] = round(bucket["cost_usd"] + float(cost_usd), 6)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            lats = sorted(self.latencies_ms)
            n = len(lats)

            def _pct(p: float) -> float:
                if n == 0:
                    return 0.0
                idx = min(n - 1, max(0, math.ceil(p * n) - 1))
                return round(lats[idx], 2)

            return {
                "requests_total": self.requests_total,
                "errors_4xx": self.errors_4xx,
                "errors_5xx": self.errors_5xx,
                "latency_ms": {
                    "avg": round(sum(lats) / n, 2) if n else 0.0,
                    "p50": _pct(0.50),
                    "p95": _pct(0.95),
                    "max": round(lats[-1], 2) if n else 0.0,
                },
                "estimated_cost_usd_total": round(self.total_cost_usd, 6),
                "estimated_cost_usd_avg": (
                    round(self.total_cost_usd / self.requests_total, 6)
                    if self.requests_total
                    else 0.0
                ),
                "cache": {
                    "hits": self.cache_hits,
                    "misses": self.cache_misses,
                },
                "by_route": {k: dict(v) for k, v in sorted(self.by_route.items())},
            }

    def reset(self) -> None:
        with self._lock:
            self.requests_total = 0
            self.errors_4xx = 0
            self.errors_5xx = 0
            self.total_cost_usd = 0.0
            self.cache_hits = 0
            self.cache_misses = 0
            self.latencies_ms.clear()
            self.by_route.clear()


metrics_store = MetricsStore()
