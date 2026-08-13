"""MAHA Celery task catalogue.

Task modules will be registered here in later phases (website crawling,
document processing, embeddings, competitor research, content generation,
publishing, analytics, scheduled campaigns). The file must stay importable and
may carry health-check tasks now.
"""

from celery import shared_task  # noqa: F401 (kept for future task modules)
