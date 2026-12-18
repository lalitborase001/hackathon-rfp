import os
import json
import re
from dataclasses import dataclass
from datetime import datetime, date
from pathlib import Path
from typing import List, Optional, Dict, Any

from dotenv import load_dotenv
from groq import Groq

# Load environment variables from project root and backend/.env without overriding OS env vars
_BACKEND_DIR = Path(__file__).resolve().parent.parent
_PROJECT_ROOT = _BACKEND_DIR.parent
load_dotenv(_PROJECT_ROOT / ".env", override=False)
load_dotenv(_BACKEND_DIR / ".env", override=False)

DEFAULT_GROQ_MODEL = "llama-3.3-70b-versatile"

_DATE_FORMATS = (
    "%d-%b-%Y",
    "%d-%B-%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%b %d, %Y",
    "%B %d, %Y",
)


@dataclass
class RFPInfo:
    rfp_id: str
    title: str
    due_date: str
    scope_summary: str
    file_path: str
    due_date_iso: Optional[str] = None
    priority_rank: Optional[int] = None
    llm_used: bool = False
    analysis_source: str = "local_parser_fallback"
    warning: Optional[str] = None


def parse_due_date(raw_date: str) -> Optional[date]:
    """Parse common RFP date formats into a date object, or return None."""
    if not raw_date or raw_date.strip().upper() == "UNKNOWN":
        return None
    cleaned = re.sub(r"\s+", " ", raw_date.strip())
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, fmt).date()
        except ValueError:
            continue
    return None


