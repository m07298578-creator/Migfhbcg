import asyncio
import hashlib
import hmac
import html
import json
import logging
import os
import re
import time
from collections import defaultdict
from decimal import ROUND_DOWN, Decimal, InvalidOperation
from types import SimpleNamespace

import aiohttp
import asyncpg
from aiohttp import web
from aiogram import BaseMiddleware, Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, ChatMemberUpdated, ForceReply, InlineKeyboardButton, InlineKeyboardMarkup, Message

# ===================== НАСТРОЙКИ =====================
BOT_TOKEN = "8852402958:AAFSRwT8opVM8BNOuwVq42cNFUuMRAZCTec"
ADMIN_ID = 8698662234                      # ваш Telegram ID
CHANNEL_ID = "@velrum_money"              # канал проекта (бот должен быть в нём админом)
CHANNEL_URL = "https://t.me/velrum_money"
DATABASE_URL = "postgresql://neondb_owner:npg_W68skquPXcxb@ep-withered-wind-bny6jwth-pooler.c-10.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require"

PIARFLOW_KEY = "mOJzZIJQpW3X4oCDRp89M4RVmH2_gSpE"            # пусто "" = отключить
TRAFSLY_KEY = "at_8fa4468b622f89c798acc9581dc78c7f"              # токен вида at_...
MGRAM_KEY = "7f887940952acdb06a96361c334edc753f006814e32cbe2cb299a429bfe6d072"
TGRASS_KEY = "98eb04a638474beaa975c81679f4f2b7"                           # API-ключ из @tgrassbot, пусто = отключено

REWARD = Decimal("0.008")                 # USDT за 1 задание
REF_PERCENT = Decimal("15")               # % пригласившему (сверху, не из заработка друга)
HOLD_DAYS = 2                             # отписался раньше - списываем
MIN_WITHDRAW = Decimal("0.05")            # USDT минимальный вывод
BOT_NAME = "Velrum"
PAGE_SIZE = 5                             # заданий на странице
BOT_USERNAME = "@velrum_bot"              # пишется в сообщении о выплате
PAYOUT_CHANNEL = "@velrum_payments"      # канал выплат (бот должен быть админом)
PAYOUT_URL = "https://t.me/velrum_payments"
NOTIFY_MINUTES = 30                       # как часто искать новые задания
# свои каналы в заданиях (бот должен быть в них админом), пример:
# OWN_CHANNELS = [("@my_channel", "https://t.me/my_channel")]
OWN_CHANNELS = []
# --- вебхуки отписок ---
# адрес и порт Render задаёт сам, заполнять не нужно
PUBLIC_URL = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")
WEB_PORT = int(os.getenv("PORT", "10000"))
WEBHOOK_SECRET = "придумайте_длинный_пароль_латиницей"
TRAFSLY_WEBHOOK_KEY = ""                  # ключ вебхука из @TrafslyBot
NO_TASKS = "😔 Задания закончились. Приходите через 30 минут."
# =====================================================

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("bot")

bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
dp = Dispatcher()
db: asyncpg.Pool = None
http: aiohttp.ClientSession = None
locks = defaultdict(asyncio.Lock)         # защита от двойных нажатий


def money(x):
    """0.00800 -> 0,008"""
    text = f"{x:f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",")


def kb(*rows):
    """kb([("Текст", "callback или https://ссылка")], ...)"""
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=t, url=d) if d.startswith(("http", "tg://"))
        else InlineKeyboardButton(text=t, callback_data=d)
        for t, d in row] for row in rows])


MENU = kb([("🎯 Задания", "earn")],
          [("👤 Профиль", "profile"), ("👥 Рефералы", "refs")],
          [("📊 Статистика", "stats")],
          [("📢 Наш канал", CHANNEL_URL)])
BACK = kb([("⬅️ Меню", "menu")])
MENU_TEXT = (f"💎 <b>{BOT_NAME}</b>\n\nВыполняй задания, приглашай друзей "
             f"и получай <b>USDT</b> на CryptoBot.")


async def edit(message: Message, text, markup):
    try:
        await message.edit_text(text, reply_markup=markup, disable_web_page_preview=True)
    except TelegramBadRequest as e:
        if "not modified" not in str(e):
            raise


# ===================== БАЗА ДАННЫХ =====================
async def init_db():
    global db
    # asyncpg не понимает часть параметров из строки Neon, поэтому убираем их
    db = await asyncpg.create_pool(DATABASE_URL.split("?")[0], ssl="require",
                                   statement_cache_size=0, min_size=0, max_size=5)
    await db.execute("""
    CREATE TABLE IF NOT EXISTS users(
        id BIGINT PRIMARY KEY,
        balance NUMERIC(12,5) NOT NULL DEFAULT 0,
        subs INT NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS done(
        user_id BIGINT, link TEXT, paid BOOLEAN NOT NULL,
        created TIMESTAMPTZ DEFAULT now(), PRIMARY KEY(user_id, link));
    CREATE TABLE IF NOT EXISTS current_task(
        user_id BIGINT PRIMARY KEY, data TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS withdrawals(
        id SERIAL PRIMARY KEY, user_id BIGINT NOT NULL, amount NUMERIC(12,5) NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending', link TEXT,
        created TIMESTAMPTZ DEFAULT now());
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
    ALTER TABLE users DROP CONSTRAINT IF EXISTS users_balance_check;
    ALTER TABLE users ALTER COLUMN balance TYPE NUMERIC(12,5);
    ALTER TABLE withdrawals ALTER COLUMN amount TYPE NUMERIC(12,5);
    ALTER TABLE done ADD COLUMN IF NOT EXISTS provider TEXT;
    ALTER TABLE done ADD COLUMN IF NOT EXISTS ads_id TEXT;
    ALTER TABLE done ADD COLUMN IF NOT EXISTS reward NUMERIC(12,5) NOT NULL DEFAULT 0;
    ALTER TABLE done ADD COLUMN IF NOT EXISTS refunded BOOLEAN NOT NULL DEFAULT false;
    ALTER TABLE users ADD COLUMN IF NOT EXISTS ref_id BIGINT;
    ALTER TABLE users ADD COLUMN IF NOT EXISTS ref_earned NUMERIC(12,5) NOT NULL DEFAULT 0;
    ALTER TABLE done ADD COLUMN IF NOT EXISTS ref_id BIGINT;
    ALTER TABLE done ADD COLUMN IF NOT EXISTS ref_reward NUMERIC(12,5) NOT NULL DEFAULT 0;
    ALTER TABLE users ADD COLUMN IF NOT EXISTS created TIMESTAMPTZ DEFAULT now();
    ALTER TABLE users ADD COLUMN IF NOT EXISTS last_seen TIMESTAMPTZ DEFAULT now();
    INSERT INTO settings SELECT 'started', COALESCE(min(created), now())::text FROM done
        ON CONFLICT DO NOTHING;
    ALTER TABLE users ADD COLUMN IF NOT EXISTS banned BOOLEAN NOT NULL DEFAULT false;
    CREATE TABLE IF NOT EXISTS own_channels(chat TEXT PRIMARY KEY, url TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS waiting(
        user_id BIGINT PRIMARY KEY, data TEXT NOT NULL, since TIMESTAMPTZ DEFAULT now());
    """)


