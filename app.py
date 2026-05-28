from pathlib import Path
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from maxapi.webhook.fastapi import FastAPIMaxWebhook

from api.routes_admin import router as admin_router
from api.routes_admin_api import router as admin_api_router
from api.routes_chat import router as chat_router
from api.routes_docs import router as docs_router
from api.routes_handoff import router as handoff_router
from api.routes_meta import router as meta_router
from api.routes_teacher_browser_auth import router as teacher_browser_auth_router
from api.routes_teacher_web import router as teacher_web_router
from api.routes_tickets import router as tickets_router
from api.scheduler import start_scheduler, stop_scheduler
import bot.handlers_browser_auth  # noqa: F401
import bot.handlers_chat  # noqa: F401
import bot.handlers_common  # noqa: F401 — регистрирует router в dp через dp.include_routers
import bot.handlers_tickets  # noqa: F401 — регистрирует router в dp через dp.include_routers
from bot.instance import bot, dp
from config import settings

webhook = FastAPIMaxWebhook(dp=dp, bot=bot, secret=settings.WEBHOOK_SECRET)


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with webhook.lifespan(app):
        await start_scheduler()
        try:
            yield
        finally:
            await stop_scheduler()


app = FastAPI(title="AskRTU Bot", lifespan=lifespan)

webhook.setup(app, path="/webhook")

app.include_router(admin_router)
app.include_router(admin_api_router)
app.include_router(chat_router)
app.include_router(docs_router)
app.include_router(handoff_router)
app.include_router(meta_router)
app.include_router(teacher_browser_auth_router)
app.include_router(teacher_web_router)
app.include_router(tickets_router)

# Статика мини-приложения: в Docker собирается в web/dist, локально fallback на web/
_web_dir = "web/dist" if Path("web/dist").exists() else "web"

# Serve index.html with no-cache so browsers always pick up the latest bundle after deploy
@app.get("/")
async def root():
    return FileResponse(
        Path(_web_dir) / "index.html",
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )

app.mount("/", StaticFiles(directory=_web_dir, html=True), name="web")
