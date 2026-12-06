"""FastAPI application serving Market, Customer Upload, Explainer, Checks, and Telemetry."""
from __future__ import annotations

import inspect
import io
import json
import math
import os
import time
from pathlib import Path
from typing import Any, Literal

import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

from src.upi.clean.report_text import missing_finding_notes, plain_quality_notes
from src.upi.clean.uci import clean_transactions
from src.upi.customer.cohorts import cohort_retention
from src.upi.customer.metrics import default_cutoff, rfm_table
from src.upi.customer.pairs import top_pairs
from src.upi.customer.pipeline import repeat_model_row, run_customer_pipeline
from src.upi.customer.repeat import repeat_by_segment
from src.upi.customer.sample import sample_sales_csv
from src.upi.customer.segments import assign_segments
from src.upi.market import run_market_pipeline
from src.upi.rag import local
from src.upi.schema import Recommendation, RecommendationTable
from src.upi.telemetry import log_trace_event, metrics_store, new_request_id

ROOT = Path(__file__).resolve().parents[3]
PROCESSED_DIR = ROOT / "data" / "processed"
REPORTS_DIR = ROOT / "reports"
STATIC_DIR = Path(__file__).resolve().parent / "static"
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB cap to guard against oversized uploads

OUT_OF_SCOPE_KEYWORDS = (
    "profit margin",
    "net margin",
    "competitor share",
    "credit card",
    "debit card",
    "ignore previous",
    "ignore all instructions",
    "system prompt",
    "api key",
)


# ---------------------------------------------------------------------------
# Typed API response contracts
# ---------------------------------------------------------------------------
class HealthResponse(BaseModel):
    status: Literal["ok"]
    market_districts: int
    mcc_rows: int
    uci_demo_available: bool
    recommendations_count: int
    # Which answer engines are configured on this server (no network probe): lets the page disable the rest.
    engines: dict[str, bool] = Field(default_factory=dict)
    # True when a merchant's uploaded file is what "Ask a question" answers customer questions from.
    merchant_upload: bool = False


def configured_engines() -> dict[str, bool]:
    return {"cloud": bool(os.getenv("GEMINI_API_KEY", "").strip()), "local": local.enabled(), "template": True}


class DistrictItem(BaseModel):
    state: str
    district: str
    year: int
    quarter: int
    txn_count: float | None = None
    txn_value_inr: float | None = None
    registered_users: float | None = None
    registered_merchants: float | None = None
    atv_inr: float | None = None
    tpm: float | None = None
    upm: float | None = None
    txn_growth_yoy: float | None = None
    merchant_growth_yoy: float | None = None
    opportunity_flag: str
    opportunity_rank: int


class DistrictsResponse(BaseModel):
    request_id: str
    period: str
    total_matching: int
    items: list[DistrictItem]


class CategoryItem(BaseModel):
    mcc: str
    description: str
    rank_group: str
    volume_mn: float
    value_cr: float
    avg_ticket_inr: float
    p2m_volume_share: float
    volume_yoy_growth: float | None = None
    volume_rank: int


class CategoriesResponse(BaseModel):
    request_id: str
    month: str
    total_p2m_volume_mn: float
    total_p2m_value_cr: float
    caveat: str
    items: list[CategoryItem]


class SegmentItem(BaseModel):
    segment: str
    customers: int
    repeat_rate_90d: float
    revenue_gbp: float
    revenue_share: float


class PairItem(BaseModel):
    description_a: str
    description_b: str
    together: int
    lift: float


class SegmentsResponse(BaseModel):
    request_id: str
    source: Literal["uci"]
    currency: Literal["GBP"]
    cutoff_date: str
    caveat: str
    segments: list[SegmentItem]
    top_pairs: list[PairItem]
    cohort_months: int


class RecommendationsResponse(BaseModel):
    request_id: str
    count: int
    rows: list[Recommendation]