async def finish_task(uid, task, pay: bool) -> bool:
    """Закрывает задание. True, если деньги начислены (только один раз за ссылку)."""
    ads_id = str(task.get("ads_id") or task.get("id") or "")
    async with db.acquire() as c, c.transaction():
        new = await c.fetchval(
            "INSERT INTO done(user_id,link,paid,provider,ads_id,reward) VALUES($1,$2,$3,$4,$5,$6) "
            "ON CONFLICT DO NOTHING RETURNING 1",
            uid, task["link"], pay, task["provider"], ads_id, REWARD if pay else Decimal(0))
        if new and pay:
            ref = await c.fetchval(
                "UPDATE users SET balance=balance+$2, subs=subs+1 WHERE id=$1 RETURNING ref_id", uid, REWARD)
            if ref:
                bonus = REWARD * REF_PERCENT / 100
                await c.execute(
                    "UPDATE users SET balance=balance+$2, ref_earned=ref_earned+$2 WHERE id=$1", ref, bonus)
                await c.execute("UPDATE done SET ref_id=$3, ref_reward=$4 WHERE user_id=$1 AND link=$2",
                                uid, task["link"], ref, bonus)
            return True
    return False


# ===================== API СЕРВИСОВ =====================
LAST = {}                                 # последние ответы сервисов для команды /api


async def post(url, headers, body):
    body = {k: v for k, v in body.items() if v is not None}
    async with http.post(url, headers=headers, json=body) as r:
        text = await r.text()
        LAST[url.split("/")[2]] = f"{r.status}: {text[:600]}"
        try:
            data = json.loads(text)
        except ValueError:
            raise RuntimeError(f"{r.status}: не JSON: {text[:200]}")
        if r.status >= 400:
            raise RuntimeError(f"{r.status}: {data}")
        return data


def bearer(key):
    return {"Authorization": f"Bearer {key}"}


# Каждый get_* возвращает список заданий, каждый check_* — 'paid' / 'closed' / 'wait'
async def get_piarflow(user, done):
    d = await post("https://piarflow.com/v1/sponsors", bearer(PIARFLOW_KEY),
                   {"user_id": user.id, "chat_id": user.id, "max_sponsors": 10})
    return [{"link": s["link"]} for s in d.get("sponsors", [])
            if s.get("status") == "unsubscribed" and s.get("price", 1) != 0]


async def check_piarflow(uid, task):
    d = await post("https://piarflow.com/v1/sponsors/check", bearer(PIARFLOW_KEY),
                   {"user_id": uid, "links": [task["link"]]})
    status = next((s["status"] for s in d.get("sponsors", []) if s["link"] == task["link"]), None)
    log.info("piarflow check %s: %s", uid, d)
    return {"subscribed": "paid", "not_counted": "closed"}.get(status, "wait")


async def get_trafsly(user, done):
    d = await post("https://api.trafsly.com/api/v1/get-sponsors", {"Auth": TRAFSLY_KEY}, {
        "user_id": user.id, "first_name": user.first_name, "username": user.username,
        "language_code": user.language_code, "is_premium": bool(user.is_premium),
        "exclude_links": done[-50:]})
    return [s for s in d.get("sponsors", []) if s.get("status") == "unsubscribed"]


async def check_trafsly(uid, task):
    body = {"user_id": uid, "ads_id": task["ads_id"]}
    body.update({k: task[k] for k in ("source", "provider_pool") if task.get(k)})
    d = await post("https://api.trafsly.com/api/v1/confirm-subscription", {"Auth": TRAFSLY_KEY}, body)
    log.info("trafsly check %s: %s", uid, d)
    status = d.get("credit_status")
    if d.get("subscribed"):
        if status == "country_unknown":
            return "wait"
        return "paid" if status == "paid" and not d.get("already_credited") else "closed"
    msg = d.get("message", "")
    if status == "ambiguous" or msg in ("Subscription not verified", "Too many confirmation attempts"):
        return "wait"
    return "closed"


async def get_mgram(user, done):
    d = await post("https://api.mgram.biz/tasks", bearer(MGRAM_KEY), {
        "user_id": user.id, "first_name": user.first_name, "username": user.username,
        "language_code": user.language_code, "is_premium": bool(user.is_premium)})
    d = d.get("data", d)
    log.info("mgram tasks %s: %s", user.id, d)
    return [t for t in d.get("tasks") or []
            if t.get("status") not in ("completed", "done") and t.get("type") != "bot"]


