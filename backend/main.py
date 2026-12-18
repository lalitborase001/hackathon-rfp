import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from agents.oumi_judge_agent import OumiJudgeAgent
from agents.pricing_agent import PricingAgent
from agents.sales_agent import SalesAgent
from agents.technical_agent import TechnicalAgent

logger = logging.getLogger("rfp_backend")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

app = FastAPI(
    title="Agentic AI RFP Automation Backend",
    description="Multi-agent RFP analysis, technical SKU matching, Oumi evaluation, and pricing API.",
    version="1.1.0",
)


def _get_allowed_origins() -> List[str]:
    raw = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    return origins or ["http://localhost:3000", "http://127.0.0.1:3000"]


allowed_origins = _get_allowed_origins()
allow_credentials = "*" not in allowed_origins

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=allow_credentials,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


class HealthResponse(BaseModel):
    status: str
    groq_configured: bool
    oumi_available: bool


class RFPCandidate(BaseModel):
    file_name: str
    rfp_id: str
    title: str
    due_date: str
    due_date_iso: Optional[str] = None
    priority_rank: int


def _select_rfp(sales_agent: SalesAgent, rfp_file: Optional[str]) -> Dict[str, Any]:
    """
    Resolve either the user-requested RFP filename (safely constrained to data/rfps)
    or the highest-priority (earliest due date) RFP candidate.
    """
    if rfp_file:
        try:
            resolved = sales_agent.resolve_rfp_path(rfp_file)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        except FileNotFoundError as e:
            raise HTTPException(status_code=404, detail=str(e))

        candidates = sales_agent.list_rfp_candidates()
        for candidate in candidates:
            if Path(candidate["file_path"]).resolve() == Path(resolved).resolve():
                return candidate
        return {
            "file_name": Path(resolved).name,
            "file_path": resolved,
            "priority_rank": None,
        }

    most_urgent = sales_agent.select_most_urgent_rfp()
    if not most_urgent:
        raise HTTPException(status_code=404, detail="No RFP files found in data/rfps")
    return most_urgent


def _read_rfp_text(file_path: str) -> str:
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            return f.read()
    except OSError as e:
        logger.exception("Failed reading RFP file %s", file_path)
        raise HTTPException(status_code=500, detail=f"Error reading RFP file: {e}")


@app.get("/")
def root() -> Dict[str, Any]:
    return {
        "service": "Agentic AI RFP Automation Backend",
        "status": "ok",
        "docs": "/docs",
        "endpoints": ["/health", "/rfps", "/sales/run", "/technical/run", "/pricing/run", "/rfp/full-run"],
    }


@app.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    from agents.oumi_judge_agent import OUMI_AVAILABLE

    return HealthResponse(
        status="ok",
        groq_configured=bool(os.getenv("GROQ_API_KEY", "").strip()),
        oumi_available=OUMI_AVAILABLE,
    )


@app.get("/rfps", response_model=List[RFPCandidate])
def list_rfps() -> List[RFPCandidate]:
    """List all available RFPs sorted by earliest deadline (highest priority first)."""
    sales_agent = SalesAgent()
    candidates = sales_agent.list_rfp_candidates()
    return [
        RFPCandidate(
            file_name=c["file_name"],
            rfp_id=c["rfp_id"],
            title=c["title"],
            due_date=c["due_date"],
            due_date_iso=c.get("due_date_iso"),
            priority_rank=c["priority_rank"],
        )
        for c in candidates
    ]


@app.get("/sales/run")
def sales_run(rfp_file: Optional[str] = Query(default=None, description="Optional RFP filename in data/rfps")):
    """Run the Sales Agent on the most urgent RFP (or a specified RFP file)."""
    try:
        sales_agent = SalesAgent()
    except Exception as e:
        logger.exception("Failed to initialize SalesAgent")
        raise HTTPException(status_code=500, detail=f"Failed to initialize SalesAgent: {e}")

    selected = _select_rfp(sales_agent, rfp_file)

    try:
        info = sales_agent.summarize_rfp(selected["file_path"])
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception("Error summarizing RFP")
        raise HTTPException(status_code=502, detail=f"Error summarizing RFP: {e}")

    return {
        "rfp_id": info.rfp_id,
        "title": info.title,
        "due_date": info.due_date,
        "due_date_iso": info.due_date_iso,
        "priority_rank": selected.get("priority_rank"),
        "scope_summary": info.scope_summary,
        "file_name": Path(info.file_path).name,
        "file_path": info.file_path,
        "llm_used": info.llm_used,
        "analysis_source": info.analysis_source,
        "warning": info.warning,
    }


@app.get("/technical/run")
def technical_run(rfp_file: Optional[str] = Query(default=None, description="Optional RFP filename in data/rfps")):
    """Run the Technical Agent on the most urgent RFP (or a specified RFP file)."""
    try:
        sales_agent = SalesAgent()
        technical_agent = TechnicalAgent()
    except Exception as e:
        logger.exception("Failed to initialize agents for /technical/run")
        raise HTTPException(status_code=500, detail=f"Failed to initialize agents: {e}")

    selected = _select_rfp(sales_agent, rfp_file)
    rfp_text = _read_rfp_text(selected["file_path"])

    try:
        result = technical_agent.match_specs(rfp_text)
    except Exception as e:
        logger.exception("Error in TechnicalAgent.match_specs")
        raise HTTPException(status_code=500, detail=f"Error in TechnicalAgent.match_specs: {e}")

    return result


