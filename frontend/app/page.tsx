"use client";

import { useState } from "react";

const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

interface RFPCandidate {
  file_name: string;
  rfp_id: string;
  title: string;
  due_date: string;
  due_date_iso?: string | null;
  priority_rank: number;
}

interface SalesSummary {
  rfp_id: string;
  title: string;
  due_date: string;
  due_date_iso?: string | null;
  priority_rank?: number | null;
  scope_summary: string;
  llm_used?: boolean;
  analysis_source?: string;
  warning?: string | null;
}

interface SKUMatch {
  sku_id: string;
  score: number;
  match_percentage?: number;
  cores: string;
  area_sqmm: string;
  insulation: string;
  material: string;
  voltage: string;
  matched_attributes?: string[];
  unmatched_attributes?: string[];
}

interface TechnicalItem {
  rfp_item: string;
  top_matches: SKUMatch[];
}

interface TechnicalResult {
  items: TechnicalItem[];
  data_source?: string;
  is_dummy_data?: boolean;
}

interface PricingDetail {
  sku_id: string;
  found: boolean;
  currency?: string;
  quantity?: number;
  base_material_cost?: number;
  testing_cost?: number;
  total_material_cost?: number;
  total_testing_cost?: number;
  total_cost?: number;
  message?: string;
}

interface PricedItem {
  rfp_item: string;
  best_match_sku: string | null;
  match_score: number | null;
  quantity?: number;
  quantity_assumed?: boolean;
  pricing: PricingDetail | null;
}

interface PricingResult {
  priced_items: PricedItem[];
  total_material_cost?: number;
  total_testing_cost?: number;
  grand_total: number;
  currency?: string;
  mixed_currencies?: boolean;
  data_source?: string;
  is_dummy_data?: boolean;
  notes?: string;
}

interface JudgedItem {
  rfp_item: string;
  best_sku?: string | null;
  judge_score: number;
  reason?: string;
  oumi_used?: boolean;
  evaluation_source?: string;
}

interface OumiJudgement {
  judged_items: JudgedItem[];
  oumi_available?: boolean;
}

interface FullRFPResponse {
  status?: string;
  generated_at?: string;
  rfp_file?: string;
  rfp_candidates?: RFPCandidate[];
  sales_summary: SalesSummary;
  technical: TechnicalResult;
  pricing: PricingResult;
  oumi_judgement?: OumiJudgement;
  data_notices?: string[];
}