async def check_mgram(uid, task):
    d = await post("https://api.mgram.biz/tasks/check", bearer(MGRAM_KEY),
                   {"user_id": uid, "task_ids": [task["id"]]})
    d = d.get("data", d)
    log.info("mgram check %s: %s", uid, d)
    status = next((t.get("status") for t in d.get("tasks") or [] if t.get("id") == task["id"]), None)
    if status in ("completed", "done") or (status is None and d.get("status") == "completed"):
        return "paid"
    return "wait"


async def tgrass_offers(user):
    return await post("https://tgrass.space/offers", {"Auth": TGRASS_KEY}, {
        "tg_user_id": user.id, "tg_login": user.username,
        "lang": user.language_code or "ru",            # обязательное поле
        "is_premium": bool(user.is_premium), "offers_limit": 10})


async def get_tgrass(user, done):
    d = await tgrass_offers(user)
    return [{"link": o["link"], "offer_id": o["offer_id"], "ads_id": str(o["offer_id"])}
            for o in d.get("offers") or []
            if o.get("type") == "channel" and not o.get("subscribed") and o.get("price", 1) != 0]


async def check_tgrass(uid, task):
    d = await post("https://tgrass.space/check", {"Auth": TGRASS_KEY},
                   {"tg_user_id": uid, "offer_id": task["offer_id"]})
    log.info("tgrass check %s: %s", uid, d)
    status = d.get("status")
    if status == "subscribed":
        return "closed" if d.get("is_fake") else "paid"
    if status in ("offer_not_found", "offer_expired"):
        return "closed"
    return "wait"


async def in_chat(chat, uid):
    m = await bot.get_chat_member(chat, uid)
    return m.status in ("creator", "administrator", "member") or bool(getattr(m, "is_member", False))


async def get_own(user, done):
    tasks = []
    for chat, url in OWN_CHANNELS:
        if url in done:
            continue
        try:
            if not await in_chat(chat, user.id):
                tasks.append({"link": url, "chat": chat, "ads_id": str(chat)})
        except Exception as e:
            log.warning("own %s: %s", chat, e)
    return tasks


async def load_channels():
    for r in await db.fetch("SELECT chat, url FROM own_channels"):
        OWN_CHANNELS.append((r["chat"], r["url"]))


async def check_own(uid, task):
    if task["chat"] not in [chat for chat, _ in OWN_CHANNELS]:
        return "closed"                   # канал уже убрали из заданий
    return "paid" if await in_chat(task["chat"], uid) else "wait"


PROVIDERS = {  # порядок = приоритет
    "own": (OWN_CHANNELS, get_own, check_own),
    "piarflow": (PIARFLOW_KEY, get_piarflow, check_piarflow),
    "trafsly": (TRAFSLY_KEY, get_trafsly, check_trafsly),
    "mgram": (MGRAM_KEY, get_mgram, check_mgram),
    "tgrass": (TGRASS_KEY, get_tgrass, check_tgrass),
}


def tid(task):
    return hashlib.sha1(task["link"].encode()).hexdigest()[:12]


async def load_tasks(user):
    """Собирает задания всех сервисов по порядку. Возвращает страницу и общее число."""
    done = [r["link"] for r in await db.fetch(
        "SELECT link FROM done WHERE user_id=$1 ORDER BY created", user.id)]
    found = {}
    for name, (key, get, _) in PROVIDERS.items():
        if not key:
            continue
        try:
            for task in await get(user, done):
                if task.get("type") != "bot" and task["link"] not in done:
                    found.setdefault(task["link"], {**task, "provider": name})
        except Exception as e:
            log.warning("%s: %s", name, e)
    return {"total": len(found), "items": list(found.values())[:PAGE_SIZE]}


async def save_page(uid, page):
    await db.execute("INSERT INTO current_task VALUES($1,$2) "
                     "ON CONFLICT(user_id) DO UPDATE SET data=$2", uid, json.dumps(page))


async def get_page(uid):
    raw = await db.fetchval("SELECT data FROM current_task WHERE user_id=$1", uid)
    page = json.loads(raw) if raw else {}
    return page if "items" in page else {"total": 0, "items": []}


async def show_tasks(message: Message, user, page=None, note=""):
    if not page or not page["items"]:
        page = await load_tasks(user)
    await save_page(user.id, page)
    items = page["items"]
    if items:
        await db.execute("DELETE FROM waiting WHERE user_id=$1", user.id)
    else:
        data = {k: getattr(user, k, None)
                for k in ("id", "first_name", "username", "language_code", "is_premium")}
        await db.execute("INSERT INTO waiting(user_id,data) VALUES($1,$2) "
                         "ON CONFLICT(user_id) DO UPDATE SET data=$2, since=now()", user.id, json.dumps(data))
        await edit(message, note + NO_TASKS,
                   kb([("↻ Обновить задания", "earn")], [("⬅️ Меню", "menu")]))
        return
    text = (f"{note}🎯 <b>Задания</b> · Осталось {page['total']}\n\n"
            f"С наградой — <b>{len(items)}</b> по <b>{money(REWARD)} USDT</b>\n"
            f"Ожидаемая прибыль — <b>{money(REWARD * len(items))} USDT</b>\n\n"
            f"Открой задание, выполни условия и нажми <b>«Проверить»</b>.\n\n"
            f"Сохраняй подписку <b>{HOLD_DAYS} суток</b>. "
            f"Штраф за раннюю отписку — {money(REWARD)} USDT.")
    rows = [[(f"🏷 {BOT_NAME} +{money(REWARD)}", t["link"]), ("✅ Проверить", f"chk:{tid(t)}")]
            for t in items]
    rows += [[("✅ Проверить все на странице", "chkall")],
             [("↻ Обновить задания", "earn")], [("⬅️ Меню", "menu")]]
    await edit(message, text, kb(*rows))


