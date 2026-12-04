"""FastAPI service for UPI Merchant Intelligence."""
from src.upi.api.app import app, create_app

__all__ = ["app", "create_app"]
