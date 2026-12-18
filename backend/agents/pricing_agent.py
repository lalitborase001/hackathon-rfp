import csv
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple


@dataclass
class PricingRow:
    sku_id: str
    base_material_cost: float
    testing_cost: float
    currency: str
    discount_pct: Optional[float] = None
    tax_pct: Optional[float] = None
    extra_fields: Dict[str, str] = field(default_factory=dict)


def _extract_explicit_quantity(rfp_item: str) -> Tuple[float, bool]:
    """
    Extract an explicit quantity if written in the RFP line (e.g. 'qty: 10', '5 units', '100m').
    Returns (quantity, quantity_assumed). Never invents a quantity.
    """
    patterns = (
        r"\bqty\s*[:=]?\s*(\d+(?:\.\d+)?)\b",
        r"\bquantity\s*[:=]?\s*(\d+(?:\.\d+)?)\b",
        r"\b(\d+(?:\.\d+)?)\s*(?:units?|nos\.?|pcs?|meters?|metres?|drums?)\b",
    )
    for pattern in patterns:
        match = re.search(pattern, rfp_item, re.IGNORECASE)
        if match:
            qty = float(match.group(1))
            if qty > 0:
                return qty, False
    return 1.0, True


class PricingAgent:
    """
    Pricing Agent:
    - Loads sample pricing from data/pricing/pricing.csv
    - Dynamically honors optional discount_pct / tax_pct columns when present in the CSV
    - Computes material cost, testing cost, and total pricing strictly from CSV data
    """

    KNOWN_COLUMNS = {"sku_id", "base_material_cost", "testing_cost", "currency", "discount_pct", "tax_pct"}

    def __init__(self) -> None:
        self.pricing_file: Path = self._project_root() / "data" / "pricing" / "pricing.csv"
        self.pricing: Dict[str, PricingRow] = self._load_pricing()

    def _project_root(self) -> Path:
        return Path(__file__).resolve().parent.parent.parent

    def _parse_optional_pct(self, raw: str) -> Optional[float]:
        if raw == "":
            return None
        val = float(raw)
        if val < 0 or val > 100:
            raise ValueError(f"Percentage out of range [0, 100]: {val}")
        return val

    def _load_pricing(self) -> Dict[str, PricingRow]:
        if not self.pricing_file.is_file():
            return {}

        pricing: Dict[str, PricingRow] = {}
        with open(self.pricing_file, "r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                try:
                    clean_row = {
                        (k or "").strip(): (v or "").strip()
                        for k, v in row.items()
                        if k is not None
                    }
                    sku_id = clean_row.get("sku_id", "")
                    if not sku_id:
                        continue

                    base_material_cost = float(clean_row["base_material_cost"])
                    testing_cost = float(clean_row["testing_cost"])
                    if base_material_cost < 0 or testing_cost < 0:
                        continue

                    currency = (clean_row.get("currency") or "INR").upper()
                    discount_pct = self._parse_optional_pct(clean_row.get("discount_pct", ""))
                    tax_pct = self._parse_optional_pct(clean_row.get("tax_pct", ""))
                    extra = {
                        k: v
                        for k, v in clean_row.items()
                        if k not in self.KNOWN_COLUMNS and v != ""
                    }

                    pricing[sku_id] = PricingRow(
                        sku_id=sku_id,
                        base_material_cost=base_material_cost,
                        testing_cost=testing_cost,
                        currency=currency,
                        discount_pct=discount_pct,
                        tax_pct=tax_pct,
                        extra_fields=extra,
                    )
                except (KeyError, ValueError, TypeError):
                    continue
        return pricing

    def price_item(self, sku_id: str, quantity: float = 1.0) -> Dict[str, Any]:
        """Compute price for a single SKU and positive quantity."""
        if quantity <= 0:
            raise ValueError("Quantity must be greater than 0")

        if sku_id not in self.pricing:
            return {
                "sku_id": sku_id,
                "found": False,
                "message": "No pricing available in pricing.csv",
            }

        row = self.pricing[sku_id]
        total_material = round(row.base_material_cost * quantity, 2)
        total_testing = round(row.testing_cost * quantity, 2)
        subtotal = round(total_material + total_testing, 2)

        result: Dict[str, Any] = {
            "sku_id": row.sku_id,
            "currency": row.currency,
            "quantity": quantity,
            "base_material_cost": row.base_material_cost,
            "testing_cost": row.testing_cost,
            "total_material_cost": total_material,
            "total_testing_cost": total_testing,
            "subtotal": subtotal,
            "total_cost": subtotal,
            "found": True,
        }

        adjusted = subtotal
        if row.discount_pct is not None:
            discount_amount = round(adjusted * (row.discount_pct / 100.0), 2)
            adjusted = round(adjusted - discount_amount, 2)
            result["discount_pct"] = row.discount_pct
            result["discount_amount"] = discount_amount

        if row.tax_pct is not None:
            tax_amount = round(adjusted * (row.tax_pct / 100.0), 2)
            adjusted = round(adjusted + tax_amount, 2)
            result["tax_pct"] = row.tax_pct
            result["tax_amount"] = tax_amount

        result["total_cost"] = adjusted
        if row.extra_fields:
            result["extra_fields"] = row.extra_fields
        return result

    def price_from_technical_result(self, technical_result: Dict[str, Any]) -> Dict[str, Any]:
        items = technical_result.get("items", []) if isinstance(technical_result, dict) else []
        priced_items: List[Dict[str, Any]] = []
        grand_total = 0.0
        total_material_cost = 0.0
        total_testing_cost = 0.0
        currencies_seen = set()

        for item in items:
            rfp_item = item.get("rfp_item", "")
            top_matches = item.get("top_matches", [])
            quantity, quantity_assumed = _extract_explicit_quantity(rfp_item)

            if not top_matches:
                priced_items.append({
                    "rfp_item": rfp_item,
                    "best_match_sku": None,
                    "match_score": None,
                    "quantity": quantity,
                    "quantity_assumed": quantity_assumed,
                    "pricing": None,
                })
                continue

            best = top_matches[0]
            sku_id = best.get("sku_id", "")
            pricing_info = self.price_item(sku_id, quantity=quantity)

            if pricing_info.get("found"):
                grand_total += pricing_info["total_cost"]
                total_material_cost += pricing_info["total_material_cost"]
                total_testing_cost += pricing_info["total_testing_cost"]
                currencies_seen.add(pricing_info["currency"])

            priced_items.append({
                "rfp_item": rfp_item,
                "best_match_sku": sku_id,
                "match_score": best.get("score"),
                "quantity": quantity,
                "quantity_assumed": quantity_assumed,
                "pricing": pricing_info,
            })

        currency = next(iter(currencies_seen)) if len(currencies_seen) == 1 else "INR"
        return {
            "priced_items": priced_items,
            "total_material_cost": round(total_material_cost, 2),
            "total_testing_cost": round(total_testing_cost, 2),
            "grand_total": round(grand_total, 2),
            "currency": currency,
            "mixed_currencies": len(currencies_seen) > 1,
            "data_source": "data/pricing/pricing.csv",
            "is_dummy_data": True,
            "notes": (
                "Pricing uses sample CSV rates (dummy data). "
                "When quantities are not specified in an RFP line item, 1 unit is assumed."
            ),
        }
