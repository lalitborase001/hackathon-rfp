from typing import Dict, Any, List

try:
    from oumi import judge as oumi_judge
    OUMI_AVAILABLE = callable(getattr(oumi_judge, "score", None))
except Exception:
    oumi_judge = None
    OUMI_AVAILABLE = False


class OumiJudgeAgent:
    """
    Oumi LLM-as-a-Judge evaluator.
    Falls back transparently to the deterministic technical match score when
    Oumi (or its scoring API) is not installed locally.
    """

    def evaluate_technical_output(self, technical_result: Dict[str, Any]) -> Dict[str, Any]:
        items = technical_result.get("items", []) if isinstance(technical_result, dict) else []
        judged_items: List[Dict[str, Any]] = []

        for item in items:
            rfp_item = item.get("rfp_item", "")
            matches = item.get("top_matches", [])

            if not matches:
                judged_items.append({
                    "rfp_item": rfp_item,
                    "best_sku": None,
                    "judge_score": 0,
                    "reason": "No matching SKU found in catalog.",
                    "oumi_used": False,
                    "evaluation_source": "deterministic_score_fallback",
                })
                continue

            best = matches[0]
            used_oumi = False
            score = best.get("score", 0)
            reason = (
                f"Deterministic fallback based on Technical Agent match score "
                f"({len(best.get('matched_attributes', []))} matched attributes)."
            )

            if OUMI_AVAILABLE and oumi_judge is not None:
                prompt = (
                    "Evaluate the OEM recommendation quality for the RFP item.\n"
                    "Return a score from 0 to 100.\n\n"
                    f"RFP ITEM:\n{rfp_item}\n\n"
                    f"OEM RECOMMENDATION:\n{best}\n"
                )
                try:
                    raw_score = oumi_judge.score(prompt)
                    score = max(0, min(100, float(raw_score)))
                    used_oumi = True
                    reason = "Scored by Oumi judge."
                except Exception:
                    used_oumi = False
                    reason = "Oumi scoring failed; fell back to Technical Agent match score."

            judged_items.append({
                "rfp_item": rfp_item,
                "best_sku": best.get("sku_id"),
                "judge_score": score,
                "reason": reason,
                "oumi_used": used_oumi,
                "evaluation_source": "oumi" if used_oumi else "deterministic_score_fallback",
            })

        return {
            "judged_items": judged_items,
            "oumi_available": OUMI_AVAILABLE,
        }
