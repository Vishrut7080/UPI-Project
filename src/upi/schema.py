"""Shared contract between the market track (Garima) and the customer track (Vishrut)."""
from typing import Literal
from pydantic import BaseModel, Field

class Recommendation(BaseModel):
    """One row of the 8-10 row recommendation table."""
    finding: str = Field(min_length=1)                                  # plain-English result
    source: Literal["phonepe", "npci", "uci", "merchant_upload"]        # dataset origin
    track: Literal["market", "customer"]                                # never joined
    period: str = Field(min_length=1)                                   # e.g. "2026-Q3", "2009-12 to 2011-12"
    metric: str = Field(min_length=1)                                   # e.g. "repeat_rate_90d"
    value: float | None = None                                          # ratio for %, e.g. 0.38; None if N/A (never 0-filled)
    unit: Literal["INR", "GBP", "ratio", "count", "multiple"]           # explicit unit; never mix INR and GBP
    action: str = Field(min_length=1)                                   # what a merchant should do
    confidence: Literal["high", "medium", "low"]
    kpi: str = Field(min_length=1)                                      # how to measure whether the action worked
    caveat: str = ""                                                    # optional explicit limit for the explainer
    
class RecommendationTable(BaseModel):
    rows: list[Recommendation] = Field(min_length=1, max_length=12)