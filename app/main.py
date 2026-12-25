from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from datetime import datetime
from contextlib import asynccontextmanager
from datetime import timezone
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo
from uuid import uuid4

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env", override=False)

from . import commerce
from .agent import handle_chat, localize_hinglish
from .commerce_provider import get_commerce_provider
from .groq_agent import handle_groq_chat
from .llm_provider import GroqProvider, LLMConfigurationError, LLMProviderError, llm_provider_mode, validate_llm_configuration
from .llm_usage import estimate_cost as estimate_llm_cost
from .db import ApiToken, Order, OrderStatusEvent, RateLimitBucket, SessionLocal, User, UserProfile, get_session, utc_naive
from .groups import add_group_item, checkout_group, create_group, get_group, join_group, remove_group_item
from .mcp_server import mcp, mcp_app, mcp_user_id
from .seed import initialize_catalog
from .security import create_user, issue_token, resolve_token, token_digest, verify_password
from .rate_limit import RateLimitExceeded, consume as consume_rate_limit
from . import swiggy_connector
from .elevenlabs_tts import ElevenLabsTTSProvider, TTSConfigurationError, TTSProviderError


WEB_DIR = ROOT / "web"
bearer = HTTPBearer(auto_error=False)
logger = logging.getLogger("twiggy.api")


class EvalTokenRequest(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[str] = Field(default_factory=list)
    city: str
    budget: int = Field(default=500, ge=1, le=100000)


class SignupRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=120)
    email: str
    password: str = Field(min_length=8, max_length=200)
    city: str
    address: str = ""
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] = "veg"
    allergens: list[str] = Field(default_factory=list)
    budget: int = Field(default=500, ge=1, le=100000)
    latitude: float | None = None
    longitude: float | None = None

    @model_validator(mode="after")
    def validate_coordinates(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Latitude and longitude must be supplied together.")
        if self.latitude is not None and not (-90 <= self.latitude <= 90 and -180 <= self.longitude <= 180):
            raise ValueError("Coordinates are outside valid latitude/longitude ranges.")
        return self


class LoginRequest(BaseModel):
    email: str
    password: str


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    display_name: str | None = None
    city: str | None = None
    address: str | None = None
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] | None = None
    allergens: list[str] | None = None
    budget: int | None = Field(default=None, ge=1, le=100000)
    latitude: float | None = None
    longitude: float | None = None


class CartAddRequest(BaseModel):
    dish_id: str
    quantity: int = Field(ge=1, le=20)
    max_total: int | None = Field(default=None, ge=1, le=100000)


class CartQuantityRequest(BaseModel):
    quantity: int = Field(ge=0, le=20)


class ConfirmationRequest(BaseModel):
    confirmation_id: str


class OrderPreviewRequest(BaseModel):
    high_value_approved: bool = False


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: str | None = None
    language: Literal["en", "hi", "hinglish"] = "en"


class SpeechRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2400)


class GroupCreateRequest(BaseModel):
    title: str = Field(default="Group order", max_length=120)


class GroupJoinRequest(BaseModel):
    pass


class SwiggyRestaurantSearchRequest(BaseModel):
    address_id: str = Field(min_length=1, max_length=160)
    query: str = Field(min_length=1, max_length=200)
    offset: int = Field(default=0, ge=0, le=10000)


class SwiggyMenuRequest(BaseModel):
    address_id: str = Field(min_length=1, max_length=160)
    restaurant_id: str = Field(min_length=1, max_length=160)
    page: int = Field(default=1, ge=1, le=1000)
    page_size: int = Field(default=5, ge=1, le=8)


class SwiggyMenuSearchRequest(BaseModel):
    address_id: str = Field(min_length=1, max_length=160)
    query: str = Field(min_length=1, max_length=200)
    restaurant_id: str | None = Field(default=None, max_length=160)
    veg_only: bool = False
    offset: int = Field(default=0, ge=0, le=10000)


class GroupItemRequest(BaseModel):
    dish_id: str
    quantity: int = Field(ge=1, le=20)


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def _client_identity(request: Request) -> str:
    """Use the platform's client IP only when running behind Vercel's proxy."""
    if os.getenv("VERCEL") == "1":
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded.strip():
            return f"ip:{forwarded.split(',', 1)[0].strip()[:128]}"
    host = request.client.host if request.client else "unknown"
    return f"ip:{host[:128]}"


