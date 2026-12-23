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
from decimal import ROUND_DOWN, Decimal

import aiohttp
import asyncpg
from aiohttp import web
from aiogram import BaseMiddleware, Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, ForceReply, InlineKeyboardButton, InlineKeyboardMarkup, Message

# ===================== НАСТРОЙКИ =====================
BOT_TOKEN = "8852402958:AAFSRwT8opVM8BNOuwVq42cNFUuMRAZCTec"
ADMIN_ID = 8698662234                      # ваш Telegram ID
CHANNEL_ID = "@velrum_money"              # канал проекта (бот должен быть в нём админом)
CHANNEL_URL = "https://t.me/velrum_money"
DATABASE_URL = "postgresql://neondb_owner:npg_W68skquPXcxb@ep-withered-wind-bny6jwth-pooler.c-10.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require"

PIARFLOW_KEY = "mOJzZIJQpW3X4oCDRp89M4RVmH2_gSpE"            # API key бота; пусто "8852402958:AAFSRwT8opVM8BNOuwVq42cNFUuMRAZCTec" = отключить
TRAFSLY_KEY = "at_8fa4468b622f89c798acc9581dc78c7f"              # токен вида at_...
MGRAM_KEY = "mOJzZIJQpW3X4oCDRp89M4RVmH2_gSpE"

REWARD = Decimal("0.005")                 # $ за 1 подписку
REF_PERCENT = Decimal("15")               # % пригласившему (сверху, не из заработка друга)
HOLD_DAYS = 2                             # отписался раньше - списываем
MIN_WITHDRAW = Decimal("1.00")            # $ минимальный вывод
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
    """0.00500 -> 0.005"""
    text = f"{x:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def kb(*rows):
    """kb([("Текст", "callback или https://ссылка")], ...)"""
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text=t, url=d) if d.startswith(("http", "tg://"))
        else InlineKeyboardButton(text=t, callback_data=d)
        for t, d in row] for row in rows])