# ===================== ХОЛД =====================
async def on_hold(con, uid):
    """Начисления моложе HOLD_DAYS (свои и реферальные) пока нельзя вывести."""
    return await con.fetchval(
        "SELECT COALESCE((SELECT sum(reward) FROM done WHERE user_id=$1 AND paid AND NOT refunded "
        "AND created > now() - make_interval(days => $2)), 0) + "
        "COALESCE((SELECT sum(ref_reward) FROM done WHERE ref_id=$1 AND NOT refunded "
        "AND created > now() - make_interval(days => $2)), 0)", uid, HOLD_DAYS)


# ===================== УВЕДОМЛЕНИЯ О НОВЫХ ЗАДАНИЯХ =====================
async def notify_loop():
    while True:
        await asyncio.sleep(NOTIFY_MINUTES * 60)
        try:
            await db.execute("DELETE FROM waiting WHERE since < now() - interval '7 days'")
            rows = await db.fetch(
                "SELECT w.data FROM waiting w JOIN users u ON u.id=w.user_id "
                "WHERE NOT u.banned ORDER BY random() LIMIT 100")
            for row in rows:
                user = SimpleNamespace(**json.loads(row["data"]))
                try:
                    if (await load_tasks(user))["items"]:
                        await db.execute("DELETE FROM waiting WHERE user_id=$1", user.id)
                        await bot.send_message(user.id, "🔔 <b>Появились новые задания!</b>",
                                               reply_markup=kb([("🎯 Открыть задания", "earn")]))
                except Exception as e:
                    log.warning("Уведомление %s: %s", user.id, e)
                await asyncio.sleep(0.5)
        except Exception as e:
            log.warning("notify_loop: %s", e)


# ===================== ОТПИСКИ =====================
async def refund(provider, uid, link=None, ads_id=None):
    """Списывает награду, если отписка случилась раньше HOLD_DAYS. Повторно не списывает."""
    async with db.acquire() as c, c.transaction():
        rows = await c.fetch(
            "UPDATE done SET refunded=true WHERE user_id=$1 AND provider=$2 AND paid AND NOT refunded "
            "AND (link=$3 OR ads_id=$4) AND created > now() - make_interval(days => $5) "
            "RETURNING reward, ref_id, ref_reward", uid, provider, link, ads_id, HOLD_DAYS)
        total = sum((r["reward"] for r in rows), Decimal(0))
        if not rows:
            return
        await c.execute("UPDATE users SET balance=balance-$2, subs=GREATEST(subs-$3,0) WHERE id=$1",
                        uid, total, len(rows))
        for r in rows:                    # забираем и реферальный бонус
            if r["ref_id"]:
                await c.execute(
                    "UPDATE users SET balance=balance-$2, ref_earned=ref_earned-$2 WHERE id=$1",
                    r["ref_id"], r["ref_reward"])
    log.info("Отписка %s uid=%s: списано %s", provider, uid, total)
    try:
        await bot.send_message(uid, f"⚠️ Вы отписались от канала раньше {HOLD_DAYS} дней. Списано {money(total)} USDT.")
    except Exception as e:
        log.warning("Не удалось уведомить: %s", e)


def signed(request, raw, key, prefix):
    ts = request.headers.get(f"{prefix}-Timestamp", "")
    sig = request.headers.get(f"{prefix}-Signature", "")
    good = "sha256=" + hmac.new(key.encode(), ts.encode() + b"." + raw, hashlib.sha256).hexdigest()
    return ts.isdigit() and abs(time.time() - int(ts)) <= 300 and hmac.compare_digest(sig.encode(), good.encode())


async def hook_piarflow(request):
    d = await request.json()
    log.info("webhook piarflow: %s", d)
    if not d.get("test") and d.get("status") == "unsubscribed":
        await refund("piarflow", int(d["tg_user_id"]), link=str(d["offer_link"]))
    return web.json_response({"ok": True})


async def hook_trafsly(request):
    raw = await request.read()
    if TRAFSLY_WEBHOOK_KEY and not signed(request, raw, TRAFSLY_WEBHOOK_KEY, "X-Trafsly"):
        return web.Response(status=401)
    log.info("webhook trafsly: %s", raw)
    for e in json.loads(raw).get("webhooks", []):
        if e.get("status") == "unsubscribed":
            await refund("trafsly", int(e["user_id"]), link=e.get("link"), ads_id=str(e.get("ads_id")))
    return web.json_response({"ok": True})


async def hook_mgram(request):
    raw = await request.read()
    key = await db.fetchval("SELECT value FROM settings WHERE key='mgram_secret'")
    if key and not signed(request, raw, key, "X-MGRAM"):
        return web.Response(status=401)
    log.info("webhook mgram: %s", raw)
    d = json.loads(raw)
    if d.get("event") == "task.refunded" and d.get("task"):
        await refund("mgram", int(d["user_id"]), link=d["task"].get("link"), ads_id=str(d["task"].get("id")))
    return web.json_response({"ok": True})


async def hook_tgrass(request):
    d = await request.json()
    log.info("webhook tgrass: %s", d)
    if d.get("status") == "unsubscribed":
        await refund("tgrass", int(d["tg_user_id"]), link=str(d["offer_link"]))
    return web.json_response({"ok": True})


async def start_webhooks():
    base = f"/wh/{WEBHOOK_SECRET}"
    app = web.Application()

    async def alive(request):             # сюда стучится UptimeRobot
        return web.Response(text="OK")

    app.router.add_get("/", alive)
    app.router.add_post(f"{base}/piarflow", hook_piarflow)
    app.router.add_post(f"{base}/trafsly", hook_trafsly)
    app.router.add_post(f"{base}/mgram", hook_mgram)
    app.router.add_post(f"{base}/tgrass", hook_tgrass)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", WEB_PORT).start()
    log.info("Веб-сервер запущен на порту %s", WEB_PORT)
    if not PUBLIC_URL:
        log.warning("Нет адреса Render: отписки НЕ отслеживаются!")
        return
    log.info("PiarFlow: %s%s/piarflow", PUBLIC_URL, base)
    log.info("Trafsly: %s%s/trafsly", PUBLIC_URL, base)
    log.info("TGrass (webhook отписки): %s%s/tgrass", PUBLIC_URL, base)
    if MGRAM_KEY:
        try:
            d = await post("https://api.mgram.biz/tasks/webhook", bearer(MGRAM_KEY),
                           {"url": f"{PUBLIC_URL}{base}/mgram"})
            secret = d.get("data", d).get("secret")
            if secret:
                await db.execute("INSERT INTO settings VALUES('mgram_secret',$1) "
                                 "ON CONFLICT(key) DO UPDATE SET value=$1", secret)
            log.info("MGRAM вебхук подключён")
        except Exception as e:
            log.warning("MGRAM вебхук: %s", e)


