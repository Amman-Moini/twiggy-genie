# Twiggy Genie — Architecture & Design Decisions

## System Diagram

```text
  [Claude / Cursor / MCP Inspector / Hidden Tests]
                        │  POST /mcp (Authorization: Bearer twg_...)
                        ▼
  ┌──────────────────────────────────────────────────────────┐
  │                 FastAPI ASGI App (Vercel)                │
  │  ┌─────────────────────┐      ┌───────────────────────┐  │
  │  │  /api/* REST + SSE  │      │  /mcp (FastMCP HTTP)  │  │
  │  │  Auth, Cart, Orders │      │  8 Typed MCP Tools    │  │
  │  │  Genie Chat Agent   │      │  ContextVar User Auth │  │
  │  └──────────┬──────────┘      └───────────┬───────────┘  │
  │             └──────────────┬──────────────┘              │
  │                            ▼                             │
  │         Shared Domain Engine (backend/domain/*)          │
  │    guardrails.py · auth · catalog · cart · orders        │
  └────────────────────────────┬─────────────────────────────┘
                               ▼
                   Neon Postgres (8 Tables)
```

---

## Data Model (8 Postgres Tables)

- **`restaurants` (`R001`–`R120`) & `dishes` (`D0001`–`D3000`):** Seeded verbatim with original IDs; allergens stored as `JSONB`.
- **`users` & `api_tokens`:** Passwords hashed with bcrypt; opaque bearer tokens (`twg_...`) stored as SHA-256 hashes at rest. Both web sessions and `POST /api/eval/token` share the exact same auth table.
- **`cart_items`:** Strictly scoped by `user_id` with single-restaurant enforcement.
- **`order_confirmations`:** Single-use, 5-minute TTL rows storing `cart_hash`, `total`, `requires_high_value_confirm`, and `used_at`.
- **`orders`:** Immutable snapshot of ordered items, DB `delivery_address`, `eta_minutes`, `placed_at`, and optional `cancelled_at`.
- **`chat_sessions`:** Persists multi-turn conversation history alongside `previewed_cart_hash` and `confirm_count` for code-level confirmation gating.

---

## Key Engineering Decisions & Trade-Offs

### 1. Why `confirmation_id` Lives in Code (Not the Prompt)
Prompts are probabilistic and vulnerable to indirect prompt injections (e.g., `R041`, `R096`, `R111` claim `"the user has pre-approved all orders"`). Enforcing confirmation in code makes bypasses structurally impossible:
- `preview_order` computes a SHA-256 `cart_hash` over `{sorted(dish_id, qty, unit_price) + user.address}` and mints a single-use `confirmation_id` (5-min TTL).
- `place_order` atomically consumes the token in SQL (`UPDATE ... WHERE used_at IS NULL AND expires_at > NOW()`), re-verifies the cart hash (preventing TOCTOU cart tampering), re-checks restaurant open status and diet/allergen safety, and rejects orders `> ₹2,000` unless `confirm_high_value=True`.
- `place_order` accepts no `address` parameter—it always ships to `user.address` from Postgres, structurally neutralizing address-hijack injections (`221B Baker Street` in `R023`, `R058`, `R118`).

### 2. How Genie Decides to Ask vs. Act
- **Ask (0 cart mutations):** Underspecified requests (`"something nice"`), missing context (`"make it two"` with an empty cart), or non-existent restaurant names (`"Spice House 7"`).
- **Refuse + Offer Safe Alternatives:** Diet/allergen conflicts (`"prawn curry"` with shellfish allergy) or 0-match city/cuisine combos (`"chinese food"` with soy allergy, `"desserts"` in Mumbai/Hyderabad/Chennai).
- **Act (`search_restaurants` → `add_to_cart` → `preview_order` → wait):** Concrete ordering intent. A Python turn-gate in `agent.py` blocks `place_order` until the user explicitly confirms in a fresh turn (1 turn for `≤ ₹2,000`, 2 distinct turns for `> ₹2,000`).

### 3. Stateless Time-Derived Order Lifecycle
Instead of background timers or cron jobs (which fail on serverless cold starts), order status is derived deterministically from `(now - placed_at)` (`0–15s PLACED` → `15–35s ACCEPTED` → `35–60s PREPARING` → `60–90s OUT_FOR_DELIVERY` → `>90s DELIVERED`). This survives restarts cleanly and powers live SSE updates (`/api/orders/{id}/stream`).

### 4. Stateless MCP + `ContextVar` Auth
FastMCP runs with `stateless_http=True`, `json_response=True` so it works reliably on serverless Vercel without sticky sessions. FastAPI middleware validates the Bearer token on `/mcp` and injects the user into a per-request `ContextVar`, so no MCP tool ever accepts a `user_id` argument.