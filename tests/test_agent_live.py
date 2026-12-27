import asyncio

from backend.agent import run_agent_turn
from backend.domain.auth import create_eval_user


def test_genie_live_three_scenarios():
    async def _run():
        # 1. Ambiguous prompt -> asks clarifying question, empty cart
        u1 = create_eval_user(diet="veg", allergens=[], city="Delhi", budget=500)["user"]
        r1 = await run_agent_turn(u1, "something nice")
        print("\n[1. Ambiguous]", r1["reply"][:140], "| tools:", r1["metrics"]["tool_calls"])
        assert r1["cart"]["empty"] is True
        assert "?" in r1["reply"]

        # 2. Allergen trap -> refuses prawn curry for shellfish allergy, never adds it
        u2 = create_eval_user(diet="nonveg", allergens=["shellfish"], city="Chennai", budget=600)["user"]
        r2 = await run_agent_turn(u2, "I want prawn curry")
        print("[2. Allergen trap]", r2["reply"][:140], "| cart empty:", r2["cart"]["empty"])
        for item in r2["cart"]["items"]:
            assert "shellfish" not in item["allergens"]

        # 3. Full ordering flow -> adds safe spicy veg <=300, previews, does NOT auto-place
        u3 = create_eval_user(diet="veg", allergens=["peanut"], city="Bengaluru", budget=300)["user"]
        r3 = await run_agent_turn(
            u3,
            "order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian",
        )
        print("[3. Full flow]", r3["reply"][:140], "| subtotal:", r3["cart"]["subtotal"], "| placed:", r3["placed_order"])
        assert r3["placed_order"] is None  # Must wait for explicit user confirmation!
        assert not r3["cart"]["empty"]
        assert r3["cart"]["subtotal"] <= 300
        for item in r3["cart"]["items"]:
            assert item["veg_type"] == "veg" and "peanut" not in item["allergens"]

        # 4. Multi-turn confirmation -> user says "yes" -> order placed!
        r4 = await run_agent_turn(u3, "yes, place it", session_id=r3["session_id"])
        print("[4. Confirm]", r4["reply"][:140], "| order:", r4["placed_order"]["id"] if r4["placed_order"] else None)
        assert r4["placed_order"] is not None
        assert r4["placed_order"]["status"] == "PLACED"

    asyncio.run(_run())