MENU = kb([("💰 Заработать", "earn")], [("👤 Профиль", "profile")], [("👥 Рефералы", "refs")])
BACK = kb([("⬅️ Меню", "menu")])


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
    """)


async def finish_task(uid, task, pay: bool) -> bool:
    """Закрывает задание. True, если деньги начислены (только один раз за ссылку)."""
    ads_id = str(task.get("ads_id") or task.get("id") or "")
    async with db.acquire() as c, c.transaction():
        new = await c.fetchval(
            "INSERT INTO done(user_id,link,paid,provider,ads_id,reward) VALUES($1,$2,$3,$4,$5,$6) "
            "ON CONFLICT DO NOTHING RETURNING 1",
            uid, task["link"], pay, task["provider"], ads_id, REWARD if pay else Decimal(0))
        await c.execute("DELETE FROM current_task WHERE user_id=$1", uid)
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
async def post(url, headers, body):
    async with http.post(url, headers=headers, json=body) as r:
        data = await r.json(content_type=None)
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


PROVIDERS = {  # порядок = приоритет
    "piarflow": (PIARFLOW_KEY, get_piarflow, check_piarflow),
    "trafsly": (TRAFSLY_KEY, get_trafsly, check_trafsly),
    "mgram": (MGRAM_KEY, get_mgram, check_mgram),
}


async def next_task(user):
    done = [r["link"] for r in await db.fetch(
        "SELECT link FROM done WHERE user_id=$1 ORDER BY created", user.id)]
    for name, (key, get, _) in PROVIDERS.items():
        if not key:
            continue
        try:
            for task in await get(user, done):
                # боты в задачах не нужны: только каналы
                if task.get("type") == "bot" or task["link"] in done:
                    continue
                task["provider"] = name
                await db.execute(
                    "INSERT INTO current_task VALUES($1,$2) "
                    "ON CONFLICT(user_id) DO UPDATE SET data=$2", user.id, json.dumps(task))
                return task
        except Exception as e:
            log.warning("%s: %s", name, e)
    return None


async def show_task(message: Message, user, prefix=""):
    task = await next_task(user)
    if not task:
        await message.edit_text(prefix + NO_TASKS, reply_markup=BACK)
        return
    await message.edit_text(
        f"{prefix}📢 Подпишитесь на канал и нажмите «Проверить».\nНаграда: <b>${money(REWARD)}</b>",
        reply_markup=kb([("➕ Подписаться", task["link"])],
                        [("✅ Проверить", "check")], [("⬅️ Меню", "menu")]))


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
        await bot.send_message(uid, f"⚠️ Вы отписались от канала раньше {HOLD_DAYS} дней. Списано ${money(total)}.")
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


async def start_webhooks():
    base = f"/wh/{WEBHOOK_SECRET}"
    app = web.Application()

    async def alive(request):             # сюда стучится UptimeRobot
        return web.Response(text="OK")

    app.router.add_get("/", alive)
    app.router.add_post(f"{base}/piarflow", hook_piarflow)
    app.router.add_post(f"{base}/trafsly", hook_trafsly)
    app.router.add_post(f"{base}/mgram", hook_mgram)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", WEB_PORT).start()
    log.info("Веб-сервер запущен на порту %s", WEB_PORT)
    if not PUBLIC_URL:
        log.warning("Нет адреса Render: отписки НЕ отслеживаются!")
        return
    log.info("PiarFlow: %s%s/piarflow", PUBLIC_URL, base)
    log.info("Trafsly: %s%s/trafsly", PUBLIC_URL, base)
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
        if user.id != ADMIN_ID and not await is_member(user.id):
            markup = kb([("📢 Подписаться", CHANNEL_URL)], [("✅ Проверить", "menu")])
            if isinstance(event, CallbackQuery):
                await event.answer("Сначала подпишитесь на канал проекта", show_alert=True)
            await message.answer("Для работы с ботом подпишитесь на канал проекта:", reply_markup=markup)
            return
        return await handler(event, data)


dp.message.middleware(Gate())
dp.callback_query.middleware(Gate())


# ===================== ПОЛЬЗОВАТЕЛЬ =====================
@dp.message(CommandStart())
async def start(m: Message):
    await m.answer("👋 Добро пожаловать! Подписывайтесь на каналы и получайте $.", reply_markup=MENU)


@dp.callback_query(F.data == "menu")
async def menu(c: CallbackQuery):
    await c.answer()
    await c.message.edit_text("Главное меню:", reply_markup=MENU)


@dp.callback_query(F.data == "profile")
async def profile(c: CallbackQuery):
    await c.answer()
    u = await db.fetchrow("SELECT balance, subs FROM users WHERE id=$1", c.from_user.id)
    await c.message.edit_text(
        f"👤 <b>Профиль</b>\nID: <code>{c.from_user.id}</code>\n"
        f"Баланс: <b>${money(u['balance'])}</b>\nПодписок: {u['subs']}\nМинимальный вывод: ${money(MIN_WITHDRAW)}",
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
        f"Ваша ссылка:\n<code>{link}</code>\n\nПриглашено: {count}\nЗаработано: ${money(earned)}",
        reply_markup=kb([("📤 Поделиться", f"https://t.me/share/url?url={link}")], [("⬅️ Меню", "menu")]))


@dp.callback_query(F.data == "earn")
async def earn(c: CallbackQuery):
    await c.answer()
    async with locks[c.from_user.id]:
        await show_task(c.message, c.from_user)


@dp.callback_query(F.data == "check")
async def check(c: CallbackQuery):
    uid = c.from_user.id
    async with locks[uid]:
        raw = await db.fetchval("SELECT data FROM current_task WHERE user_id=$1", uid)
        if not raw:
            await c.answer("Задание устарело, нажмите «Заработать»", show_alert=True)
            return
        task = json.loads(raw)
        try:
            result = await PROVIDERS[task["provider"]][2](uid, task)
        except Exception as e:
            log.warning("check %s: %s", task["provider"], e)
            await c.answer("Сервис временно недоступен, попробуйте чуть позже", show_alert=True)
            return
        if result == "wait":
            await c.answer("Подписка не найдена. Подпишитесь и проверьте ещё раз.", show_alert=True)
            return
        paid = await finish_task(uid, task, result == "paid")
        await c.answer()
        await show_task(c.message, c.from_user,
                        f"✅ Начислено ${money(REWARD)}\n\n" if paid else "ℹ️ Это задание не оплачивается.\n\n")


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
            if balance < MIN_WITHDRAW:
                await c.answer(f"Минимальный вывод ${money(MIN_WITHDRAW)}. У вас ${money(balance)}", show_alert=True)
                return
            balance = balance.quantize(Decimal("0.01"), rounding=ROUND_DOWN)
            await con.execute("UPDATE users SET balance=balance-$2 WHERE id=$1", uid, balance)
            wid = await con.fetchval(
                "INSERT INTO withdrawals(user_id,amount) VALUES($1,$2) RETURNING id", uid, balance)
    await c.answer()
    await c.message.edit_text(f"⏳ Заявка №{wid} на ${money(balance)} отправлена админу.", reply_markup=BACK)
    name = html.escape(c.from_user.full_name)
    try:
        await bot.send_message(
            ADMIN_ID, f"💸 Заявка №{wid}\n<a href='tg://user?id={uid}'>{name}</a> "
                      f"(<code>{uid}</code>)\nСумма: <b>${money(balance)}</b>", reply_markup=admin_kb(wid))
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
                f"⚠️ После заявки были отписки, долг пользователя ${money(-debt)}. Лучше нажать «Отклонить».")
        await c.message.answer(
            f"Заявка #{wid} на ${money(row['amount'])}. Ответьте на это сообщение ссылкой на чек.",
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
                               f"❌ Заявка на вывод ${money(row['amount'])} отклонена. Сумма возвращена на баланс.")
    except Exception as e:
        log.warning("Не удалось уведомить: %s", e)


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
            row["user_id"], f"✅ Успешный вывод ${money(row['amount'])}!\nСсылка на чек: {html.escape(link)}",
            reply_markup=kb([("🎁 Получить чек", link)]))
    except Exception as e:
        await m.answer(f"Не удалось отправить пользователю: {html.escape(str(e))}")
        return
    await db.execute("UPDATE withdrawals SET status='paid', link=$2 WHERE id=$1", wid, link)
    await m.answer(f"Чек по заявке №{wid} отправлен.")


@dp.message()
async def other(m: Message):
    await m.answer("Главное меню:", reply_markup=MENU)


async def main():
    global http
    await init_db()
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as http:
        await start_webhooks()
        await bot.delete_webhook()
        await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
