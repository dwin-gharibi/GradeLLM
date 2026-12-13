from __future__ import annotations

from prometheus_client import Counter, Histogram

RENDER_BUCKETS = (0.005, 0.025, 0.1, 0.5, 1, 2.5, 5, 15, 60, 300)

exports_rendered = Counter(
    "gradellm_exports_rendered_total",
    "Documents rendered, by format and outcome.",
    ["format", "outcome"],
)
export_render_duration = Histogram(
    "gradellm_export_render_duration_seconds",
    "Time to render one document.",
    ["format"],
    buckets=RENDER_BUCKETS,
)
export_bytes = Counter(
    "gradellm_export_bytes_total",
    "Bytes produced, by format. The cost driver for object storage.",
    ["format"],
)
export_jobs = Counter(
    "gradellm_export_jobs_total",
    "Bulk export jobs by terminal status.",
    ["status"],
)
