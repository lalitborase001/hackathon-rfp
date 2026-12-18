import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from agents.sales_agent import SalesAgent  # noqa: E402


def test_list_available_rfps() -> None:
    sales_agent = SalesAgent()
    available_rfps = sales_agent.list_available_rfps()
    assert len(available_rfps) >= 1
    assert all(p.endswith(".txt") for p in available_rfps)


def test_summarize_rfp() -> None:
    sales_agent = SalesAgent()
    rfp_path = sales_agent.resolve_rfp_path("rfp1.txt")
    rfp_info = sales_agent.summarize_rfp(rfp_path)
    assert rfp_info.rfp_id == "2025-001"
    assert rfp_info.title
    assert rfp_info.due_date
    assert rfp_info.scope_summary


if __name__ == "__main__":
    test_list_available_rfps()
    test_summarize_rfp()
    print("SalesAgent checks passed.")