# ===================== ПОДПИСКА НА КАНАЛ ПРОЕКТА =====================
async def is_member(uid):
    try:
        m = await bot.get_chat_member(CHANNEL_ID, uid)
        return m.status in ("creator", "administrator", "member") or getattr(m, "is_member", False)
    except Exception as e:
        log.warning("Проверка канала: %s", e)
        return False


class Gate(BaseMiddleware):
    async def __call__(self, handler, event, data):
        user = event.from_user
        message = event.message if isinstance(event, CallbackQuery) else event
        if message.chat.type != "private":
            return
        text = getattr(event, "text", None) or ""
        found = re.fullmatch(r"/start ref(\d{1,18})", text)
        await db.execute(
            "INSERT INTO users(id, ref_id) VALUES($1, (SELECT id FROM users WHERE id=$2 AND id<>$1)) "
            "ON CONFLICT DO NOTHING", user.id, int(found.group(1)) if found else None)
        banned = await db.fetchval("UPDATE users SET last_seen=now() WHERE id=$1 RETURNING banned", user.id)
        if banned and user.id != ADMIN_ID:
            if isinstance(event, CallbackQuery):
                await event.answer("Ваш аккаунт заблокирован", show_alert=True)
            else:
                await message.answer("⛔ Ваш аккаунт заблокирован.")
            return
        if user.id != ADMIN_ID and not await is_member(user.id):
            markup = kb([("📢 Подписаться", CHANNEL_URL)], [("✅ Проверить", "menu")])
            if isinstance(event, CallbackQuery):
                await event.answer("Сначала подпишитесь на канал проекта", show_alert=True)
            await message.answer(f"💎 Для работы с {BOT_NAME} подпишитесь на наш канал:", reply_markup=markup)
            return
        return await handler(event, data)


@dp.chat_member()
async def own_left(event: ChatMemberUpdated):
    """Отписка от своих каналов."""
    if event.new_chat_member.status not in ("left", "kicked"):
        return
    uid = event.new_chat_member.user.id
    for ads_id in (f"@{event.chat.username or ''}".lower(), str(event.chat.id)):
        await refund("own", uid, ads_id=ads_id)


dp.message.middleware(Gate())
dp.callback_query.middleware(Gate())


# ===================== ПОЛЬЗОВАТЕЛЬ =====================
@dp.message(CommandStart())
async def start(m: Message):
    await m.answer(MENU_TEXT, reply_markup=MENU)


@dp.callback_query(F.data == "menu")
async def menu(c: CallbackQuery):
    await c.answer()
    await edit(c.message, MENU_TEXT, MENU)


@dp.callback_query(F.data == "profile")
async def profile(c: CallbackQuery):
    await c.answer()
    u = await db.fetchrow("SELECT balance, subs FROM users WHERE id=$1", c.from_user.id)
    hold = await on_hold(db, c.from_user.id)
    available = max(u["balance"] - hold, Decimal(0))
    await c.message.edit_text(
        f"👤 <b>Профиль</b>\nID: <code>{c.from_user.id}</code>\n"
        f"Баланс: <b>{money(u['balance'])} USDT</b>\n"
        f"Доступно к выводу: <b>{money(available)} USDT</b>\n"
        f"В холде ({HOLD_DAYS} дня): {money(hold)} USDT\nПодписок: {u['subs']}\nМинимальный вывод: {money(MIN_WITHDRAW)} USDT",
        reply_markup=kb([("💸 Вывод на CryptoBot", "withdraw")], [("⬅️ Меню", "menu")]))


@dp.callback_query(F.data == "refs")
async def refs(c: CallbackQuery):
    await c.answer()
    uid = c.from_user.id
    count = await db.fetchval("SELECT count(*) FROM users WHERE ref_id=$1", uid)
    earned = await db.fetchval("SELECT ref_earned FROM users WHERE id=$1", uid)
    link = f"https://t.me/{(await bot.me()).username}?start=ref{uid}"
    await c.message.edit_text(
        f"👥 <b>Рефералы</b>\nВы получаете {money(REF_PERCENT)}% от заработка приглашённых.\n\n"
        f"Ваша ссылка:\n<code>{link}</code>\n\nПриглашено: {count}\nЗаработано: {money(earned)} USDT",
        reply_markup=kb([("📤 Поделиться", f"https://t.me/share/url?url={link}")], [("⬅️ Меню", "menu")]))


@dp.callback_query(F.data == "earn")
async def earn(c: CallbackQuery):
    await c.answer()
    async with locks[c.from_user.id]:
        await show_tasks(c.message, c.from_user)


@dp.callback_query((F.data == "chkall") | F.data.startswith("chk:"))
async def check(c: CallbackQuery):
    uid = c.from_user.id
    async with locks[uid]:
        page = await get_page(uid)
        targets = [t for t in page["items"] if c.data in ("chkall", f"chk:{tid(t)}")]
        if not targets:
            await c.answer("Задание устарело, нажмите «Обновить задания»", show_alert=True)
            return
        paid = closed = 0
        for task in targets:
            try:
                result = await PROVIDERS[task["provider"]][2](uid, task)
            except Exception as e:
                log.warning("check %s: %s", task["provider"], e)
                continue
            if result == "wait":
                continue
            if task["provider"] == "tgrass" and result == "paid":
                try:
                    await tgrass_offers(c.from_user)
                except Exception as e:
                    log.warning("tgrass offers: %s", e)
            if await finish_task(uid, task, result == "paid"):
                paid += 1
            else:
                closed += 1
            page["items"].remove(task)
            page["total"] -= 1
        if not paid and not closed:
            await c.answer("Подписка пока не найдена. Подпишитесь и проверьте ещё раз.", show_alert=True)
            return
        await c.answer()
        note = f"✅ Начислено <b>{money(REWARD * paid)} USDT</b>\n\n" if paid else \
               "ℹ️ Задание не оплачивается и убрано.\n\n"
        await show_tasks(c.message, c.from_user, page, note)