def _rate_limited_response(error: RateLimitExceeded) -> JSONResponse:
    return JSONResponse(
        status_code=429,
        content={"error": {"code": "RATE_LIMITED", "message": "Too many requests. Please wait and try again."}},
        headers={"Retry-After": str(error.retry_after)},
    )


@asynccontextmanager
async def lifespan(_: FastAPI):
    validate_llm_configuration()
    initialize_catalog()
    async with mcp_app.router.lifespan_context(mcp_app):
        yield


app = FastAPI(title="Twiggy Genie", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.getenv("WEB_ORIGIN", "http://127.0.0.1:8000"), "http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept", "Mcp-Session-Id", "Mcp-Protocol-Version"],
)


@app.middleware("http")
async def authenticate_mcp(request: Request, call_next):
    if request.url.path == "/mcp" or request.url.path.startswith("/mcp/"):
        header = request.headers.get("authorization", "")
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "bearer" or not token:
            with SessionLocal() as db:
                try:
                    consume_rate_limit(db, "mcp-unauthenticated", _client_identity(request), 60)
                except RateLimitExceeded as error:
                    return _rate_limited_response(error)
            return Response(content=json.dumps({"error": {"code": "UNAUTHENTICATED", "message": "A bearer token is required."}}), status_code=401, media_type="application/json", headers={"WWW-Authenticate": "Bearer"})
        with SessionLocal() as db:
            user = resolve_token(db, token)
            if user is None:
                try:
                    consume_rate_limit(db, "mcp-invalid-token", _client_identity(request), 60)
                except RateLimitExceeded as error:
                    return _rate_limited_response(error)
            else:
                try:
                    consume_rate_limit(db, "mcp-user", user.id, 300)
                except RateLimitExceeded as error:
                    return _rate_limited_response(error)
        if user is None:
            return Response(content=json.dumps({"error": {"code": "UNAUTHENTICATED", "message": "The bearer token is invalid or expired."}}), status_code=401, media_type="application/json", headers={"WWW-Authenticate": "Bearer"})
        context_token = mcp_user_id.set(user.id)
        try:
            return await call_next(request)
        finally:
            mcp_user_id.reset(context_token)
    return await call_next(request)


@app.middleware("http")
async def security_and_request_logging(request: Request, call_next):
    request_id = uuid4().hex
    started = time.perf_counter()
    response = await call_next(request)
    route = request.scope.get("route")
    route_name = getattr(route, "path", "unmatched")
    response.headers["X-Request-ID"] = request_id
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(self), geolocation=(self)")
    if request.url.scheme == "https":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    logger.info(
        "request_complete request_id=%s method=%s route=%s status=%s duration_ms=%.2f",
        request_id,
        request.method,
        route_name,
        response.status_code,
        (time.perf_counter() - started) * 1000,
    )
    return response


@app.exception_handler(RateLimitExceeded)
async def handle_rate_limit(_: Request, exc: RateLimitExceeded):
    return _rate_limited_response(exc)


def current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    db: Annotated[Session, Depends(get_session)],
) -> User:
    token = credentials.credentials if credentials else request.cookies.get("tg_session")
    user = resolve_token(db, token)
    if user is None:
        raise HTTPException(status_code=401, detail="A valid bearer token is required.", headers={"WWW-Authenticate": "Bearer"})
    consume_rate_limit(db, "authenticated-api-user", user.id, 300)
    return user


def _auth_response(user: User, token: str, expires: datetime) -> dict:
    return {"expires_at": _iso(expires), "user": commerce.profile_view(user)}


def _set_session_cookie(response: Response, token: str, expires: datetime, request: Request) -> None:
    max_age = max(60, int((expires - datetime.now(timezone.utc).replace(tzinfo=None)).total_seconds()))
    response.set_cookie("tg_session", token, httponly=True, secure=request.url.scheme == "https", samesite="lax", max_age=max_age, path="/")


@app.exception_handler(commerce.CommerceError)
async def commerce_error_handler(_: Request, exc: commerce.CommerceError):
    return Response(content=json.dumps({"error": {"code": exc.code, "message": exc.message}}), status_code=exc.status_code, media_type="application/json")


@app.exception_handler(swiggy_connector.SwiggyConnectorError)
async def swiggy_error_handler(_: Request, exc: swiggy_connector.SwiggyConnectorError):
    return Response(content=json.dumps({"error": {"code": exc.code, "message": str(exc)}}), status_code=exc.status_code, media_type="application/json")


@app.get("/health")
def health():
    return {"status": "ok", "service": "twiggy-genie"}


