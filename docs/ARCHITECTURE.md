# Architecture

## System Flow

```text
Vercel / Next.js Frontend
        │
        ▼
FastAPI Backend (Main Agent Orchestrator)
  ├── Sales Agent      ──► Groq LLM (or local parser fallback if GROQ_API_KEY is unset)
  ├── Technical Agent  ──► data/sku/sku.csv (sample OEM SKU catalog)
  ├── Oumi Judge Agent ──► Oumi judge (or deterministic fallback if unavailable)
  └── Pricing Agent    ──► data/pricing/pricing.csv (sample pricing table)
        ▲
        │
Kestra Workflows (docker-compose) ──► HTTP calls to FastAPI + GO/NO-GO decisioning
```

## Tooling

- **Cline**: Development automation workflow
- **CodeRabbit**: PR reviews and code quality feedback
- **Groq LLM**: Fast LLM inference for RFP summarization & Kestra AI Agent decisioning
- **Oumi**: Optional LLM-as-a-Judge evaluation (graceful fallback when omitted)
- **Kestra**: Workflow orchestration & execution logging
- **Vercel**: Frontend deployment
