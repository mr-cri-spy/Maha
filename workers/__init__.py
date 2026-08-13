"""MAHA Celery worker application.

Per Tech Stack §7 / Installation §8: Redis + Celery for website crawling,
competitor analysis, content generation, social publishing, lead processing,
analytics collection, scheduled campaigns, and AI reports.

This package shares the backend config (workers/celery_app.py processes tasks
that import backend modules). Maintained as part of the modular monolith, not a
separate microservice (Master §7).
"""