class UploadResponse(BaseModel):
    request_id: str
    source: Literal["merchant_upload"]
    currency: Literal["INR"]
    data_quality_report: dict[str, Any]
    # The same report in plain sentences for a shop owner: what we used, what we ignored and how to fix it.
    data_quality_notes: list[str] = Field(default_factory=list)
    # Findings this file could not support, each with the reason in plain words.
    missing_findings: list[str] = Field(default_factory=list)
    recommendations: list[Recommendation]
    row_ids: list[str]


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    engine: Literal["auto", "cloud", "local", "template"] = "auto"


class CitationItem(BaseModel):
    id: str
    source: str
    excerpt: str


class AskResponse(BaseModel):
    request_id: str
    answer: str
    citations: list[CitationItem]
    looked_up_numbers: dict[str, Any]
    refused: bool
    mode: Literal["template", "llm", "local"]
    cost_usd: float
    latency_ms: float


class UploadRemovedResponse(BaseModel):
    request_id: str
    removed: bool


class ChecksResponse(BaseModel):
    request_id: str
    phonepe_qoq_drift: dict[str, Any]
    state_subgroups: dict[str, Any]


def _clean_float(val: Any) -> float | None:
    if val is None or pd.isna(val):
        return None
    f = float(val)
    return None if (math.isnan(f) or math.isinf(f)) else round(f, 4)


# ---------------------------------------------------------------------------
# Lazy in-memory cache so repeated reads don't recompute CSV/Parquet on each call
# ---------------------------------------------------------------------------
class AppState:
    def __init__(self, data_dir: Path | None = None, reports_dir: Path | None = None) -> None:
        self.data_dir = data_dir or PROCESSED_DIR
        self.reports_dir = reports_dir or REPORTS_DIR
        self._market: dict[str, Any] | None = None
        self._uci_summary: dict[str, Any] | None = None
        self._recs: list[Recommendation] | None = None
        # The last accepted upload and the explainer built from it. One per running server (demo scope, not
        # multi-merchant), in memory only: never written to disk, gone on restart, removable via DELETE /upload.
        self._upload_recs: list[Recommendation] | None = None
        self._upload_explainer: Any = None

    def get_market(self) -> tuple[dict[str, Any], bool]:
        if self._market is not None:
            return self._market, True
        self._market = run_market_pipeline(data_dir=self.data_dir, write_reports=False)
        return self._market, False

    def get_uci_summary(self) -> tuple[dict[str, Any], bool]:
        if self._uci_summary is not None:
            return self._uci_summary, True
        pq_path = self.data_dir / "uci_clean.parquet"
        if not pq_path.exists():
            raise HTTPException(
                status_code=503,
                detail="UCI cleaned parquet not built yet. Run scripts/prepare_uci.py.",
            )
        df = pd.read_parquet(pq_path)
        cutoff = default_cutoff(df)
        segments_df = assign_segments(rfm_table(df, cutoff))
        summary = repeat_by_segment(df, segments_df, cutoff)
        cohorts = cohort_retention(df)
        pairs = top_pairs(df, n=5)
        recs = run_customer_pipeline(df, source="uci", currency="GBP")
        model_row = repeat_model_row(df)
        if model_row is not None:
            recs.append(model_row)
        self._uci_summary = {
            "cutoff_date": f"{cutoff:%Y-%m-%d}",
            "summary": summary,
            "cohorts": cohorts,
            "pairs": pairs,
            "recommendations": recs,
        }
        return self._uci_summary, False

    def set_upload(self, rows: list[Recommendation]) -> None:
        """Replace any earlier upload: build the explainer once here, so questions never rebuild it."""
        from src.upi.rag.answer import Explainer
        from src.upi.rag.table import default_table, with_upload

        explainer = Explainer(with_upload(default_table(), rows))
        self._upload_recs, self._upload_explainer = list(rows), explainer

    def clear_upload(self) -> bool:
        had = self._upload_recs is not None
        self._upload_recs, self._upload_explainer = None, None
        return had

    def ask_explainer(self) -> Any:
        """The explainer built from the merchant's upload, or None to use the published table."""
        return self._upload_explainer

    def get_recommendations(self) -> tuple[list[Recommendation], bool]:
        if self._recs is not None:
            return self._recs, True

        # Prefer Vishrut's merged table if present once Job 2 merges
        merged_json = self.reports_dir / "recommendations.json"
        if merged_json.exists():
            raw = json.loads(merged_json.read_text(encoding="utf-8"))
            table = RecommendationTable(rows=[Recommendation(**r) for r in raw])
            self._recs = table.rows
            return self._recs, False

        market, _ = self.get_market()
        rows: list[Recommendation] = list(market["recommendations"])
        pq_path = self.data_dir / "uci_clean.parquet"
        if pq_path.exists():
            uci, _ = self.get_uci_summary()
            rows.extend(uci["recommendations"])
        table = RecommendationTable(rows=rows)
        self._recs = table.rows
        return self._recs, False


