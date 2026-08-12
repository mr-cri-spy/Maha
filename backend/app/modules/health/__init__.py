"""Health and readiness endpoints.

Per Settings/Database/Deployment spec §24: health verifies application
availability; readiness verifies dependencies (database, Redis, config)
without exposing sensitive details.
"""