@dp.callback_query(F.data == "stats")
async def stats(c: CallbackQuery):
    await c.answer()
    r = await db.fetchrow("""SELECT
        (SELECT now()::date - value::timestamptz::date + 1 FROM settings WHERE key='started') AS days,
        (SELECT count(*) FROM users) AS users,
        (SELECT count(*) FROM users WHERE created::date = now()::date) AS today,
        (SELECT count(*) FROM users WHERE last_seen > now() - interval '24 hours') AS active,
        (SELECT count(*) FROM users WHERE ref_id IS NOT NULL) AS invited,
        (SELECT count(*) FROM done WHERE paid AND NOT refunded) AS tasks,
        (SELECT COALESCE(sum(reward + ref_reward), 0) FROM done WHERE paid AND NOT refunded) AS earned,
        (SELECT COALESCE(sum(amount), 0) FROM withdrawals WHERE status='paid') AS out""")
    await edit(c.message,
        f"📊 <b>Статистика {BOT_NAME}</b>\n\n"
        f"Дней с запуска — <b>{r['days']}</b>\n"
        f"Всего пользователей — <b>{r['users']}</b>\n"
        f"Новых сегодня — <b>{r['today']}</b>\n"
        f"Активных за 24 часа — <b>{r['active']}</b>\n"
        f"По приглашению — <b>{r['invited']}</b>\n\n"
        f"💰 <b>Награды</b>\n"
        f"Оплачено заданий — <b>{r['tasks']}</b>\n"
        f"Всего начислено — <b>{money(r['earned'])} USDT</b>\n\n"
        f"💸 Выведено — <b>{money(r['out'])} USDT</b>\n\n"
        f"📢 Канал новостей: {CHANNEL_ID}\n"
        f"💳 Канал выплат: {PAYOUT_CHANNEL}",
        kb([("📢 Новости", CHANNEL_URL), ("💳 Выплаты", PAYOUT_URL)], [("⬅️ Меню", "menu")]))


# ===================== ВЫВОД =====================
def admin_kb(wid):
    return kb([("✅ Подтвердить", f"ok:{wid}"), ("❌ Отклонить", f"no:{wid}")])


@dp.callback_query(F.data == "withdraw")
async def withdraw(c: CallbackQuery):
    uid = c.from_user.id
    async with locks[uid]:
        async with db.acquire() as con, con.transaction():
            balance = await con.fetchval("SELECT balance FROM users WHERE id=$1 FOR UPDATE", uid)
            active = await con.fetchval(
                "SELECT 1 FROM withdrawals WHERE user_id=$1 AND status IN ('pending','approved')", uid)
            if active:
                await c.answer("У вас уже есть заявка в обработке", show_alert=True)
                return
            hold = await on_hold(con, uid)
            balance = max(balance - hold, Decimal(0))
            if balance < MIN_WITHDRAW:
                await c.answer(f"Минимум {money(MIN_WITHDRAW)} USDT. Доступно {money(balance)} USDT, "
                               f"в холде {money(hold)} USDT", show_alert=True)
                return
            balance = balance.quantize(Decimal("0.01"), rounding=ROUND_DOWN)
            await con.execute("UPDATE users SET balance=balance-$2 WHERE id=$1", uid, balance)
            wid = await con.fetchval(
                "INSERT INTO withdrawals(user_id,amount) VALUES($1,$2) RETURNING id", uid, balance)
    await c.answer()
    await c.message.edit_text(f"⏳ Заявка №{wid} на {money(balance)} USDT отправлена админу.", reply_markup=BACK)
    name = html.escape(c.from_user.full_name)
    try:
        await bot.send_message(
            ADMIN_ID, f"💸 Заявка №{wid}\n<a href='tg://user?id={uid}'>{name}</a> "
                      f"(<code>{uid}</code>)\nСумма: <b>{money(balance)} USDT</b>", reply_markup=admin_kb(wid))
    except Exception as e:
        log.error("Админ не получил заявку %s (напишите боту /start): %s", wid, e)


@dp.callback_query(F.data.regexp(r"^(ok|no):\d+$"), F.from_user.id == ADMIN_ID)
async def decide(c: CallbackQuery):
    action, wid = c.data.split(":")
    wid = int(wid)
    if action == "ok":
        row = await db.fetchrow(
            "UPDATE withdrawals SET status='approved' WHERE id=$1 AND status IN ('pending','approved') "
            "RETURNING amount", wid)
        if not row:
            await c.answer("Заявка уже закрыта", show_alert=True)
            return
        await c.answer()
        debt = await db.fetchval(
            "SELECT u.balance FROM users u JOIN withdrawals w ON w.user_id=u.id WHERE w.id=$1", wid)
        if debt < 0:
            await c.message.answer(
                f"⚠️ После заявки были отписки, долг пользователя {money(-debt)} USDT. Лучше нажать «Отклонить».")
        await c.message.answer(
            f"Заявка #{wid} на {money(row['amount'])} USDT. Ответьте на это сообщение ссылкой на чек.",
            reply_markup=ForceReply())
        return
    async with db.acquire() as con, con.transaction():
        row = await con.fetchrow(
            "UPDATE withdrawals SET status='rejected' WHERE id=$1 AND status IN ('pending','approved') "
            "RETURNING user_id, amount", wid)
        if row:
            await con.execute("UPDATE users SET balance=balance+$2 WHERE id=$1",
                              row["user_id"], row["amount"])
    if not row:
        await c.answer("Заявка уже закрыта", show_alert=True)
        return
    await c.answer("Отклонено")
    await c.message.edit_text(f"❌ Заявка №{wid} отклонена, деньги возвращены на баланс.")
    try:
        await bot.send_message(row["user_id"],
                               f"❌ Заявка на вывод {money(row['amount'])} USDT отклонена. Сумма возвращена на баланс.")
    except Exception as e:
        log.warning("Не удалось уведомить: %s", e)


