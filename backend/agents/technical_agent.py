import csv
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple


# Scoring weights sum to 100 so match scores represent true percentages (0-100%).
SCORE_WEIGHTS = {
    "cores": 25,
    "area_sqmm": 25,
    "insulation": 20,
    "material": 20,
    "voltage": 10,
}


@dataclass
class SKU:
    sku_id: str
    cores: str
    area_sqmm: str
    insulation: str
    material: str
    voltage: str
    extra_attributes: Dict[str, str] = field(default_factory=dict)


def _normalize_number(value: str) -> Optional[float]:
    try:
        return float(value.strip())
    except (ValueError, AttributeError):
        return None


def _normalize_voltage_kv(raw: str) -> Optional[float]:
    """Normalize voltage strings such as '1kV', '1.1 kV', or '1100V' to kilovolts."""
    if not raw:
        return None
    match = re.search(r"(\d+(?:\.\d+)?)\s*(kv|v)\b", raw.strip().lower())
    if not match:
        return None
    num = float(match.group(1))
    unit = match.group(2)
    return num if unit == "kv" else num / 1000.0


def _extract_spec_attributes(spec_line: str) -> Dict[str, Any]:
    """Parse structured cable attributes from a free-text RFP scope line."""
    lower = spec_line.lower()

    cores_match = re.search(r"\b(\d+)\s*[- ]?\s*cores?\b", lower)
    area_match = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:sq\.?\s*mm|sqmm|mm2|mm²)\b", lower)
    voltage_match = re.search(r"\b(\d+(?:\.\d+)?\s*k?v)\b", lower)

    return {
        "cores": cores_match.group(1) if cores_match else None,
        "area_sqmm": _normalize_number(area_match.group(1)) if area_match else None,
        "voltage_kv": _normalize_voltage_kv(voltage_match.group(1)) if voltage_match else None,
        "raw_lower": lower,
    }


