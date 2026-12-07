"""ASGI entry point: ``uvicorn artfary.api.main:app``."""

from artfary.api.app import create_app

app = create_app()
