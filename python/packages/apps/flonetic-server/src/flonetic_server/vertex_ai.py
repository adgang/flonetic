import os
from functools import lru_cache
from typing import Optional, TypedDict

from google.cloud import aiplatform


class VertexAISettings(TypedDict):
    project: str
    location: str
    staging_bucket: Optional[str]


def _project_id() -> str:
    return (os.getenv("GOOGLE_CLOUD_PROJECT") or os.getenv("GOOGLE_CLOUD_PROJECT_ID") or "").strip()


def use_vertex_ai() -> bool:
    return os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "").strip().lower() in {"1", "true", "yes"}


@lru_cache(maxsize=1)
def initialize_vertex_ai() -> VertexAISettings:
    if not use_vertex_ai():
        raise RuntimeError("GOOGLE_GENAI_USE_VERTEXAI is not enabled.")

    project = _project_id()
    if not project:
        raise RuntimeError("GOOGLE_CLOUD_PROJECT or GOOGLE_CLOUD_PROJECT_ID must be set before initializing Vertex AI.")

    location = os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1").strip() or "us-central1"
    staging_bucket = os.getenv("GOOGLE_CLOUD_STAGING_BUCKET", "").strip() or None

    aiplatform.init(
        project=project,
        location=location,
        staging_bucket=staging_bucket,
    )

    return {
        "project": project,
        "location": location,
        "staging_bucket": staging_bucket,
    }