# ===================== АДМИН-ПАНЕЛЬ =====================
admin_state = {}
background = set()
IS_ADMIN = F.from_user.id == ADMIN_ID
ADMIN_MENU = kb([("📊 Сводка", "adm:info"), ("👤 Пользователь", "adm:user")],
                [("📢 Каналы в заданиях", "adm:chans")],
                [("📣 Рассылка", "adm:cast")])
CANCEL = kb([("✖️ Отмена", "adm:cancel")])


async def user_card(uid):
    u = await db.fetchrow("SELECT balance, subs, banned FROM users WHERE id=$1", uid)
    if not u:
        return "Пользователь не найден.", ADMIN_MENU
    refs = await db.fetchval("SELECT count(*) FROM users WHERE ref_id=$1", uid)
    out = await db.fetchval(
        "SELECT COALESCE(sum(amount),0) FROM withdrawals WHERE user_id=$1 AND status='paid'", uid)
    text = (f"👤 <code>{uid}</code>\nБаланс: <b>{money(u['balance'])} USDT</b>\n"
            f"В холде: {money(await on_hold(db, uid))} USDT\nПодписок: {u['subs']}\n"
            f"Рефералов: {refs}\nВыведено: {money(out)} USDT\nБан: {'да' if u['banned'] else 'нет'}")
    return text, kb([("💰 Изменить баланс", f"adm:bal:{uid}")],
                    [("✅ Разбанить" if u["banned"] else "⛔ Забанить", f"adm:ban:{uid}")],
                    [("⬅️ Админка", "adm:cancel")])


@dp.message(IS_ADMIN, F.text == "/admin")
async def admin(m: Message):
    admin_state.clear()
    await m.answer("🛠 <b>Админ-панель</b>", reply_markup=ADMIN_MENU)


async def channels_card():
    rows, lines = [], []
    for chat, _ in OWN_CHANNELS:
        count = await db.fetchval(
            "SELECT count(*) FROM done WHERE provider='own' AND ads_id=$1 AND paid AND NOT refunded", str(chat))
        lines.append(f"{chat} — подписок: {count}")
        rows.append([(f"🗑 Удалить {chat}", f"adm:chdel:{chat}")])
    rows += [[("➕ Добавить канал", "adm:chadd")], [("⬅️ Админка", "adm:cancel")]]
    return "📢 <b>Каналы в заданиях</b>\n\n" + ("\n".join(lines) or "Пока пусто."), kb(*rows)


async def add_channel(text):
    found = re.fullmatch(r"(?:@|(?:https://)?t\.me/)?([A-Za-z]\w{3,31})/?", text, re.ASCII)
    if not found:
        return "Нужен юзернейм, например @my_channel"
    name = found.group(1).lower()
    chat = f"@{name}"
    if any(str(c).lower() == chat for c, _ in OWN_CHANNELS):
        return f"{chat} уже в заданиях."
    if chat == CHANNEL_ID.lower():
        return "Это канал проекта: на него и так все подписаны."
    try:
        info = await bot.get_chat(chat)
        me = await bot.get_chat_member(chat, bot.id)
    except Exception as e:
        return f"Не вижу {chat}. Добавьте бота админом и повторите. ({html.escape(str(e))})"
    if info.type not in ("channel", "supergroup") or me.status != "administrator":
        return f"Сделайте бота админом в канале {chat} и повторите."
    url = f"https://t.me/{name}"
    await db.execute("INSERT INTO own_channels VALUES($1,$2) ON CONFLICT DO NOTHING", chat, url)
    OWN_CHANNELS.append((chat, url))
    return f"✅ {chat} добавлен в задания."


async def broadcast(chat_id, message_id):
    ok = fail = 0
    for r in await db.fetch("SELECT id FROM users WHERE NOT banned"):
        try:
            try:
                await bot.copy_message(r["id"], chat_id, message_id)
            except TelegramRetryAfter as e:
                await asyncio.sleep(e.retry_after)
                await bot.copy_message(r["id"], chat_id, message_id)
            ok += 1
        except Exception:
            fail += 1
        await asyncio.sleep(0.05)
    await bot.send_message(ADMIN_ID, f"📣 Рассылка завершена. Доставлено: {ok}, не доставлено: {fail}.")