function formatAmount(amount: number | undefined, currency?: string): string {
  if (amount === undefined || Number.isNaN(amount)) return "-";
  const symbol = currency === "USD" ? "$" : currency === "EUR" ? "€" : "₹";
  return `${symbol}${amount.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
}

export default function Home() {
  const [loading, setLoading] = useState(false);
  const [data, setData] = useState<FullRFPResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedRfp, setSelectedRfp] = useState<string>("");

  const runFullFlow = async (rfpFile?: string) => {
    try {
      setLoading(true);
      setError(null);

      const query = rfpFile
        ? `?rfp_file=${encodeURIComponent(rfpFile)}`
        : "";
      const res = await fetch(`${API_BASE_URL}/rfp/full-run${query}`);

      const contentType = res.headers.get("content-type") || "";
      const isJson = contentType.includes("application/json");
      const payload = isJson ? await res.json() : await res.text();

      if (!res.ok) {
        const detail =
          typeof payload === "object" && payload && "detail" in payload
            ? String((payload as { detail: unknown }).detail)
            : `Request failed with status ${res.status}`;
        throw new Error(detail);
      }

      if (typeof payload !== "object" || payload === null) {
        throw new Error("Backend returned an unexpected non-JSON response.");
      }

      setData(payload as FullRFPResponse);
    } catch (e: unknown) {
      if (e instanceof Error) {
        setError(
          e.message === "Failed to fetch"
            ? `Cannot reach backend API at ${API_BASE_URL}. Make sure FastAPI is running.`
            : e.message
        );
      } else {
        setError("An unexpected error occurred.");
      }
    } finally {
      setLoading(false);
    }
  };

  const candidates = data?.rfp_candidates ?? [];
  const judgedItems = data?.oumi_judgement?.judged_items ?? [];
  const currency = data?.pricing?.currency || "INR";

  return (
    <main className="min-h-screen p-4 sm:p-8 space-y-6 bg-white text-gray-900 max-w-6xl mx-auto">
      {/* HEADER */}
      <header className="flex flex-wrap items-center justify-between gap-4 border-b border-gray-200 pb-4">
        <div>
          <h1 className="text-2xl sm:text-3xl font-bold text-black">
            Asian Paints – RFP Agentic AI (Demo)
          </h1>
          <p className="text-sm sm:text-base text-gray-700 mt-1">
            Sales • Technical • Pricing • Oumi Judge • Orchestrator
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {candidates.length > 0 && (
            <select
              aria-label="Select RFP file"
              value={selectedRfp}
              onChange={(e) => setSelectedRfp(e.target.value)}
              disabled={loading}
              className="px-3 py-2 rounded-md border border-gray-300 bg-white text-sm text-gray-900"
            >
              <option value="">Auto (Most Urgent RFP)</option>
              {candidates.map((c) => (
                <option key={c.file_name} value={c.file_name}>
                  #{c.priority_rank} {c.rfp_id} ({c.due_date})
                </option>
              ))}
            </select>
          )}

          <button
            type="button"
            onClick={() => runFullFlow(selectedRfp || undefined)}
            disabled={loading}
            className="px-4 py-2 rounded-md bg-blue-700 text-white text-sm font-semibold hover:bg-blue-800 disabled:opacity-60 cursor-pointer disabled:cursor-not-allowed"
          >
            {loading ? "Running workflow..." : "Run Full RFP Workflow"}
          </button>
        </div>
      </header>

      {/* ERROR */}
      {error && (
        <div
          role="alert"
          className="p-3 rounded-md bg-red-100 border border-red-300 text-red-900 text-sm font-medium"
        >
          Error: {error}
        </div>
      )}

      {!data && !loading && !error && (
        <p className="text-gray-800 text-base sm:text-lg font-medium">
          Click <strong>“Run Full RFP Workflow”</strong> to analyze the most urgent RFP, match OEM SKUs, evaluate recommendations, and estimate pricing.
        </p>
      )}

      {loading && (
        <div className="p-4 rounded-md bg-blue-50 border border-blue-200 text-blue-900 text-sm">
          Executing Sales, Technical, Oumi Judge, and Pricing agents...
        </div>
      )}

      {data && (
        <section className="space-y-6">
          {/* TRANSPARENCY NOTICES */}
          {(data.data_notices ?? []).length > 0 && (
            <div className="p-3 rounded-md bg-amber-50 border border-amber-300 text-amber-950 text-xs sm:text-sm space-y-1">
              <p className="font-semibold">Data &amp; Mode Notices:</p>
              <ul className="list-disc list-inside space-y-0.5">
                {data.data_notices?.map((notice, idx) => (
                  <li key={idx}>{notice}</li>
                ))}
              </ul>
            </div>
          )}

          {/* SALES SUMMARY */}
          <section className="p-4 bg-gray-100 rounded-lg shadow-sm border border-gray-300">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-xl font-bold text-black">Sales Summary</h2>
              <span
                className={`px-2 py-0.5 rounded text-xs font-semibold ${
                  data.sales_summary?.llm_used
                    ? "bg-green-100 text-green-900 border border-green-300"
                    : "bg-yellow-100 text-yellow-900 border border-yellow-300"
                }`}
              >
                {data.sales_summary?.llm_used
                  ? `LLM: ${data.sales_summary.analysis_source}`
                  : "Local Parser Fallback"}
              </span>
            </div>

            <div className="mt-3 space-y-1 text-sm sm:text-base">
              <p>
                <strong>RFP ID:</strong> {data.sales_summary?.rfp_id}
                {data.rfp_file ? ` (${data.rfp_file})` : ""}
              </p>
              <p>
                <strong>Title:</strong> {data.sales_summary?.title}
              </p>
              <p>
                <strong>Due Date:</strong> {data.sales_summary?.due_date}
                {data.sales_summary?.priority_rank
                  ? ` • Priority #${data.sales_summary.priority_rank}`
                  : ""}
              </p>
              <p className="mt-2">
                <strong>Scope Summary:</strong>
                <br />
                {data.sales_summary?.scope_summary}
              </p>
            </div>
          </section>

          {/* TECHNICAL */}
          <section className="p-4 bg-gray-100 rounded-lg shadow-sm border border-gray-300">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-xl font-bold text-black">Technical – Spec Match</h2>
              {data.technical?.is_dummy_data && (
                <span className="px-2 py-0.5 rounded text-xs font-semibold bg-amber-100 text-amber-900 border border-amber-300">
                  Sample SKU Data
                </span>
              )}
            </div>

            {(data.technical?.items ?? []).length === 0 ? (
              <p className="text-sm mt-2">No technical items found.</p>
            ) : (
              <div className="space-y-4 mt-3">
                {data.technical.items.map((item, idx) => (
                  <div key={idx} className="border border-gray-300 p-3 bg-white rounded">
                    <p className="font-bold mb-2 text-sm sm:text-base">
                      RFP Item: <span className="font-normal">{item.rfp_item}</span>
                    </p>

                    {item.top_matches.length === 0 ? (
                      <p className="text-sm text-gray-700">No SKU matches found.</p>
                    ) : (
                      <div className="overflow-x-auto">
                        <table className="w-full text-sm border border-collapse">
                          <thead className="bg-gray-200">
                            <tr>
                              <th className="border px-2 py-1 text-left">SKU</th>
                              <th className="border px-2 py-1 text-right">Match %</th>
                              <th className="border px-2 py-1 text-left">Cores</th>
                              <th className="border px-2 py-1 text-left">Area</th>
                              <th className="border px-2 py-1 text-left">Insulation</th>
                              <th className="border px-2 py-1 text-left">Material</th>
                              <th className="border px-2 py-1 text-left">Voltage</th>
                            </tr>
                          </thead>
                          <tbody>
                            {item.top_matches.map((m, j) => (
                              <tr key={j}>
                                <td className="border px-2 py-1 font-medium">{m.sku_id}</td>
                                <td className="border px-2 py-1 text-right">
                                  {m.match_percentage ?? m.score}%
                                </td>
                                <td className="border px-2 py-1">{m.cores}</td>
                                <td className="border px-2 py-1">{m.area_sqmm}</td>
                                <td className="border px-2 py-1">{m.insulation}</td>
                                <td className="border px-2 py-1">{m.material}</td>
                                <td className="border px-2 py-1">{m.voltage}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* PRICING */}
          <section className="p-4 bg-gray-100 rounded-lg shadow-sm border border-gray-300">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-xl font-bold text-black">Pricing</h2>
              {data.pricing?.is_dummy_data && (
                <span className="px-2 py-0.5 rounded text-xs font-semibold bg-amber-100 text-amber-900 border border-amber-300">
                  Sample Pricing Data
                </span>
              )}
            </div>

            <div className="overflow-x-auto mt-3 bg-white rounded border border-gray-300">
              <table className="w-full text-sm border-collapse">
                <thead className="bg-gray-200">
                  <tr>
                    <th className="border px-2 py-1 text-left">RFP Item</th>
                    <th className="border px-2 py-1 text-left">Best SKU</th>
                    <th className="border px-2 py-1 text-right">Match %</th>
                    <th className="border px-2 py-1 text-right">Qty</th>
                    <th className="border px-2 py-1 text-right">Material Cost</th>
                    <th className="border px-2 py-1 text-right">Testing Cost</th>
                    <th className="border px-2 py-1 text-right">Total Cost</th>
                  </tr>
                </thead>
                <tbody>
                  {(data.pricing?.priced_items ?? []).map((p, idx) => {
                    const rowCurrency = p.pricing?.currency || currency;
                    return (
                      <tr key={idx}>
                        <td className="border px-2 py-1">{p.rfp_item}</td>
                        <td className="border px-2 py-1">{p.best_match_sku ?? "-"}</td>
                        <td className="border px-2 py-1 text-right">
                          {p.match_score !== null && p.match_score !== undefined
                            ? `${p.match_score}%`
                            : "-"}
                        </td>
                        <td className="border px-2 py-1 text-right">
                          {p.quantity ?? 1}
                          {p.quantity_assumed ? "*" : ""}
                        </td>
                        <td className="border px-2 py-1 text-right">
                          {p.pricing?.found
                            ? formatAmount(p.pricing.total_material_cost, rowCurrency)
                            : "-"}
                        </td>
                        <td className="border px-2 py-1 text-right">
                          {p.pricing?.found
                            ? formatAmount(p.pricing.total_testing_cost, rowCurrency)
                            : "-"}
                        </td>
                        <td className="border px-2 py-1 text-right font-medium">
                          {p.pricing?.found
                            ? formatAmount(p.pricing.total_cost, rowCurrency)
                            : "-"}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {data.pricing?.notes && (
              <p className="text-xs text-gray-700 mt-2">* {data.pricing.notes}</p>
            )}

            <div className="text-right mt-4 space-y-1">
              {data.pricing?.total_material_cost !== undefined && (
                <p className="text-sm text-gray-800">
                  Total Material: {formatAmount(data.pricing.total_material_cost, currency)} • Total Testing:{" "}
                  {formatAmount(data.pricing.total_testing_cost, currency)}
                </p>
              )}
              {data.pricing?.grand_total !== undefined && (
                <p className="text-lg font-bold text-black">
                  Grand Total: {formatAmount(data.pricing.grand_total, currency)}
                </p>
              )}
            </div>
          </section>

          {/* OUMI JUDGE */}
          <section className="p-4 bg-gray-100 rounded-lg shadow-sm border border-gray-300">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-xl font-bold text-black">Oumi Judge Evaluation</h2>
              <span
                className={`px-2 py-0.5 rounded text-xs font-semibold ${
                  data.oumi_judgement?.oumi_available
                    ? "bg-green-100 text-green-900 border border-green-300"
                    : "bg-yellow-100 text-yellow-900 border border-yellow-300"
                }`}
              >
                {data.oumi_judgement?.oumi_available
                  ? "Oumi Active"
                  : "Deterministic Fallback"}
              </span>
            </div>

            {judgedItems.length === 0 ? (
              <p className="text-sm mt-2 text-gray-700">No evaluation results available.</p>
            ) : (
              <div className="space-y-2 mt-3">
                {judgedItems.map((j, i) => (
                  <div
                    key={i}
                    className="p-3 bg-white border border-gray-300 rounded text-sm flex flex-wrap justify-between gap-2"
                  >
                    <div>
                      <p className="font-medium text-gray-900">{j.rfp_item}</p>
                      {j.reason && <p className="text-xs text-gray-600 mt-0.5">{j.reason}</p>}
                    </div>
                    <div className="text-right font-semibold text-gray-900 whitespace-nowrap">
                      {j.best_sku ? `${j.best_sku} • ` : ""}Score: {j.judge_score}/100
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </section>
      )}
    </main>
  );
}
