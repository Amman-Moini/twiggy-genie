import contextlib
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.domain.auth import get_user_by_token
from backend.mcp_server import build_mcp_app, current_mcp_user, mcp
from backend.routes.api import router as api_router
from backend.routes.chat import router as chat_router


# Build the MCP ASGI sub-app upfront so mcp.session_manager is initialized before lifespan runs.
mcp_app = build_mcp_app()


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with contextlib.AsyncExitStack() as stack:
        await stack.enter_async_context(mcp.session_manager.run())
        yield


app = FastAPI(
    title="Twiggy Genie Commerce & MCP API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def mcp_bearer_auth_middleware(request: Request, call_next):
    """Protects /mcp with per-user Bearer auth and injects the user into ContextVar."""
    path = request.url.path.rstrip("/")
    if path == "/mcp" and request.method != "OPTIONS":
        auth_header = request.headers.get("authorization") or ""
        token = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else None
        user = get_user_by_token(token)
        if not user:
            return JSONResponse(
                status_code=401,
                content={
                    "error": "Unauthorized",
                    "message": "Provide a valid Authorization: Bearer <token> header. Mint a test token via POST /api/eval/token.",
                },
            )
        reset_token = current_mcp_user.set(user)
        try:
            return await call_next(request)
        finally:
            current_mcp_user.reset(reset_token)

    return await call_next(request)


# Register REST routes BEFORE mounting MCP at "/" (MCP internally exposes /mcp)
app.include_router(api_router)
app.include_router(chat_router)
app.mount("/", mcp_app)