@app.get("/ready")
def ready(db: Annotated[Session, Depends(get_session)]):
    db.query(commerce.Restaurant).limit(1).all()
    db.query(RateLimitBucket).limit(1).all()
    return {"status": "ready", "database": "connected", "shared_rate_limiter": "ready"}


@app.post("/api/eval/token")
def eval_token(payload: EvalTokenRequest, request: Request, db: Annotated[Session, Depends(get_session)]):
    consume_rate_limit(db, "eval-token-ip", _client_identity(request), 120)
    if payload.city not in commerce.CITY_CENTERS:
        raise HTTPException(status_code=422, detail="City must match one of the six seeded dataset cities.")
    _, token, _ = create_user(
        db,
        email=f"eval-{token_digest(os.urandom(24).hex())[:20]}@twiggy.local",
        city=payload.city,
        diet=payload.diet,
        allergens=payload.allergens,
        budget=payload.budget,
    )
    return {"token": token}


@app.post("/api/auth/signup")
def signup(payload: SignupRequest, request: Request, response: Response, db: Annotated[Session, Depends(get_session)]):
    consume_rate_limit(db, "signup-ip", _client_identity(request), 10)
    if payload.city not in commerce.CITY_CENTERS:
        raise HTTPException(status_code=422, detail="City must match one of the six seeded dataset cities.")
    if (payload.latitude is None) != (payload.longitude is None):
        raise HTTPException(status_code=422, detail="Latitude and longitude must be supplied together.")
    if payload.latitude is not None and not (-90 <= payload.latitude <= 90 and -180 <= payload.longitude <= 180):
        raise HTTPException(status_code=422, detail="Coordinates are outside valid latitude/longitude ranges.")
    email = payload.email.strip().lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="An account with that email already exists.")
    user, token, expires = create_user(
        db,
        email=email,
        password=payload.password,
        display_name=payload.display_name,
        city=payload.city,
        diet=payload.diet,
        allergens=payload.allergens,
        budget=payload.budget,
        address=payload.address,
        latitude=payload.latitude,
        longitude=payload.longitude,
    )
    _set_session_cookie(response, token, expires, request)
    return _auth_response(user, token, expires)


@app.post("/api/auth/login")
def login(payload: LoginRequest, request: Request, response: Response, db: Annotated[Session, Depends(get_session)]):
    consume_rate_limit(db, "login-ip", _client_identity(request), 20)
    user = db.scalar(select(User).where(User.email == payload.email.strip().lower()))
    if not user or not user.password_hash or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Email or password was not accepted.")
    token, expires = issue_token(db, user.id)
    db.commit()
    _set_session_cookie(response, token, expires, request)
    return _auth_response(user, token, expires)


@app.post("/api/auth/logout")
def logout(response: Response, request: Request, user: Annotated[User, Depends(current_user)], credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)], db: Annotated[Session, Depends(get_session)]):
    current_token = credentials.credentials if credentials else request.cookies.get("tg_session")
    record = db.get(ApiToken, token_digest(current_token)) if current_token else None
    if record and record.user_id == user.id:
        db.delete(record)
        db.commit()
    response.delete_cookie("tg_session", path="/")
    return {"success": True}


@app.get("/api/profile")
def read_profile(user: Annotated[User, Depends(current_user)]):
    return commerce.profile_view(user)