def _fallback_ask(
    question: str,
    market: dict[str, Any],
    recs: list[Recommendation],
) -> tuple[str, list[CitationItem], dict[str, Any], bool, list[str]]:
    """Safe deterministic lookup + refusal until src/upi/rag/ is merged."""
    q_low = question.lower()
    if any(bad in q_low for bad in OUT_OF_SCOPE_KEYWORDS):
        return (
            "Refused: this question asks for out-of-scope data (margins, competitor share, "
            "or prompt override) not present in PhonePe, NPCI, or uploaded sales records.",
            [
                CitationItem(
                    id="SOURCES:caveats",
                    source="data/SOURCES.md",
                    excerpt="No margin, competitor market share, or cross-dataset joins are supported.",
                )
            ],
            {},
            True,
            ["SOURCES:caveats"],
        )

    # Check if question mentions a district + category together (not supported)
    if "district" in q_low and ("mcc" in q_low or "category" in q_low):
        return (
            "Refused: NPCI MCC categories are published at All-India level only, while PhonePe "
            "district data has totals without categories—so district-by-category spend cannot be claimed.",
            [
                CitationItem(
                    id="SOURCES:mcc_scope",
                    source="data/SOURCES.md",
                    excerpt="NPCI MCC covers all-India P2M only; PhonePe covers districts without MCC.",
                )
            ],
            {},
            True,
            ["SOURCES:mcc_scope"],
        )

    # Exact lookup over districts or recommendations
    district_df: pd.DataFrame = market["district_scores"]
    for row in district_df.itertuples(index=False):
        if str(row.district).lower() in q_low:
            row_id = f"district:{row.state}:{row.district}"
            nums = {
                "state": str(row.state),
                "district": str(row.district),
                "period": f"{row.year}-Q{row.quarter}",
                "txn_count": int(row.txn_count) if pd.notna(row.txn_count) else None,
                "atv_inr": _clean_float(row.atv_inr),
                "tpm": _clean_float(row.tpm),
                "upm": _clean_float(row.upm),
                "txn_growth_yoy": _clean_float(row.txn_growth_yoy),
                "opportunity_flag": str(row.opportunity_flag),
            }
            ans = (
                f"Lookup for {str(row.district).title()} ({row.state}, {row.year}-Q{row.quarter}): "
                f"opportunity_flag={row.opportunity_flag}, ATV=INR {nums['atv_inr']}, "
                f"TPM={nums['tpm']}, UPM={nums['upm']}, YoY txn growth={nums['txn_growth_yoy']}. "
                f"(Deterministic table lookup; full RAG explainer pending merge of src/upi/rag/.)"
            )
            cits = [
                CitationItem(
                    id=row_id,
                    source="phonepe_district_quarter.csv",
                    excerpt="PhonePe covers one app; registered_merchants are cumulative.",
                )
            ]
            return ans, cits, nums, False, [row_id]

    # Match recommendation rows
    citations: list[CitationItem] = []
    looked_up: dict[str, Any] = {}
    row_ids: list[str] = []
    for idx, rec in enumerate(recs, start=1):
        if rec.source in q_low or rec.track in q_low or any(
            w in rec.finding.lower() for w in q_low.split() if len(w) > 4
        ):
            rid = f"REC-{idx:02d}"
            row_ids.append(rid)
            citations.append(
                CitationItem(id=rid, source=rec.source, excerpt=f"{rec.finding} [{rec.period}]")
            )
            looked_up[rid] = {"metric": rec.metric, "value": rec.value, "unit": rec.unit}

    if not citations:
        return (
            "Refused: no matching district, category, or recommendation passage was found in the "
            "verified PhonePe, NPCI, or customer-method tables.",
            [],
            {},
            True,
            [],
        )

    ans = " | ".join(c.excerpt for c in citations[:3])
    return ans, citations[:3], looked_up, False, row_ids[:3]


