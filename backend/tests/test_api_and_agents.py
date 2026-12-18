import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import main  # noqa: E402
from agents.oumi_judge_agent import OumiJudgeAgent  # noqa: E402
from agents.pricing_agent import PricingAgent, _extract_explicit_quantity  # noqa: E402
from agents.sales_agent import SalesAgent, parse_due_date  # noqa: E402
from agents.technical_agent import TechnicalAgent  # noqa: E402

client = TestClient(main.app)


def test_root_and_health():
    r = client.get("/")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    h = client.get("/health")
    assert h.status_code == 200
    body = h.json()
    assert body["status"] == "ok"
    assert isinstance(body["groq_configured"], bool)
    assert isinstance(body["oumi_available"], bool)


def test_rfp_deadline_parsing_and_prioritization():
    assert parse_due_date("31-Dec-2025").isoformat() == "2025-12-31"
    assert parse_due_date("15-Jan-2026").isoformat() == "2026-01-15"
    assert parse_due_date("2026-02-05").isoformat() == "2026-02-05"
    assert parse_due_date("UNKNOWN") is None

    r = client.get("/rfps")
    assert r.status_code == 200
    rfps = r.json()
    assert len(rfps) >= 3
    assert rfps[0]["file_name"] == "rfp1.txt"
    assert rfps[0]["priority_rank"] == 1
    assert rfps[1]["file_name"] == "rfp2.txt"
    assert rfps[2]["file_name"] == "rfp3.txt"


def test_path_traversal_rejected():
    for bad in ("../main.py", "..\\main.py", "rfp1.csv", "nonexistent.txt"):
        r = client.get("/sales/run", params={"rfp_file": bad})
        assert r.status_code in (400, 404), f"Expected rejection for {bad}, got {r.status_code}"


def test_technical_agent_exact_token_matching():
    agent = TechnicalAgent()

    # Should match CAB-001 at 100% (3 core, 1.5 sqmm, XLPE, Copper, 1kV)
    result = agent.match_specs(
        "Scope of Supply:\n- 3 core 1.5 sqmm copper XLPE insulated cable rated for 1kV\n"
    )
    assert result["is_dummy_data"] is True
    matches = result["items"][0]["top_matches"]
    assert matches[0]["sku_id"] == "CAB-001"
    assert matches[0]["score"] == 100
    assert matches[0]["match_percentage"] == 100

    # Regression test: '2' in CAB-003 cores must NOT match '2.5' sqmm in a 4-core cable
    result2 = agent.match_specs(
        "Scope of Supply:\n- 4 core 2.5 sqmm copper PVC insulated cable rated for 1.1kV\n"
    )
    matches2 = result2["items"][0]["top_matches"]
    assert matches2[0]["sku_id"] == "CAB-002"
    assert matches2[0]["score"] == 100
    for m in matches2:
        if m["sku_id"] == "CAB-003":
            assert "cores" not in m["matched_attributes"]


def test_pricing_agent_totals_and_quantity():
    assert _extract_explicit_quantity("3 core 1.5 sqmm cable") == (1.0, True)
    assert _extract_explicit_quantity("3 core 1.5 sqmm cable - 5 units") == (5.0, False)

    pricing_agent = PricingAgent()
    technical = TechnicalAgent().match_specs(
        "Scope of Supply:\n"
        "- 3 core 1.5 sqmm copper XLPE insulated cable rated for 1kV\n"
        "- 4 core 2.5 sqmm copper PVC insulated cable rated for 1.1kV\n"
    )
    pricing = pricing_agent.price_from_technical_result(technical)
    assert pricing["is_dummy_data"] is True
    assert pricing["currency"] == "INR"
    assert pricing["total_material_cost"] == 3000.0
    assert pricing["total_testing_cost"] == 350.0
    assert pricing["grand_total"] == 3350.0
    assert pricing["priced_items"][0]["best_match_sku"] == "CAB-001"
    assert pricing["priced_items"][1]["best_match_sku"] == "CAB-002"


def test_pricing_agent_handles_unmatched_and_missing_sku():
    pricing_agent = PricingAgent()
    res = pricing_agent.price_from_technical_result(
        {"items": [{"rfp_item": "Unknown item", "top_matches": []}]}
    )
    assert res["grand_total"] == 0.0
    assert res["priced_items"][0]["best_match_sku"] is None
    assert res["priced_items"][0]["match_score"] is None

    missing = pricing_agent.price_item("DOES-NOT-EXIST")
    assert missing["found"] is False


def test_oumi_judge_fallback():
    judge = OumiJudgeAgent()
    technical = {
        "items": [
            {"rfp_item": "Item A", "top_matches": [{"sku_id": "CAB-001", "score": 80, "matched_attributes": ["cores"]}]},
            {"rfp_item": "Item B", "top_matches": []},
        ]
    }
    judged = judge.evaluate_technical_output(technical)
    assert len(judged["judged_items"]) == 2
    assert judged["judged_items"][0]["judge_score"] == 80
    assert judged["judged_items"][1]["judge_score"] == 0
    assert judged["judged_items"][1]["best_sku"] is None


def test_sales_agent_mocked_groq_json():
    agent = SalesAgent(allow_fallback=True)
    fake_response = MagicMock()
    fake_response.choices = [MagicMock()]
    fake_response.choices[0].message.content = (
        '{"rfp_id":"RFP-99","title":"Mock RFP","due_date":"2026-06-01","scope_summary":"Supply cables"}'
    )
    fake_client = MagicMock()
    fake_client.chat.completions.create.return_value = fake_response
    agent.client = fake_client

    rfp_path = agent.resolve_rfp_path("rfp1.txt")
    info = agent.summarize_rfp(rfp_path)
    assert info.llm_used is True
    assert info.rfp_id == "RFP-99"
    assert info.due_date_iso == "2026-06-01"


def test_full_workflow_and_individual_endpoints():
    for endpoint in ("/sales/run", "/technical/run", "/pricing/run", "/rfp/full-run"):
        r = client.get(endpoint)
        assert r.status_code == 200, f"{endpoint} failed: {r.text}"

    full = client.get("/rfp/full-run").json()
    assert full["status"] == "completed"
    assert full["rfp_file"] == "rfp1.txt"
    assert full["sales_summary"]["rfp_id"] == "2025-001"
    assert len(full["technical"]["items"]) == 2
    assert full["pricing"]["grand_total"] == 3350.0
    assert len(full["oumi_judgement"]["judged_items"]) == 2
    assert len(full["data_notices"]) >= 1

    # Also test running explicitly on rfp2.txt and rfp3.txt
    r2 = client.get("/rfp/full-run", params={"rfp_file": "rfp2.txt"})
    assert r2.status_code == 200
    assert r2.json()["rfp_file"] == "rfp2.txt"

    r3 = client.get("/rfp/full-run", params={"rfp_file": "rfp3.txt"})
    assert r3.status_code == 200
    assert r3.json()["rfp_file"] == "rfp3.txt"


def test_cors_header_no_wildcard_credentials():
    r = client.options(
        "/health",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert r.status_code == 200
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3000"