@dp.callback_query(IS_ADMIN, F.data.startswith("adm:"))
async def admin_click(c: CallbackQuery):
    _, action, *arg = c.data.split(":")
    await c.answer()
    if action == "send":
        message_id = admin_state.pop("cast", None)
        if not message_id:
            await edit(c.message, "Эта рассылка уже запущена или отменена.", ADMIN_MENU)
            return
        await edit(c.message, "📣 Рассылка запущена.", ADMIN_MENU)
        task = asyncio.create_task(broadcast(c.message.chat.id, message_id))
        background.add(task)
        task.add_done_callback(background.discard)
        return
    admin_state.clear()
    if action == "cancel":
        await edit(c.message, "🛠 <b>Админ-панель</b>", ADMIN_MENU)
    elif action == "info":
        r = await db.fetchrow("""SELECT
            (SELECT count(*) FROM users) AS users,
            (SELECT count(*) FROM users WHERE banned) AS banned,
            (SELECT count(*) FROM waiting) AS waiting,
            (SELECT COALESCE(sum(balance),0) FROM users) AS balances,
            (SELECT count(*) FROM withdrawals WHERE status IN ('pending','approved')) AS pending""")
        await edit(c.message,
                   f"Пользователей: {r['users']}\nЗабанено: {r['banned']}\nЖдут заданий: {r['waiting']}\n"
                   f"Балансы всех: {money(r['balances'])} USDT\nОткрытых заявок: {r['pending']}", ADMIN_MENU)
    elif action == "chans":
        await edit(c.message, *await channels_card())
    elif action == "chadd":
        admin_state["mode"] = "chan"
        await edit(c.message, "Сначала добавьте бота админом в канал, потом пришлите его @юзернейм.", CANCEL)
    elif action == "chdel":
        await db.execute("DELETE FROM own_channels WHERE chat=$1", arg[0])
        OWN_CHANNELS[:] = [(chat, url) for chat, url in OWN_CHANNELS if str(chat) != arg[0]]
        await edit(c.message, *await channels_card())
    elif action == "user":
        admin_state["mode"] = "user"
        await edit(c.message, "Пришлите ID пользователя.", CANCEL)
    elif action == "cast":
        admin_state["mode"] = "cast"
        await edit(c.message, "Пришлите сообщение для рассылки (текст, фото или видео).", CANCEL)
    elif action == "bal":
        admin_state.update(mode="bal", uid=int(arg[0]))
        await edit(c.message, "Пришлите сумму: 0.5 чтобы добавить, -0.5 чтобы списать.", CANCEL)
    elif action == "ban":
        uid = int(arg[0])
        await db.execute("UPDATE users SET banned = NOT banned WHERE id=$1", uid)
        await edit(c.message, *await user_card(uid))


@dp.message(IS_ADMIN, lambda m: "mode" in admin_state and not m.reply_to_message)
async def admin_input(m: Message):
    mode = admin_state["mode"]
    text = (m.text or "").strip()
    if mode == "cast":
        admin_state.clear()
        admin_state["cast"] = m.message_id
        await m.answer("Отправить это всем?", reply_markup=kb([("✅ Отправить", "adm:send")],
                                                             [("✖️ Отмена", "adm:cancel")]))
        return
    if mode == "chan":
        admin_state.clear()
        result = await add_channel(text)
        card, markup = await channels_card()
        await m.answer(f"{result}\n\n{card}", reply_markup=markup)
        return
    if mode == "user":
        if not text.isdigit() or len(text) > 18:
            await m.answer("Нужен числовой ID.", reply_markup=CANCEL)
            return
        uid = int(text)
    else:
        try:
            amount = Decimal(text.replace(",", "."))
            if not amount.is_finite() or abs(amount) > 100000:
                raise InvalidOperation
        except InvalidOperation:
            await m.answer("Нужна сумма, например 0.5 или -0.5", reply_markup=CANCEL)
            return
        uid = admin_state["uid"]
        await db.execute("UPDATE users SET balance=balance+$2 WHERE id=$1",
                         uid, amount.quantize(Decimal("0.00001")))
    admin_state.clear()
    card, markup = await user_card(uid)
    await m.answer(card, reply_markup=markup)


@dp.message(F.from_user.id == ADMIN_ID, F.reply_to_message, F.text)
async def send_check(m: Message):
    found = re.search(r"#(\d+)", m.reply_to_message.text or "")
    link = m.text.strip()
    if not found:
        return
    if not re.fullmatch(r"https://t\.me/\S+", link):
        await m.answer("Нужна ссылка вида https://t.me/... Ответьте на то же сообщение ещё раз.")
        return
    wid = int(found.group(1))
    row = await db.fetchrow(
        "SELECT user_id, amount FROM withdrawals WHERE id=$1 AND status='approved'", wid)
    if not row:
        await m.answer("Эта заявка уже закрыта.")
        return
    try:
        await bot.send_message(
            row["user_id"], f"✅ Успешный вывод {money(row['amount'])} USDT!\nСсылка на чек: {html.escape(link)}",
            reply_markup=kb([("🎁 Получить чек", link)]))
    except Exception as e:
        await m.answer(f"Не удалось отправить пользователю: {html.escape(str(e))}")
        return
    await db.execute("UPDATE withdrawals SET status='paid', link=$2 WHERE id=$1", wid, link)
    await m.answer(f"Чек по заявке №{wid} отправлен.")
    try:
        await bot.send_message(
            PAYOUT_CHANNEL, f"💸 Пользователь вывел из {BOT_USERNAME} <b>{money(row['amount'])} $</b>\n"
                            f"Наш канал {CHANNEL_ID}")
    except Exception as e:
        await m.answer(f"⚠️ В канал выплат не отправилось: {html.escape(str(e))}")


@dp.message(F.from_user.id == ADMIN_ID, F.text == "/api")
async def api_test(m: Message):
    """Проверка всех сервисов: сколько заданий и что ответил каждый."""
    hosts = {"piarflow": "piarflow.com", "trafsly": "api.trafsly.com", "mgram": "api.mgram.biz", "tgrass": "tgrass.space"}
    for name, (key, get, _) in PROVIDERS.items():
        if name not in hosts:
            continue
        if not key:
            await m.answer(f"{name}: ключ не задан")
            continue
        LAST.pop(hosts[name], None)
        try:
            result = f"заданий: {len(await get(m.from_user, []))}"
        except Exception as e:
            result = f"ОШИБКА {type(e).__name__}: {str(e)[:300]}"
        raw = LAST.get(hosts[name], "ответа нет")
        await m.answer(f"<b>{name}</b> — {html.escape(result)}\n<code>{html.escape(raw)}</code>")


@dp.message()
async def other(m: Message):
    await m.answer(MENU_TEXT, reply_markup=MENU)


async def main():
    global http
    await init_db()
    await load_channels()
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as http:
        await start_webhooks()
        notifier = asyncio.create_task(notify_loop())
        await bot.delete_webhook()
        await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
