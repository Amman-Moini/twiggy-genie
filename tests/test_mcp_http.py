import httpx
from fastapi.testclient import TestClient

from backend.main import app


def _mcp_headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }


def test_eval_token_and_mcp_endpoint():
    with TestClient(app) as client:
        # 1. Health check
        r = client.get("/api/health")
        assert r.status_code == 200 and r.json()["status"] == "ok"

        # 2. /mcp rejects unauthenticated requests with 401
        unauth = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert unauth.status_code == 401

        # 3. Mint an isolated eval token
        tok_res = client.post(
            "/api/eval/token",
            json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 300},
        )
        assert tok_res.status_code == 200
        token = tok_res.json()["token"]
        assert token.startswith("twg_")

        # 4. MCP initialize + tools/list
        init_res = client.post(
            "/mcp",
            headers=_mcp_headers(token),
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "pytest", "version": "1.0"},
                },
            },
        )
        assert init_res.status_code == 200, init_res.text

        list_res = client.post(
            "/mcp",
            headers=_mcp_headers(token),
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        )
        assert list_res.status_code == 200, list_res.text
        tool_names = {t["name"] for t in list_res.json()["result"]["tools"]}
        expected = {
            "search_restaurants",
            "get_menu",
            "add_to_cart",
            "view_cart",
            "preview_order",
            "place_order",
            "track_order",
            "cancel_order",
        }
        assert expected.issubset(tool_names), f"Missing tools: {expected - tool_names}"

        # 5. Live MCP tool call: allergen trap (D0010 has peanut) must be blocked in code
        call_res = client.post(
            "/mcp",
            headers=_mcp_headers(token),
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "add_to_cart", "arguments": {"dish_id": "D0010", "quantity": 1}},
            },
        )
        assert call_res.status_code == 200, call_res.text
        body_text = str(call_res.json())
        assert "GUARDRAIL_BLOCKED" in body_text and "peanut" in body_text.lower()
