"""India market-track analytics (PhonePe Pulse + NPCI)."""
from src.upi.market.pipeline import market_recommendations, market_table, run_market_pipeline

__all__ = ["market_table", "market_recommendations", "run_market_pipeline"]
