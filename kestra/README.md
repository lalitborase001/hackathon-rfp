# Kestra Local Setup

1. Start Kestra from the repository root:
   ```bash
   docker compose -f kestra/docker-compose.yml up -d
   ```

2. Open the Kestra UI:
   http://localhost:8080

3. (Optional, for `rfp_summarize_and_decide.yml`) Add your Groq API key as a Kestra secret:
   - Key name: `GROQ_API_KEY`
   - Kestra connects to Groq via its OpenAI-compatible endpoint (`https://api.groq.com/openai/v1`).

4. Create/import the flows from `kestra/flows/`:
   - `rfp_kestra_orchestration.yml` — Calls `/rfp/full-run`, logs metrics, and evaluates GO/NO-GO budget logic.
   - `rfp_summarize_and_decide.yml` — Calls `/rfp/full-run` and runs an AI Agent (Groq) to summarize and decide GO/NO-GO.
   - `sales_agent.yaml`, `technical_agent.yaml`, `pricing_agent.yaml`, `main_agent.yaml` — Individual agent flows.
   - `hello_world.yaml` — Basic connectivity/smoke test flow.

5. Ensure the FastAPI backend is running locally on port `8000`:
   ```bash
   uvicorn main:app --host 0.0.0.0 --port 8000 --reload
   ```
   Use `http://host.docker.internal:8000` as `backend_url` (default).

6. Execute the flow in Kestra UI and inspect outputs/decisions in the Execution Logs tab.

> Note: `kestra/docker-compose.yml` uses `repository.type: memory` for lightweight local demos, so flows and execution logs reset when the container restarts.
