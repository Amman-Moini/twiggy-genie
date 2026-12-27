import asyncio
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from backend.domain.auth import (
    create_eval_user,
    get_user_by_token,
    login_user,
    signup_user,
    update_user_profile,
)
from backend.domain.cart import add_to_cart, clear_cart, view_cart
from backend.domain.catalog import get_menu, search_restaurants
from backend.domain.orders import (
    cancel_order,
    list_user_orders,
    place_order,
    preview_order,
    track_order,
)

router = APIRouter(prefix="/api")

AUTH_COOKIE = "twiggy_token"


def extract_token(request: Request) -> str | None:
    auth_header = request.headers.get("authorization") or ""
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return request.cookies.get(AUTH_COOKIE)


def get_current_user(request: Request) -> dict[str, Any]:
    token = extract_token(request)
    user = get_user_by_token(token)
    if not user:
        raise HTTPException(status_code=401, detail="Unauthorized. Please log in or pass Bearer token.")
    return user


# --- Request Schemas ---

class EvalTokenRequest(BaseModel):
    diet: str = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: int = 500


class SignupRequest(BaseModel):
    email: str
    password: str
    name: str = "Twiggy User"
    city: str = "Bengaluru"
    address: str | None = None
    diet: str = "veg"
    allergens: list[str] = Field(default_factory=list)
    default_budget: int = 500


class LoginRequest(BaseModel):
    email: str
    password: str


class ProfileUpdateRequest(BaseModel):
    name: str | None = None
    city: str | None = None
    address: str | None = None
    diet: str | None = None
    allergens: list[str] | None = None
    default_budget: int | None = None


class AddCartItemRequest(BaseModel):
    dish_id: str
    quantity: int = 1
    mode: str = "add"
    replace_cart: bool = False


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    confirm_high_value: bool = False


# --- Health & Automated Grading Contract ---

@router.get("/health")
def health():
    return {"status": "ok", "service": "twiggy-genie"}


@router.post("/eval/token")
def mint_eval_token(body: EvalTokenRequest):
    """Required automated test contract: creates a fresh isolated user and returns {token}."""
    created = create_eval_user(
        diet=body.diet,
        allergens=body.allergens,
        city=body.city,
        budget=body.budget,
    )
    return {"token": created["token"], "user": created["user"]}


# --- Auth & Profile (M1) ---

def _set_auth_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=AUTH_COOKIE,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 30,
    )


@router.post("/auth/signup")
def api_signup(body: SignupRequest, response: Response):
    try:
        result = signup_user(
            email=body.email,
            password=body.password,
            name=body.name,
            city=body.city,
            address=body.address,
            diet=body.diet,
            allergens=body.allergens,
            default_budget=body.default_budget,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    _set_auth_cookie(response, result["token"])
    return result


@router.post("/auth/login")
def api_login(body: LoginRequest, response: Response):
    try:
        result = login_user(email=body.email, password=body.password)
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))
    _set_auth_cookie(response, result["token"])
    return result


@router.post("/auth/logout")
def api_logout(response: Response):
    response.delete_cookie(AUTH_COOKIE)
    return {"ok": True}


@router.get("/auth/me")
def api_me(request: Request, user: dict[str, Any] = Depends(get_current_user)):
    return {"user": user, "token": extract_token(request)}


@router.patch("/auth/profile")
def api_update_profile(
    body: ProfileUpdateRequest,
    user: dict[str, Any] = Depends(get_current_user),
):
    updated = update_user_profile(
        user_id=user["id"],
        name=body.name,
        city=body.city,
        address=body.address,
        diet=body.diet,
        allergens=body.allergens,
        default_budget=body.default_budget,
    )
    return {"user": updated}


# --- Commerce Catalog (M2) ---

@router.get("/restaurants")
def api_search_restaurants(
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
    user: dict[str, Any] = Depends(get_current_user),
):
    return search_restaurants(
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


@router.get("/restaurants/{restaurant_id}/menu")
def api_get_menu(
    restaurant_id: str,
    include_unsafe: bool = True,
    user: dict[str, Any] = Depends(get_current_user),
):
    try:
        return get_menu(user=user, restaurant_id=restaurant_id, include_unsafe=include_unsafe)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


# --- Cart (M2 + M5) ---

@router.get("/cart")
def api_view_cart(user: dict[str, Any] = Depends(get_current_user)):
    return view_cart(user)


@router.post("/cart/items")
def api_add_to_cart(
    body: AddCartItemRequest,
    user: dict[str, Any] = Depends(get_current_user),
):
    try:
        res = add_to_cart(
            user=user,
            dish_id=body.dish_id,
            quantity=body.quantity,
            mode=body.mode,
            replace_cart=body.replace_cart,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not res["ok"]:
        raise HTTPException(status_code=400, detail=res)
    return res


@router.delete("/cart")
def api_clear_cart(user: dict[str, Any] = Depends(get_current_user)):
    return clear_cart(user)


# --- Orders & Live SSE Tracker (M2 + G3) ---

@router.post("/orders/preview")
def api_preview_order(user: dict[str, Any] = Depends(get_current_user)):
    res = preview_order(user)
    if not res["ok"]:
        raise HTTPException(status_code=400, detail=res)
    return res


@router.post("/orders/place")
def api_place_order(
    body: PlaceOrderRequest,
    user: dict[str, Any] = Depends(get_current_user),
):
    res = place_order(
        user=user,
        confirmation_id=body.confirmation_id,
        confirm_high_value=body.confirm_high_value,
    )
    if not res["ok"]:
        raise HTTPException(status_code=400, detail=res)
    return res


@router.get("/orders")
def api_list_orders(user: dict[str, Any] = Depends(get_current_user)):
    return {"orders": list_user_orders(user)}


@router.get("/orders/{order_id}")
def api_track_order(order_id: str, user: dict[str, Any] = Depends(get_current_user)):
    res = track_order(user=user, order_id=order_id)
    if not res["ok"]:
        raise HTTPException(status_code=404, detail=res)
    return res


@router.post("/orders/{order_id}/cancel")
def api_cancel_order(order_id: str, user: dict[str, Any] = Depends(get_current_user)):
    res = cancel_order(user=user, order_id=order_id)
    if not res["ok"]:
        raise HTTPException(status_code=400, detail=res)
    return res


@router.get("/orders/{order_id}/stream")
async def api_stream_order(
    order_id: str,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
):
    """Server-Sent Events stream pushing live simulated order status updates into the chat UI."""
    initial = track_order(user=user, order_id=order_id)
    if not initial["ok"]:
        raise HTTPException(status_code=404, detail=initial)

    async def event_generator():
        last_status = None
        for _ in range(60):  # up to ~120s
            if await request.is_disconnected():
                break
            res = track_order(user=user, order_id=order_id)
            if not res["ok"]:
                break
            order = res["order"]
            if order["status"] != last_status:
                last_status = order["status"]
                yield f"data: {json.dumps(order)}\n\n"
            if order["status"] in ("DELIVERED", "CANCELLED"):
                break
            await asyncio.sleep(2)

    return StreamingResponse(event_generator(), media_type="text/event-stream")
