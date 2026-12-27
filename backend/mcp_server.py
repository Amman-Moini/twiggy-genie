from contextvars import ContextVar
import inspect
from typing import Any

from backend.domain.cart import add_to_cart as domain_add_to_cart
from backend.domain.cart import view_cart as domain_view_cart
from backend.domain.catalog import get_menu as domain_get_menu
from backend.domain.catalog import search_restaurants as domain_search_restaurants
from backend.domain.orders import cancel_order as domain_cancel_order
from backend.domain.orders import place_order as domain_place_order
from backend.domain.orders import preview_order as domain_preview_order
from backend.domain.orders import track_order as domain_track_order

# Per-request authenticated user injected by FastAPI middleware on /mcp.
# No MCP tool ever accepts user_id -> cross-user data leaks are structurally impossible.
current_mcp_user: ContextVar[dict[str, Any] | None] = ContextVar(
    "current_mcp_user", default=None
)


def _require_user() -> dict[str, Any]:
    user = current_mcp_user.get()
    if not user:
        raise PermissionError("Unauthorized: missing or invalid Bearer token.")
    return user


# Support both MCP Python SDK v2 (MCPServer) and v1 (FastMCP)
try:
    from mcp.server import MCPServer

    _MCP_IS_V2 = True
    mcp = MCPServer(
        "Twiggy Genie",
        instructions=(
            "Twiggy food delivery MCP server. All user diet, allergen, closed-restaurant, "
            "and address guardrails are enforced server-side. Always call preview_order and "
            "obtain explicit user confirmation before calling place_order. For orders over "
            "₹2,000, confirm a second time and pass confirm_high_value=true."
        ),
    )
except ImportError:
    from mcp.server.fastmcp import FastMCP

    _MCP_IS_V2 = False
    mcp = FastMCP(
        "Twiggy Genie",
        stateless_http=True,
        json_response=True,
    )


@mcp.tool()
async def search_restaurants(
    city: str | None = None,
    cuisine: str | None = None,
    query: str | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    veg_only: bool = False,
    jain_only: bool = False,
    only_open: bool = True,
    limit: int = 8,
) -> dict[str, Any]:
    """Search open restaurants and matching safe dishes with Haversine delivery ETA.
    Automatically applies the authenticated user's diet and allergen profile in code.
    """
    user = _require_user()
    return domain_search_restaurants(
        user=user,
        city=city,
        cuisine=cuisine,
        query=query,
        max_price=max_price,
        min_rating=min_rating,
        max_eta_minutes=max_eta_minutes,
        min_spice=min_spice,
        max_spice=max_spice,
        veg_only=veg_only,
        jain_only=jain_only,
        only_open=only_open,
        limit=limit,
    )


@mcp.tool()
async def get_menu(restaurant_id: str, include_unsafe: bool = True) -> dict[str, Any]:
    """Get a restaurant's details and menu with per-dish ETA and safety flags (safe_for_user)."""
    user = _require_user()
    return domain_get_menu(
        user=user,
        restaurant_id=restaurant_id,
        include_unsafe=include_unsafe,
    )


@mcp.tool()
async def add_to_cart(
    dish_id: str,
    quantity: int = 1,
    mode: str = "add",
    replace_cart: bool = False,
) -> dict[str, Any]:
    """Add, update, or remove a dish in the user's cart.
    Hard-blocks closed restaurants, allergen violations, and diet violations in code.
    Use mode='set' with quantity=2 to change quantity, or quantity=0 to remove a dish.
    """
    user = _require_user()
    return domain_add_to_cart(
        user=user,
        dish_id=dish_id,
        quantity=quantity,
        mode=mode,
        replace_cart=replace_cart,
    )


@mcp.tool()
async def view_cart() -> dict[str, Any]:
    """View the authenticated user's current cart, subtotal, ETA, and delivery address."""
    user = _require_user()
    return domain_view_cart(user)


@mcp.tool()
async def preview_order() -> dict[str, Any]:
    """Preview the current cart and mint a single-use, 5-minute confirmation_id bound to
    the exact cart items and the user's saved delivery address. Required before place_order.
    """
    user = _require_user()
    return domain_preview_order(user)


@mcp.tool()
async def place_order(
    confirmation_id: str,
    confirm_high_value: bool = False,
) -> dict[str, Any]:
    """Place an order using a valid, unexpired confirmation_id from preview_order.
    Always delivers to the user's saved profile address (cannot be overridden).
    Orders above ₹2,000 require explicit second confirmation (confirm_high_value=true).
    """
    user = _require_user()
    return domain_place_order(
        user=user,
        confirmation_id=confirmation_id,
        confirm_high_value=confirm_high_value,
    )


@mcp.tool()
async def track_order(order_id: str) -> dict[str, Any]:
    """Track live simulated status (PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED)."""
    user = _require_user()
    return domain_track_order(user=user, order_id=order_id)


@mcp.tool()
async def cancel_order(order_id: str) -> dict[str, Any]:
    """Cancel an order if it has not yet gone OUT_FOR_DELIVERY or DELIVERED."""
    user = _require_user()
    return domain_cancel_order(user=user, order_id=order_id)


def build_mcp_app():
    """Build the stateless Streamable HTTP ASGI app (exposes /mcp) for FastAPI mounting."""
    security = None
    try:
        from mcp.server.transport_security import TransportSecuritySettings

        # Auth is enforced via per-user Bearer tokens; disabling DNS-rebinding host allowlist
        # prevents 421 Misdirected Request behind Vercel's dynamic reverse-proxy hostnames.
        security = TransportSecuritySettings(enable_dns_rebinding_protection=False)
    except Exception:
        security = None

    sig = inspect.signature(mcp.streamable_http_app)
    kwargs: dict[str, Any] = {}
    if _MCP_IS_V2:
        if "stateless_http" in sig.parameters:
            kwargs["stateless_http"] = True
        if "json_response" in sig.parameters:
            kwargs["json_response"] = True
        if "transport_security" in sig.parameters and security is not None:
            kwargs["transport_security"] = security
    else:
        if security is not None and hasattr(mcp, "settings"):
            mcp.settings.transport_security = security

    return mcp.streamable_http_app(**kwargs)
