from contextlib import contextmanager
import logging
import time
from typing import Optional
from prometheus_client import Counter, Histogram

logger = logging.getLogger("rag.observability")

# Request counters (by user type)
REQUEST_COUNT = Counter(
    "rag_requests_total",
    "Total number of RAG requests processed",
    ["user_type"],
)

# Semantic cache metrics
CACHE_HITS = Counter(
    "semantic_cache_hits_total",
    "Number of cache hits",
    ["user_type"],
)
CACHE_MISSES = Counter(
    "semantic_cache_misses_total",
    "Number of cache misses",
    ["user_type"],
)
CACHE_LATENCY = Histogram(
    "semantic_cache_lookup_seconds",
    "Latency of semantic cache lookup (seconds)",
    ["user_type"],
)

# Vector search latency
VECTOR_SEARCH_LATENCY = Histogram(
    "vector_search_latency_seconds",
    "Latency of vector database search (seconds)",
)

# LLM inference latency
LLM_LATENCY = Histogram(
    "llm_inference_latency_seconds",
    "Latency of LLM call (seconds)",
)

# Fine-grained stage observability (latency + failures per pipeline stage)
STAGE_LATENCY = Histogram(
    "rag_stage_latency_seconds",
    "Latency of each operation stage in seconds",
    ["pipeline", "stage"],
    buckets=[0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0],
)

STAGE_ERRORS = Counter(
    "rag_stage_errors_total",
    "Total failures per pipeline stage",
    ["pipeline", "stage", "error_type"],
)

# HTTP endpoint observability
HTTP_REQUEST_LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "path", "status_code"],
    buckets=[0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0],
)

HTTP_REQUEST_ERRORS = Counter(
    "http_request_errors_total",
    "Total HTTP 4xx/5xx responses or unhandled exceptions",
    ["method", "path", "status_code"],
)


@contextmanager
def observe_stage(
    pipeline: str,
    stage: str,
    timings: Optional[dict] = None,
):
    """Time a pipeline stage, record Prometheus latency, and capture stage errors."""
    start = time.perf_counter()
    try:
        yield
    except Exception as exc:
        duration = time.perf_counter() - start
        STAGE_LATENCY.labels(pipeline=pipeline, stage=stage).observe(duration)
        STAGE_ERRORS.labels(
            pipeline=pipeline,
            stage=stage,
            error_type=type(exc).__name__,
        ).inc()
        if timings is not None:
            timings[f"{stage}_ms"] = round(duration * 1000, 1)
            timings["failed_stage"] = stage
            timings["error"] = f"{type(exc).__name__}: {exc}"
        logger.error(
            "[OBS ERROR] pipeline=%s stage=%s error_type=%s duration_ms=%.1f msg=%s",
            pipeline,
            stage,
            type(exc).__name__,
            duration * 1000,
            exc,
        )
        raise
    else:
        duration = time.perf_counter() - start
        STAGE_LATENCY.labels(pipeline=pipeline, stage=stage).observe(duration)
        if timings is not None:
            timings[f"{stage}_ms"] = round(duration * 1000, 1)

