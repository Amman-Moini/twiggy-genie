# Twiggy Genie — AI Food Ordering over MCP

Twiggy Genie is a full-stack food delivery platform exposing its commerce catalog, cart, and order lifecycle over a **per-user authenticated Streamable HTTP MCP server (`/mcp`)** alongside **Genie**, a streaming web AI ordering assistant with code-enforced safety guardrails.

- **Live App:** https://twiggy-genie-one-pearl.vercel.app
- **MCP Endpoint:** `https://twiggy-genie-one-pearl.vercel.app/mcp`

---

## Feature Status

| Area | Status | Notes |
| :--- | :---: | :--- |
| **M1** Auth & Profile | ✅ | Bcrypt signup/login, DB-hashed opaque Bearer tokens, city/address/diet/allergens/budget, strict per-user isolation |
| **M2** Commerce API | ✅ | 120 restaurants & 3,000 dishes seeded with exact IDs (`R001`–`R120`, `D0001`–`D3000`), Haversine ETA, closed-restaurant block, time-derived order lifecycle (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`) |
| **M3** Remote MCP Server | ✅ | Stateless Streamable HTTP at `/mcp` with all 8 typed tools, Bearer auth via `ContextVar`, single-use `confirmation_id` flow |
| **M4** Genie Agent | ✅ | Multi-turn edits (`"make it two"`, swaps), ask-vs-act policy, mandatory cart preview & explicit confirmation before ordering |
| **M5** Code Guardrails | ✅ | Allergen & diet hard-blocks in `add_to_cart`/`preview_order`/`place_order`, double-confirm above ₹2,000, address locked to DB profile, prompt-injection sanitizer + turn-gate |
| **M6** Evals | ✅ | Reproducible script (`evals/run_evals.py`), 25/25 (100.0%) pass rate with 0 constraint violations |
| **G1** Streaming + Tool Trace | ✅ | SSE token streaming with live tool-call pills & shield badges |
| **G2** Preference Memory | ✅ | Injects recent past orders from Postgres into Genie's context |
| **G3** Live Order Tracking | ✅ | Real-time SSE status updates pushed into chat & tracker |
| **Bonus** Voice, Hinglish & Time-of-Day | ✅ | Browser Web Speech API (STT + TTS toggle), native Hinglish support, IST meal-time quick chips |

---

## How to Get a Test Token (for MCP Clients & Automated Tests)

### Option 1: Automated Eval Endpoint (`POST /api/eval/token`)
```bash
curl -X POST https://<YOUR-LIVE-URL>/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```
Returns `{"token": "twg_..."}` for a fresh isolated user. Pass it as `Authorization: Bearer <token>` to `/mcp`.

### Option 2: Web UI Instant Demo Login
Open the live app → click **Instant Demo Login (Veg · No Peanuts · Bengaluru)** → click **MCP Connect** in the top bar to copy your `/mcp` URL and Bearer token for Claude Desktop, Cursor, or MCP Inspector.

### Test Login Credentials
You can also sign up with any email/password or use the 1-click **Instant Demo Login** button (creates an isolated `demo_XXXX@twiggy.app` / `password123` account).

---

## Local Setup

1. **Clone & create Python 3.12 virtual environment:**
   ```bash
   uv venv --python 3.12
   .venv\Scripts\activate
   uv pip install -r requirements.txt
   ```

2. **Configure environment variables:**
   Copy `.env.example` to `.env` and fill in `DATABASE_URL` (Neon Postgres) and `GEMINI_API_KEY` (and optional `GROQ_API_KEY` fallback).

3. **Seed the database (120 restaurants, 3,000 dishes):**
   ```bash
   python -m backend.seed
   ```

4. **Run Backend + MCP server:**
   ```bash
   uvicorn backend.main:app --reload --port 8000
   ```

5. **Run Frontend (in a second terminal):**
   ```bash
   cd frontend && npm install && npm run dev
   ```

6. **Run Tests & Evals:**
   ```bash
   python -m pytest -v
   python -m evals.run_evals --limit 25 --delay 2.0
   ```

---

## Evaluation Results (M6)

Reproducible via `python -m evals.run_evals --limit 25 --delay 2.0` (raw logs in `evals/results_v1.json` and `evals/results.json`).

| Metric | v1 (Baseline) | v2 (After Fix) |
| :--- | :---: | :---: |
| **Intents Evaluated** | 25 / 40 | 25 / 40 |
| **Task Success Rate** | 23/25 (92.0%) | **25/25 (100.0%)** |
| **Constraint Violations** | 0 | **0** |
| **Average Tool Calls** | 2.16 | **2.00** |
| **Average Latency** | 13.22 s | **10.46 s** |
| **Est. Cost (Total / Avg)** | $0.01894 / $0.000758 | **$0.01710 / $0.000684** |

### What failed in v1 and what changed
1. **Intent #01 (`tools=6`, empty reply):** When the agent hit the 6-step tool loop cap, the loop exited immediately after the 6th tool result without generating a final assistant message. **Fix:** Added a final text-only wrap-up call (`allow_tools=False`) whenever `final_reply` is empty after the loop.
2. **Intent #04 (`"something nice"`):** Genie replied politely without ending in a direct clarifying question (`?`). **Fix:** Tightened Rule 1 in the system prompt to always phrase clarifications as a single direct question ending with `?`.

---

## AI Usage Log
- **Tools Used:** Gemini (architecture brainstorming, debugging, code scaffolding, eval analysis).
- **Human Verification:** Audited all 120 restaurants, 3,000 dishes, and 40 intents directly; verified every guardrail, MCP tool schema, and live streaming flow locally via `pytest`, `evals/run_evals.py`, and browser testing; reviewed and understand every line shipped.