class TechnicalAgent:
    """
    Technical Agent:
    - Reads SKU data from data/sku/sku.csv (preserving any additional columns)
    - Extracts 'Scope of Supply' / 'Scope of Work' lines from RFP text
    - Matches each line to OEM SKUs using exact token/unit-aware scoring (0-100%)
    """

    KNOWN_COLUMNS = {"sku_id", "cores", "area_sqmm", "insulation", "material", "voltage"}

    def __init__(self) -> None:
        self.sku_file: Path = self._project_root() / "data" / "sku" / "sku.csv"
        self.skus: List[SKU] = self._load_skus()

    def _project_root(self) -> Path:
        # backend/agents/technical_agent.py -> backend/agents -> backend -> project root
        return Path(__file__).resolve().parent.parent.parent

    def _load_skus(self) -> List[SKU]:
        if not self.sku_file.is_file():
            return []

        skus: List[SKU] = []
        with open(self.sku_file, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                clean_row = {
                    (k or "").strip(): (v or "").strip()
                    for k, v in row.items()
                    if k is not None
                }
                sku_id = clean_row.get("sku_id", "")
                if not sku_id:
                    continue

                extra = {
                    k: v
                    for k, v in clean_row.items()
                    if k not in self.KNOWN_COLUMNS and v != ""
                }
                skus.append(
                    SKU(
                        sku_id=sku_id,
                        cores=clean_row.get("cores", ""),
                        area_sqmm=clean_row.get("area_sqmm", ""),
                        insulation=clean_row.get("insulation", ""),
                        material=clean_row.get("material", ""),
                        voltage=clean_row.get("voltage", ""),
                        extra_attributes=extra,
                    )
                )
        return skus

    def _extract_scope_items(self, rfp_text: str) -> List[str]:
        """
        Extract specification lines:
        1) Prefer lines under 'Scope of Supply' / 'Scope of Work'.
        2) Fallback to any line that looks like a cable specification.
        """
        lines = rfp_text.splitlines()
        items: List[str] = []
        in_scope = False

        for line in lines:
            stripped = line.strip()
            lower = stripped.lower()

            if not in_scope:
                if "scope of supply" in lower or "scope of work" in lower:
                    in_scope = True
                continue

            if stripped == "":
                if items:
                    break
                continue
            if lower.startswith("testing") or lower.startswith("general"):
                break

            if stripped.startswith(("-", "•", "*")):
                stripped = stripped.lstrip("-•* ").strip()

            if stripped:
                items.append(stripped)

        if not items:
            for line in lines:
                stripped = line.strip()
                lower = stripped.lower()
                if lower.startswith(("title:", "rfp id:", "due date:")):
                    continue
                if (
                    ("core" in lower and ("sqmm" in lower or "sq mm" in lower or "mm2" in lower))
                    or "cable" in lower
                ):
                    if stripped.startswith(("-", "•", "*")):
                        stripped = stripped.lstrip("-•* ").strip()
                    if stripped:
                        items.append(stripped)

        return items

    def _score_match(self, spec_line: str, sku: SKU) -> Tuple[int, List[str], List[str]]:
        """
        Unit- and boundary-aware attribute matching against a SKU.
        Returns (score_percent, matched_attributes, unmatched_attributes).
        """
        parsed = _extract_spec_attributes(spec_line)
        lower = parsed["raw_lower"]

        score = 0
        matched: List[str] = []
        unmatched: List[str] = []

        # 1) Cores (exact integer match)
        sku_cores = _normalize_number(sku.cores)
        spec_cores = _normalize_number(parsed["cores"]) if parsed["cores"] is not None else None
        if sku_cores is not None and spec_cores is not None and sku_cores == spec_cores:
            score += SCORE_WEIGHTS["cores"]
            matched.append("cores")
        else:
            unmatched.append("cores")

        # 2) Cross-section area in sqmm (numeric equality, avoids '1' matching '1.5' or '2' matching '2.5')
        sku_area = _normalize_number(sku.area_sqmm)
        spec_area = parsed["area_sqmm"]
        if sku_area is not None and spec_area is not None and abs(sku_area - spec_area) < 1e-6:
            score += SCORE_WEIGHTS["area_sqmm"]
            matched.append("area_sqmm")
        else:
            unmatched.append("area_sqmm")

        # 3) Insulation (word-boundary case-insensitive match)
        if sku.insulation and re.search(rf"\b{re.escape(sku.insulation.lower())}\b", lower):
            score += SCORE_WEIGHTS["insulation"]
            matched.append("insulation")
        else:
            unmatched.append("insulation")

        # 4) Conductor material (word-boundary case-insensitive match)
        if sku.material and re.search(rf"\b{re.escape(sku.material.lower())}\b", lower):
            score += SCORE_WEIGHTS["material"]
            matched.append("material")
        else:
            unmatched.append("material")

        # 5) Voltage rating (normalized to kV)
        sku_voltage_kv = _normalize_voltage_kv(sku.voltage)
        spec_voltage_kv = parsed["voltage_kv"]
        if sku_voltage_kv is not None and spec_voltage_kv is not None and abs(sku_voltage_kv - spec_voltage_kv) < 1e-6:
            score += SCORE_WEIGHTS["voltage"]
            matched.append("voltage")
        else:
            unmatched.append("voltage")

        return score, matched, unmatched

    def match_specs(self, rfp_text: str) -> Dict[str, Any]:
        items = self._extract_scope_items(rfp_text)
        results: List[Dict[str, Any]] = []

        for item in items:
            scored: List[Dict[str, Any]] = []
            for sku in self.skus:
                score, matched, unmatched = self._score_match(item, sku)
                if score > 0:
                    entry: Dict[str, Any] = {
                        "sku_id": sku.sku_id,
                        "score": score,
                        "match_percentage": score,
                        "cores": sku.cores,
                        "area_sqmm": sku.area_sqmm,
                        "insulation": sku.insulation,
                        "material": sku.material,
                        "voltage": sku.voltage,
                        "matched_attributes": matched,
                        "unmatched_attributes": unmatched,
                    }
                    if sku.extra_attributes:
                        entry["extra_attributes"] = sku.extra_attributes
                    scored.append(entry)

            scored = sorted(scored, key=lambda x: (-x["score"], x["sku_id"]))[:3]

            results.append(
                {
                    "rfp_item": item,
                    "top_matches": scored,
                }
            )

        return {
            "items": results,
            "data_source": "data/sku/sku.csv",
            "is_dummy_data": True,
            "scoring_weights": SCORE_WEIGHTS,
            "sku_catalog_size": len(self.skus),
        }