@app.get("/pricing/run")
def pricing_run(rfp_file: Optional[str] = Query(default=None, description="Optional RFP filename in data/rfps")):
    """Run Technical Agent + Pricing Agent in sequence on the most urgent RFP (or a specified RFP file)."""
    try:
        sales_agent = SalesAgent()
        technical_agent = TechnicalAgent()
        pricing_agent = PricingAgent()
    except Exception as e:
        logger.exception("Failed to initialize agents for /pricing/run")
        raise HTTPException(status_code=500, detail=f"Failed to initialize agents: {e}")

    selected = _select_rfp(sales_agent, rfp_file)
    rfp_text = _read_rfp_text(selected["file_path"])

    try:
        technical_result = technical_agent.match_specs(rfp_text)
    except Exception as e:
        logger.exception("Error in TechnicalAgent")
        raise HTTPException(status_code=500, detail=f"Error in TechnicalAgent: {e}")

    try:
        pricing_result = pricing_agent.price_from_technical_result(technical_result)
    except Exception as e:
        logger.exception("Error in PricingAgent")
        raise HTTPException(status_code=500, detail=f"Error in PricingAgent: {e}")

    return {
        "rfp_file": Path(selected["file_path"]).name,
        "technical": technical_result,
        "pricing": pricing_result,
    }


@app.get("/rfp/full-run")
def full_rfp_run(rfp_file: Optional[str] = Query(default=None, description="Optional RFP filename in data/rfps")):
    """
    Main Agent orchestrator endpoint:
    Prioritizes RFPs by deadline, then runs Sales, Technical, Oumi Judge, and Pricing agents.
    """
    try:
        sales_agent = SalesAgent()
        technical_agent = TechnicalAgent()
        pricing_agent = PricingAgent()
        oumi_judge_agent = OumiJudgeAgent()
    except Exception as e:
        logger.exception("Failed to initialize agents for /rfp/full-run")
        raise HTTPException(status_code=500, detail=f"Failed to initialize agents: {e}")

    candidates = sales_agent.list_rfp_candidates()
    selected = _select_rfp(sales_agent, rfp_file)
    rfp_text = _read_rfp_text(selected["file_path"])

    # 1) Sales Agent (summary & metadata)
    try:
        sales_info = sales_agent.summarize_rfp(selected["file_path"])
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.exception("Error in SalesAgent")
        raise HTTPException(status_code=502, detail=f"Error in SalesAgent: {e}")

    # 2) Technical Agent (spec matching)
    try:
        technical_result = technical_agent.match_specs(rfp_text)
    except Exception as e:
        logger.exception("Error in TechnicalAgent")
        raise HTTPException(status_code=500, detail=f"Error in TechnicalAgent: {e}")

    # 3) Oumi Judge Agent (evaluation / reward signal)
    try:
        oumi_judgement = oumi_judge_agent.evaluate_technical_output(technical_result)
    except Exception as e:
        logger.exception("Error in OumiJudgeAgent")
        raise HTTPException(status_code=500, detail=f"Error in OumiJudgeAgent: {e}")

    # 4) Pricing Agent
    try:
        pricing_result = pricing_agent.price_from_technical_result(technical_result)
    except Exception as e:
        logger.exception("Error in PricingAgent")
        raise HTTPException(status_code=500, detail=f"Error in PricingAgent: {e}")

    notices: List[str] = [
        "SKU catalog (data/sku/sku.csv) and pricing (data/pricing/pricing.csv) are sample/dummy datasets for demonstration."
    ]
    if sales_info.warning:
        notices.append(sales_info.warning)
    if not oumi_judgement.get("oumi_available", False):
        notices.append("Oumi package is unavailable; evaluation scores use deterministic fallback.")

    return {
        "status": "completed",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "rfp_file": Path(selected["file_path"]).name,
        "rfp_candidates": [
            {
                "file_name": c["file_name"],
                "rfp_id": c["rfp_id"],
                "title": c["title"],
                "due_date": c["due_date"],
                "due_date_iso": c.get("due_date_iso"),
                "priority_rank": c["priority_rank"],
            }
            for c in candidates
        ],
        "sales_summary": {
            "rfp_id": sales_info.rfp_id,
            "title": sales_info.title,
            "due_date": sales_info.due_date,
            "due_date_iso": sales_info.due_date_iso,
            "priority_rank": selected.get("priority_rank"),
            "scope_summary": sales_info.scope_summary,
            "llm_used": sales_info.llm_used,
            "analysis_source": sales_info.analysis_source,
            "warning": sales_info.warning,
        },
        "technical": technical_result,
        "oumi_judgement": oumi_judgement,
        "pricing": pricing_result,
        "data_notices": notices,
    }