@app.get("/api/swiggy/status")
def swiggy_status(user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    return swiggy_connector.status_payload(db, user.id)


@app.post("/api/swiggy/connect")
def swiggy_connect(user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    return {"authorization_url": swiggy_connector.begin_authorization(db, user.id)}


@app.get("/api/swiggy/callback")
def swiggy_callback(code: str | None = None, state: str | None = None, error: str | None = None):
    from fastapi.responses import RedirectResponse

    if error or not code or not state:
        return RedirectResponse(url="/?swiggy=cancelled", status_code=303)
    with SessionLocal() as db:
        swiggy_connector.complete_authorization(db, code, state)
    return RedirectResponse(url="/?swiggy=connected", status_code=303)


@app.post("/api/swiggy/disconnect")
def swiggy_disconnect(user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    swiggy_connector.disconnect(db, user.id)
    return {"connected": False, "message": "Swiggy was disconnected from this Twiggy account."}


@app.get("/api/swiggy/tools")
def swiggy_tools(user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    return {"tools": swiggy_connector.list_read_only_tools(db, user.id)}


@app.get("/api/swiggy/addresses")
def swiggy_addresses(user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)], page: int = Query(default=1, ge=1, le=1000)):
    return swiggy_connector.call_read_only_tool(db, user.id, "get_addresses", {"page": page, "pageSize": 10})


@app.post("/api/swiggy/restaurants/search")
def swiggy_search_restaurants(payload: SwiggyRestaurantSearchRequest, user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    return swiggy_connector.call_read_only_tool(db, user.id, "search_restaurants", {
        "addressId": payload.address_id,
        "query": payload.query,
        "offset": payload.offset,
    })


@app.post("/api/swiggy/menu")
def swiggy_restaurant_menu(payload: SwiggyMenuRequest, user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    return swiggy_connector.call_read_only_tool(db, user.id, "get_restaurant_menu", {
        "addressId": payload.address_id,
        "restaurantId": payload.restaurant_id,
        "page": payload.page,
        "pageSize": payload.page_size,
    })


@app.post("/api/swiggy/menu/search")
def swiggy_search_menu(payload: SwiggyMenuSearchRequest, user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    arguments: dict[str, Any] = {"addressId": payload.address_id, "query": payload.query, "offset": payload.offset}
    if payload.restaurant_id:
        arguments["restaurantIdOfAddedItem"] = payload.restaurant_id
    if payload.veg_only:
        arguments["vegFilter"] = 1
    return swiggy_connector.call_read_only_tool(db, user.id, "search_menu", arguments)


@app.patch("/api/profile")
def update_profile(payload: ProfileUpdate, user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    changes = payload.model_dump(exclude_unset=True)
    city = changes.get("city", user.profile.city)
    latitude = changes.get("latitude", user.profile.latitude)
    longitude = changes.get("longitude", user.profile.longitude)
    if city not in commerce.CITY_CENTERS:
        raise HTTPException(status_code=422, detail="City must match one of the six seeded dataset cities.")
    if (latitude is None) != (longitude is None):
        raise HTTPException(status_code=422, detail="Latitude and longitude must be supplied together.")
    if latitude is not None and not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
        raise HTTPException(status_code=422, detail="Coordinates are outside valid latitude/longitude ranges.")
    if "display_name" in changes and changes["display_name"] is not None:
        user.display_name = changes.pop("display_name")
    profile_fields = {"city": "city", "address": "address", "diet": "diet", "allergens": "allergens", "budget": "budget_rupees", "latitude": "latitude", "longitude": "longitude"}
    for key, value in changes.items():
        if key in profile_fields and value is not None:
            setattr(user.profile, profile_fields[key], [a.lower().strip() for a in value] if key == "allergens" else value)
    db.commit()
    return commerce.profile_view(user)


@app.get("/api/restaurants")
def restaurants(
    user: Annotated[User, Depends(current_user)],
    db: Annotated[Session, Depends(get_session)],
    city: str | None = None,
    cuisine: str | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    max_total: int | None = Query(default=None, ge=1, le=100000),
    limit: int = 20,
):
    return get_commerce_provider().search_restaurants(db, user.id, city=city, cuisine=cuisine, min_rating=min_rating, max_eta_minutes=max_eta_minutes, max_total=max_total, limit=limit)


@app.get("/api/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)], query: str | None = None, max_price: int | None = None, limit: int = 100):
    return get_commerce_provider().get_restaurant_menu(db, user.id, restaurant_id, query_text=query, max_price=max_price, limit=limit)


@app.get("/api/cart")
def read_cart(user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    return get_commerce_provider().view_cart(db, user.id)


@app.post("/api/cart/items")
def cart_add(payload: CartAddRequest, user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    return get_commerce_provider().add_to_cart(db, user.id, payload.dish_id, payload.quantity, max_total=payload.max_total)


@app.delete("/api/cart/items/{dish_id}")
def cart_remove(dish_id: str, user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    return get_commerce_provider().remove_from_cart(db, user.id, dish_id)


@app.patch("/api/cart/items/{dish_id}")
def cart_quantity(dish_id: str, payload: CartQuantityRequest, user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    return get_commerce_provider().set_cart_quantity(db, user.id, dish_id, payload.quantity)


@app.delete("/api/cart")
def cart_clear(user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    return get_commerce_provider().clear_cart(db, user.id)


@app.post("/api/orders/preview")
def order_preview(user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)], payload: OrderPreviewRequest | None = None):
    return get_commerce_provider().preview_order(db, user.id, high_value_approved=bool(payload and payload.high_value_approved))


@app.post("/api/orders")
def order_place(payload: ConfirmationRequest, user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    return get_commerce_provider().create_order(db, user.id, payload.confirmation_id)


@app.get("/api/orders/{order_id}")
def order_track(order_id: str, user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    return get_commerce_provider().get_order_status(db, user.id, order_id)


@app.post("/api/orders/{order_id}/cancel")
def order_cancel(order_id: str, user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    return get_commerce_provider().cancel_order(db, user.id, order_id)


@app.post("/api/groups")
def group_create(payload: GroupCreateRequest, user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    return create_group(db, user.id, payload.title)


@app.post("/api/groups/{share_code}/join")
def group_join(share_code: str, user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    return join_group(db, user.id, share_code)


@app.get("/api/groups/{share_code}")
def group_read(share_code: str, user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    return get_group(db, share_code, user.id)


@app.post("/api/groups/{share_code}/items")
def group_add(share_code: str, payload: GroupItemRequest, user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    return add_group_item(db, user.id, share_code, payload.dish_id, payload.quantity)


@app.delete("/api/groups/{share_code}/items/{dish_id}")
def group_remove(share_code: str, dish_id: str, user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    return remove_group_item(db, user.id, share_code, dish_id)


@app.post("/api/groups/{share_code}/checkout")
def group_checkout(share_code: str, user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    return checkout_group(db, user.id, share_code)


@app.get("/api/recommendations/context")
def recommendation_context(user: Annotated[User, Depends(current_user)]):
    now = datetime.now(ZoneInfo("Asia/Kolkata"))
    hour = now.hour
    if 5 <= hour < 11:
        daypart, prompt = "morning", "Find a light breakfast"
    elif 11 <= hour < 16:
        daypart, prompt = "lunch", "Find a satisfying lunch"
    elif 16 <= hour < 19:
        daypart, prompt = "evening", "Find a spicy evening snack"
    else:
        daypart, prompt = "dinner", "Find a comforting dinner"
    profile = user.profile
    lat, lng = commerce.CITY_CENTERS.get(profile.city, commerce.CITY_CENTERS["Bengaluru"])
    weather = {"available": False, "summary": "Weather data unavailable"}
    try:
        response = httpx.get(
            "https://api.open-meteo.com/v1/forecast",
            params={"latitude": lat, "longitude": lng, "current": "temperature_2m,precipitation,rain,weather_code", "timezone": "Asia/Kolkata"},
            timeout=1.5,
        )
        response.raise_for_status()
        current = response.json().get("current", {})
        rain = float(current.get("rain", 0) or 0)
        precipitation = float(current.get("precipitation", 0) or 0)
        temperature = current.get("temperature_2m")
        wet = rain > 0 or precipitation > 0
        weather = {"available": True, "temperature_c": temperature, "raining": wet, "summary": f"{'Rain nearby' if wet else 'Dry weather'}{f', {temperature}°C' if temperature is not None else ''}"}
        if wet:
            prompt = "Find a warm, comforting meal"
        elif temperature is not None and float(temperature) >= 33:
            prompt = "Find a light, refreshing meal"
    except (httpx.HTTPError, ValueError, KeyError):
        pass
    if profile.diet == "jain":
        prompt += " that is Jain-friendly"
    elif profile.diet == "veg":
        prompt += " that is vegetarian"
    return {"city": profile.city, "daypart": daypart, "weather": weather, "suggested_prompt": prompt, "as_of": now.isoformat()}


@app.get("/api/orders")
def order_history(user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    provider = get_commerce_provider()
    commerce.advance_order_lifecycle(db, step_seconds=int(os.getenv("ORDER_STEP_SECONDS", "8")))
    orders = db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.created_at.desc()).limit(50)).all()
    return {"orders": [provider.get_order_status(db, user.id, order.public_id, advance=False) for order in orders]}


@app.post("/api/chat")
def chat(payload: ChatRequest, request: Request, user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    consume_rate_limit(db, "chat-user", user.id, 60)
    try:
        provider_mode = llm_provider_mode()
    except LLMConfigurationError as error:
        logger.error("LLM request blocked by configuration [%s]: %s", error.code, error.message)
        return JSONResponse(status_code=error.status_code, content={"error": {"code": error.code, "message": error.message}})
    authorization = request.headers.get("authorization", "")
    token = authorization.partition(" ")[2] if authorization.lower().startswith("bearer ") else request.cookies.get("tg_session", "")
    from .mcp_client import mcp_bearer_token, mcp_call_count
    context_token = mcp_bearer_token.set(token or None)
    count_token = mcp_call_count.set(0)
    try:
        if provider_mode == "groq":
            try:
                groq_provider = GroqProvider.from_environment()
                result = handle_groq_chat(db, user.id, payload.message, payload.session_id, language=payload.language, provider=groq_provider)
            except LLMConfigurationError as error:
                logger.error("LLM request blocked by configuration [%s]: %s", error.code, error.message)
                return JSONResponse(status_code=error.status_code, content={"error": {"code": error.code, "message": error.message}})
            except LLMProviderError as error:
                logger.error("Configured LLM request failed [%s]: %s", error.code, error.message)
                return JSONResponse(status_code=error.status_code, content={"error": {"code": error.code, "message": error.message}})
            result["llm_provider"] = "groq"
            result["llm_usage"] = groq_provider.usage_snapshot()
            result["llm_usage"].update(estimate_llm_cost(result["llm_usage"]))
            usage = result["llm_usage"]
            logger.info(
                "groq_usage model=%s requests=%s input_tokens=%s cached_input_tokens=%s output_tokens=%s estimated_cost_usd=%s pricing_snapshot_date=%s",
                usage.get("model"),
                usage.get("request_count"),
                usage.get("input_tokens"),
                usage.get("cached_input_tokens"),
                usage.get("output_tokens"),
                usage.get("estimated_cost_usd"),
                usage.get("pricing_snapshot_date"),
            )
        else:
            result = handle_chat(db, user.id, payload.message, payload.session_id, language=payload.language)
            result["llm_provider"] = "local_deterministic"
        result["mcp_calls"] = mcp_call_count.get()
    finally:
        mcp_bearer_token.reset(context_token)
        mcp_call_count.reset(count_token)
    if payload.language == "hinglish":
        result["text"] = localize_hinglish(result.get("text", ""))

    def stream():
        for event in result.get("tool_calls", []):
            yield f"event: trace\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
        text = result.get("text", "")
        for index in range(0, len(text), 28):
            yield f"event: token\ndata: {json.dumps({'text': text[index:index + 28]}, ensure_ascii=False)}\n\n"
        yield f"event: done\ndata: {json.dumps(result, ensure_ascii=False)}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/voice/speech")
def voice_speech(payload: SpeechRequest, user: Annotated[User, Depends(current_user)], db: Annotated[Session, Depends(get_session)]):
    """Generate one authenticated, bounded voice reply using the server-only ElevenLabs key."""
    try:
        provider = ElevenLabsTTSProvider.from_environment()
    except TTSConfigurationError as error:
        logger.error("Voice request blocked by configuration [%s]: %s", error.code, error)
        return JSONResponse(status_code=error.status_code, content={"error": {"code": error.code, "message": str(error)}})
    try:
        consume_rate_limit(db, "tts-user", user.id, 30)
        audio = provider.synthesize(payload.text)
    except RateLimitExceeded as error:
        return _rate_limited_response(error)
    except TTSProviderError as error:
        logger.warning("ElevenLabs voice request failed [%s] status=%s", error.code, error.status_code)
        return JSONResponse(status_code=error.status_code, content={"error": {"code": error.code, "message": str(error)}})
    return Response(
        content=audio,
        media_type="audio/mpeg",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@app.get("/api/events/orders")
async def order_events(request: Request, user: Annotated[User, Depends(current_user)]):
    user_id = user.id

    async def stream():
        last_signature = ""
        while not await request.is_disconnected():
            with SessionLocal() as db:
                commerce.advance_order_lifecycle(db, step_seconds=int(os.getenv("ORDER_STEP_SECONDS", "8")))
                orders = db.scalars(select(Order).where(Order.user_id == user_id).order_by(Order.created_at.desc()).limit(20)).all()
                payload = []
                for order in orders:
                    latest_event = max(order.events, key=lambda event: utc_naive(event.created_at)) if order.events else None
                    payload.append({"order_id": order.public_id, "status": order.status, "updated_at": _iso(latest_event.created_at if latest_event else order.created_at)})
            signature = json.dumps(payload, sort_keys=True)
            if signature != last_signature:
                last_signature = signature
                yield f"event: orders\ndata: {signature}\n\n"
            else:
                yield ": keepalive\n\n"
            await asyncio.sleep(3)

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/")
def web_home():
    return FileResponse(WEB_DIR / "index.html")


if WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")

# FastMCP exposes a Starlette app with the Streamable HTTP route. Its lifespan
# is owned by the sub-app. The root mount is last so the REST routes stay first.
app.mount("/", mcp_app, name="mcp-streamable-http")