def _extract_field(text: str, labels: List[str]) -> Optional[str]:
    """Extract a single-line labeled field (e.g., 'Due Date: 31-Dec-2025')."""
    for label in labels:
        pattern = re.compile(rf"^\s*{re.escape(label)}\s*[:\-]\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE)
        match = pattern.search(text)
        if match:
            return match.group(1).strip()
    return None


def _extract_scope_summary(text: str) -> str:
    """Build a concise scope summary from explicit scope/testing sections."""
    lines = text.splitlines()
    scope_lines: List[str] = []
    in_section = False

    for line in lines:
        stripped = line.strip()
        lower = stripped.lower()
        if not in_section:
            if "scope of supply" in lower or "scope of work" in lower:
                in_section = True
            continue
        if stripped == "":
            if scope_lines:
                break
            continue
        if lower.startswith("testing") or lower.startswith("general"):
            break
        scope_lines.append(stripped.lstrip("-• ").strip())

    if scope_lines:
        return "Supply of: " + "; ".join(scope_lines)

    # Fallback: first 3 non-empty lines
    fallback = [ln.strip() for ln in lines if ln.strip()][:3]
    return " ".join(fallback)


class SalesAgent:
    def __init__(self, allow_fallback: bool = True) -> None:
        self.api_key = os.getenv("GROQ_API_KEY", "").strip()
        self.model = os.getenv("GROQ_MODEL", DEFAULT_GROQ_MODEL).strip() or DEFAULT_GROQ_MODEL
        self.allow_fallback = allow_fallback
        self.client: Optional[Groq] = None

        if self.api_key:
            self.client = Groq(api_key=self.api_key)
        elif not self.allow_fallback:
            raise RuntimeError("GROQ_API_KEY is missing in environment or .env")

    def _project_root(self) -> Path:
        # backend/agents/sales_agent.py -> backend/agents -> backend -> project root
        return Path(__file__).resolve().parent.parent.parent

    def _rfp_dir(self) -> Path:
        return self._project_root() / "data" / "rfps"

    def list_available_rfps(self) -> List[str]:
        """
        Return a deterministically sorted list of full paths to .txt RFP files
        under project-root/data/rfps.
        """
        rfp_dir = self._rfp_dir()
        if not rfp_dir.is_dir():
            return []
        return sorted(str(p.resolve()) for p in rfp_dir.glob("*.txt") if p.is_file())

    def resolve_rfp_path(self, file_name: str) -> str:
        """
        Safely resolve an RFP filename located strictly inside data/rfps.
        Rejects path traversal and non-.txt files.
        """
        rfp_dir = self._rfp_dir().resolve()
        if not file_name or "/" in file_name or "\\" in file_name or ".." in file_name:
            raise ValueError("Invalid RFP filename")
        if not file_name.lower().endswith(".txt"):
            raise ValueError("Only .txt RFP files are supported")

        candidate = (rfp_dir / file_name).resolve()
        if candidate.parent != rfp_dir:
            raise ValueError("Invalid RFP path")
        if not candidate.is_file():
            raise FileNotFoundError(f"RFP file not found: {file_name}")
        return str(candidate)

    def _read_rfp_text(self, file_path: str) -> str:
        with open(file_path, "r", encoding="utf-8") as f:
            return f.read()

    def list_rfp_candidates(self) -> List[Dict[str, Any]]:
        """
        Scan all available RFP files, extract deadlines, and return them sorted
        by earliest due date first (prioritization).
        """
        candidates: List[Dict[str, Any]] = []
        for path_str in self.list_available_rfps():
            path = Path(path_str)
            try:
                text = self._read_rfp_text(path_str)
            except OSError:
                continue

            raw_due = _extract_field(text, ["Due Date", "Bid Due Date", "Submission Deadline"]) or "UNKNOWN"
            parsed_due = parse_due_date(raw_due)
            rfp_id = _extract_field(text, ["RFP ID", "Tender ID"]) or path.stem.upper()
            title = _extract_field(text, ["Title", "Subject"]) or path.stem

            candidates.append({
                "file_name": path.name,
                "file_path": path_str,
                "rfp_id": rfp_id,
                "title": title,
                "due_date": raw_due,
                "due_date_iso": parsed_due.isoformat() if parsed_due else None,
                "_sort_key": (0, parsed_due, path.name) if parsed_due else (1, date.max, path.name),
            })

        candidates.sort(key=lambda item: item["_sort_key"])
        result: List[Dict[str, Any]] = []
        for rank, item in enumerate(candidates, start=1):
            clean = {k: v for k, v in item.items() if k != "_sort_key"}
            clean["priority_rank"] = rank
            result.append(clean)
        return result

    def select_most_urgent_rfp(self) -> Optional[Dict[str, Any]]:
        """Return the highest-priority (earliest due date) RFP candidate, or None."""
        candidates = self.list_rfp_candidates()
        return candidates[0] if candidates else None

    def _parse_local_fallback(self, file_path: str, text: str, warning: str) -> RFPInfo:
        path = Path(file_path)
        rfp_id = _extract_field(text, ["RFP ID", "Tender ID"]) or path.stem.upper()
        title = _extract_field(text, ["Title", "Subject"]) or path.stem
        due_date = _extract_field(text, ["Due Date", "Bid Due Date", "Submission Deadline"]) or "UNKNOWN"
        parsed_due = parse_due_date(due_date)
        scope_summary = _extract_scope_summary(text)

        return RFPInfo(
            rfp_id=rfp_id,
            title=title,
            due_date=due_date,
            due_date_iso=parsed_due.isoformat() if parsed_due else None,
            scope_summary=scope_summary,
            file_path=file_path,
            llm_used=False,
            analysis_source="local_parser_fallback",
            warning=warning,
        )

    def summarize_rfp(self, file_path: str) -> RFPInfo:
        """
        Read an RFP file and extract structured metadata via Groq LLM.
        If GROQ_API_KEY is not configured and allow_fallback=True, uses deterministic
        parsing directly from the RFP text and marks llm_used=False.
        """
        text = self._read_rfp_text(file_path)
        if not text.strip():
            raise ValueError(f"RFP file is empty: {Path(file_path).name}")

        if self.client is None:
            return self._parse_local_fallback(
                file_path,
                text,
                warning="GROQ_API_KEY is not configured; extracted fields deterministically from the RFP text file.",
            )

        prompt = f"""
You are an assistant that extracts key information from RFP documents.

Given the following RFP text, extract:
- rfp_id: RFP ID (or create one from context if missing)
- title: Title of the RFP
- due_date: Bid submission due date (as written in the document)
- scope_summary: A short 2-4 line scope summary

Return the result as STRICT JSON with the following keys:
rfp_id, title, due_date, scope_summary

RFP TEXT:
{text}
        """.strip()

        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {
                    "role": "system",
                    "content": "You extract structured data from RFPs and always respond with a single valid JSON object.",
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.1,
            response_format={"type": "json_object"},
        )

        content = (response.choices[0].message.content or "").strip()
        if not content:
            raise RuntimeError("Groq LLM returned an empty response")

        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", content, re.DOTALL)
            if not match:
                raise RuntimeError("Could not parse JSON from Groq LLM response")
            data = json.loads(match.group(0))

        if not isinstance(data, dict):
            raise RuntimeError("Groq LLM returned non-object JSON payload")

        rfp_id = str(data.get("rfp_id") or "UNKNOWN").strip()
        title = str(data.get("title") or "UNKNOWN").strip()
        due_date = str(data.get("due_date") or "UNKNOWN").strip()
        scope_summary = str(data.get("scope_summary") or "").strip()
        parsed_due = parse_due_date(due_date)

        return RFPInfo(
            rfp_id=rfp_id,
            title=title,
            due_date=due_date,
            due_date_iso=parsed_due.isoformat() if parsed_due else None,
            scope_summary=scope_summary,
            file_path=file_path,
            llm_used=True,
            analysis_source=f"groq:{self.model}",
            warning=None,
        )