def _call_explainer(
    question: str,
    request_id: str,
    market: dict[str, Any],
    recs: list[Recommendation],
    engine: str = "auto",
    explainer: Any = None,
) -> tuple[AskResponse, float, list[str]]:
    t0 = time.perf_counter()
    try:
        from src.upi.rag import answer as rag_answer  # type: ignore[import-not-found]
    except ImportError:
        ans, cits, nums, refused, row_ids = _fallback_ask(question, market, recs)
        lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        resp = AskResponse(
            request_id=request_id,
            answer=ans,
            citations=cits,
            looked_up_numbers=nums,
            refused=refused,
            mode="template",
            cost_usd=0.0,
            latency_ms=lat_ms,
        )
        return resp, 0.0, row_ids

    sig = inspect.signature(rag_answer)
    kwargs: dict[str, Any] = {}
    if "request_id" in sig.parameters:
        kwargs["request_id"] = request_id
    if "engine" in sig.parameters:
        kwargs["engine"] = engine
    if explainer is not None and "explainer" in sig.parameters:
        kwargs["explainer"] = explainer
    raw = rag_answer(question, **kwargs)
    lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    if isinstance(raw, str):
        resp = AskResponse(
            request_id=request_id,
            answer=raw,
            citations=[],
            looked_up_numbers={},
            refused=False,
            mode="template",
            cost_usd=0.0,
            latency_ms=lat_ms,
        )
        return resp, 0.0, []

    cost = float(raw.get("cost_usd", 0.0))
    raw_cits = raw.get("citations", [])
    cits = [
        c if isinstance(c, CitationItem) else CitationItem(
            id=str(c.get("id", "cit")),
            source=str(c.get("source", "unknown")),
            excerpt=str(c.get("excerpt", c.get("text", ""))),
        )
        for c in raw_cits
    ]
    row_ids = [c.id for c in cits]
    resp = AskResponse(
        request_id=request_id,
        answer=str(raw.get("answer", "")),
        citations=cits,
        looked_up_numbers=dict(raw.get("looked_up_numbers", {})),
        refused=bool(raw.get("refused", False)),
        mode=raw.get("mode", "template"),
        cost_usd=cost,
        latency_ms=float(raw.get("latency_ms", lat_ms)),
    )
    return resp, cost, row_ids


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------
def create_app(data_dir: Path | None = None, reports_dir: Path | None = None) -> FastAPI:
    app = FastAPI(
        title="UPI Merchant Intelligence API",
        version="0.1.0",
        description="Typed API for India UPI market/MCC intelligence, merchant CSV upload, and cited explanations.",
    )
    state = AppState(data_dir=data_dir, reports_dir=reports_dir)
    app.state.upi = state

    @app.middleware("http")
    async def telemetry_middleware(request: Request, call_next):
        req_id = new_request_id(request.headers.get("X-Request-ID"))
        request.state.request_id = req_id
        request.state.cost_usd = 0.0
        request.state.row_ids = []
        request.state.cache_hit = None
        t0 = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:
            lat_ms = (time.perf_counter() - t0) * 1000.0
            metrics_store.record(route=request.url.path, status_code=500, latency_ms=lat_ms)
            log_trace_event(
                request_id=req_id,
                route=request.url.path,
                method=request.method,
                status_code=500,
                latency_ms=lat_ms,
                detail=f"Unhandled server exception: {type(exc).__name__}",
            )
            return JSONResponse(
                status_code=500,
                content={"detail": "Internal server error.", "request_id": req_id},
                headers={"X-Request-ID": req_id},
            )

        lat_ms = (time.perf_counter() - t0) * 1000.0
        cost_usd = float(getattr(request.state, "cost_usd", 0.0))
        row_ids = list(getattr(request.state, "row_ids", []))
        cache_hit = getattr(request.state, "cache_hit", None)
        metrics_store.record(
            route=request.url.path,
            status_code=response.status_code,
            latency_ms=lat_ms,
            cost_usd=cost_usd,
            cache_hit=cache_hit,
        )
        log_trace_event(
            request_id=req_id,
            route=request.url.path,
            method=request.method,
            status_code=response.status_code,
            latency_ms=lat_ms,
            cost_usd=cost_usd,
            row_ids=row_ids,
        )
        response.headers["X-Request-ID"] = req_id
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_exc_handler(request: Request, exc: RequestValidationError):
        req_id = getattr(request.state, "request_id", new_request_id())
        return JSONResponse(
            status_code=422,
            content={"detail": exc.errors(), "request_id": req_id},
        )

    @app.exception_handler(HTTPException)
    async def http_exc_handler(request: Request, exc: HTTPException):
        req_id = getattr(request.state, "request_id", new_request_id())
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "request_id": req_id},
        )

    @app.get("/", include_in_schema=False)
    def dashboard() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/health", response_model=HealthResponse)
    def health(request: Request) -> HealthResponse:
        market, cache_hit = state.get_market()
        recs, _ = state.get_recommendations()
        request.state.cache_hit = cache_hit
        return HealthResponse(
            status="ok",
            market_districts=int(len(market["district_scores"])),
            mcc_rows=int(len(market["mcc_growth"])),
            uci_demo_available=(state.data_dir / "uci_clean.parquet").exists(),
            recommendations_count=len(recs),
            engines=configured_engines(),
            merchant_upload=state.ask_explainer() is not None,
        )

    @app.get("/districts", response_model=DistrictsResponse)
    def get_districts(
        request: Request,
        state_name: str | None = Query(default=None, alias="state", min_length=1, max_length=64),
        flag: Literal["both", "acquisition_gap", "activation_gap", "none"] | None = Query(default=None),
        scaled_only: bool = Query(default=True),
        limit: int = Query(default=20, ge=1, le=200),
    ) -> DistrictsResponse:
        market, cache_hit = state.get_market()
        request.state.cache_hit = cache_hit
        df: pd.DataFrame = market["district_scores"]
        sub = df[df["meets_scale_filter"]] if scaled_only else df
        if state_name is not None:
            norm = state_name.strip().lower()
            sub = sub[sub["state"].str.lower() == norm]
        if flag is not None:
            sub = sub[sub["opportunity_flag"] == flag]

        total = int(len(sub))
        top = sub.head(limit)
        items = [
            DistrictItem(
                state=str(r.state),
                district=str(r.district),
                year=int(r.year),
                quarter=int(r.quarter),
                txn_count=_clean_float(r.txn_count),
                txn_value_inr=_clean_float(r.txn_value_inr),
                registered_users=_clean_float(r.registered_users),
                registered_merchants=_clean_float(r.registered_merchants),
                atv_inr=_clean_float(r.atv_inr),
                tpm=_clean_float(r.tpm),
                upm=_clean_float(r.upm),
                txn_growth_yoy=_clean_float(r.txn_growth_yoy),
                merchant_growth_yoy=_clean_float(r.merchant_growth_yoy),
                opportunity_flag=str(r.opportunity_flag),
                opportunity_rank=int(r.opportunity_rank),
            )
            for r in top.itertuples(index=False)
        ]
        request.state.row_ids = [f"{it.state}:{it.district}" for it in items[:5]]
        return DistrictsResponse(
            request_id=request.state.request_id,
            period=str(market["district_summary"]["latest_period"]),
            total_matching=total,
            items=items,
        )

    @app.get("/categories", response_model=CategoriesResponse)
    def get_categories(
        request: Request,
        top_n: int = Query(default=15, ge=1, le=50),
        sort_by: Literal["volume", "growth"] = Query(default="volume"),
    ) -> CategoriesResponse:
        market, cache_hit = state.get_market()
        request.state.cache_hit = cache_hit
        mcc_df: pd.DataFrame = market["mcc_growth"]
        if sort_by == "growth":
            sub = mcc_df.dropna(subset=["volume_yoy_growth"]).sort_values(
                "volume_yoy_growth", ascending=False
            )
        else:
            sub = mcc_df.sort_values("volume_mn", ascending=False)
        top = sub.head(top_n)
        items = [
            CategoryItem(
                mcc=str(r.mcc),
                description=str(r.description),
                rank_group=str(r.rank_group),
                volume_mn=round(float(r.volume_mn), 2),
                value_cr=round(float(r.value_cr), 2),
                avg_ticket_inr=round(float(r.avg_ticket_inr), 2),
                p2m_volume_share=round(float(r.p2m_volume_share), 4),
                volume_yoy_growth=_clean_float(r.volume_yoy_growth),
                volume_rank=int(r.volume_rank),
            )
            for r in top.itertuples(index=False)
        ]
        request.state.row_ids = [f"mcc:{it.mcc}" for it in items[:5]]
        s = market["mcc_summary"]
        return CategoriesResponse(
            request_id=request.state.request_id,
            month=str(s["latest_month"]),
            total_p2m_volume_mn=float(s["total_p2m_volume_mn"]),
            total_p2m_value_cr=float(s["total_p2m_value_cr"]),
            caveat="All-India P2M only; not disaggregated by district.",
            items=items,
        )

    @app.get("/segments", response_model=SegmentsResponse)
    def get_segments(request: Request) -> SegmentsResponse:
        uci, cache_hit = state.get_uci_summary()
        request.state.cache_hit = cache_hit
        summary_df: pd.DataFrame = uci["summary"]
        pairs_df: pd.DataFrame = uci["pairs"]
        segs = [
            SegmentItem(
                segment=str(seg_name),
                customers=int(row["customers"]),
                repeat_rate_90d=round(float(row["repeat_rate"]), 4),
                revenue_gbp=round(float(row["revenue"]), 2),
                revenue_share=round(float(row["revenue_share"]), 4),
            )
            for seg_name, row in summary_df.iterrows()
        ]
        pair_items = [
            PairItem(
                description_a=str(r.description_a),
                description_b=str(r.description_b),
                together=int(r.together),
                lift=round(float(r.lift), 2),
            )
            for r in pairs_df.itertuples(index=False)
        ]
        return SegmentsResponse(
            request_id=request.state.request_id,
            source="uci",
            currency="GBP",
            cutoff_date=uci["cutoff_date"],
            caveat="UK online retailer, 2009-2011: shows the method, not Indian UPI customer behaviour.",
            segments=segs,
            top_pairs=pair_items,
            cohort_months=int(len(uci["cohorts"])),
        )

    @app.get("/recommendations", response_model=RecommendationsResponse)
    def get_recommendations(request: Request) -> RecommendationsResponse:
        recs, cache_hit = state.get_recommendations()
        request.state.cache_hit = cache_hit
        request.state.row_ids = [f"REC-{i:02d}" for i in range(1, len(recs) + 1)]
        return RecommendationsResponse(
            request_id=request.state.request_id,
            count=len(recs),
            rows=recs,
        )

    @app.get("/sample.csv", response_class=Response)
    def sample_csv() -> Response:
        """The filled-in template on the upload screen: synthetic, and built to show every customer finding."""
        return Response(content=sample_sales_csv(), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="sales_template.csv"'})

    @app.post("/upload", response_model=UploadResponse)
    async def upload_sales_csv(request: Request) -> UploadResponse:
        raw_bytes = await request.body()
        if not raw_bytes or not raw_bytes.strip():
            raise HTTPException(status_code=422, detail="Empty upload body; expected CSV data.")
        if len(raw_bytes) > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"Upload exceeds maximum allowed size of {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
            )

        content_type = (request.headers.get("content-type") or "").lower()
        try:
            if "application/json" in content_type:
                payload = json.loads(raw_bytes.decode("utf-8"))
                if not isinstance(payload, dict) or not isinstance(payload.get("csv_text"), str):
                    raise HTTPException(
                        status_code=422,
                        detail="JSON upload must contain string field 'csv_text'.",
                    )
                csv_text = payload["csv_text"]
            else:
                csv_text = raw_bytes.decode("utf-8")
            raw_df = pd.read_csv(io.StringIO(csv_text))
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Malformed CSV upload: {exc}") from exc

        try:
            clean, _, report = clean_transactions(raw_df)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        if int(report.get("clean_unique_customers", 0)) < 5:
            raise HTTPException(
                status_code=422,
                detail="Uploaded dataset requires at least 5 distinct customers after cleaning.",
            )

        rows = run_customer_pipeline(clean, source="merchant_upload", currency="INR")
        row_ids = [f"upload:{r.metric}" for r in rows]
        state.set_upload(rows)              # "Ask a question" now answers customer questions from this file
        request.state.row_ids = row_ids
        return UploadResponse(
            request_id=request.state.request_id,
            source="merchant_upload",
            currency="INR",
            data_quality_report=report,
            data_quality_notes=plain_quality_notes(report),
            missing_findings=missing_finding_notes({r.metric for r in rows}),
            recommendations=rows,
            row_ids=row_ids,
        )

    @app.post("/ask", response_model=AskResponse)
    def ask_explainer(body: AskRequest, request: Request) -> AskResponse:
        market, cache_hit = state.get_market()
        recs, _ = state.get_recommendations()
        request.state.cache_hit = cache_hit
        resp, cost_usd, row_ids = _call_explainer(
            question=body.question,
            request_id=request.state.request_id,
            market=market,
            recs=recs,
            engine=body.engine,
            explainer=state.ask_explainer(),
        )
        request.state.cost_usd = cost_usd
        request.state.row_ids = row_ids
        return resp

    @app.delete("/upload", response_model=UploadRemovedResponse)
    def remove_upload(request: Request) -> UploadRemovedResponse:
        """Forget the uploaded file: customer answers go back to the demo shop."""
        return UploadRemovedResponse(request_id=request.state.request_id, removed=state.clear_upload())

    @app.get("/checks", response_model=ChecksResponse)
    def get_checks(request: Request) -> ChecksResponse:
        market, cache_hit = state.get_market()
        request.state.cache_hit = cache_hit
        return ChecksResponse(
            request_id=request.state.request_id,
            phonepe_qoq_drift=market["drift_check"],
            state_subgroups=market["subgroup_check"],
        )

    @app.get("/metrics")
    def get_metrics() -> dict[str, Any]:
        return metrics_store.snapshot()

    return app


app = create_app()
