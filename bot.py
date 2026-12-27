import asyncio
import hashlib
import hmac
import html
import json
import logging
import os
import random
import re
import time
from collections import defaultdict
from datetime import datetime
from html import escape
from pathlib import Path
from decimal import ROUND_DOWN, Decimal, InvalidOperation
from types import SimpleNamespace

import aiohttp
import asyncpg
from aiohttp import web
from aiogram import BaseMiddleware, Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.filters import Command, CommandStart
from aiogram.types import BufferedInputFile, FSInputFile, InlineKeyboardButton as Btn
from aiogram.types import CallbackQuery, ChatMemberUpdated, ForceReply, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, Message, ReplyKeyboardMarkup

# ===================== НАСТРОЙКИ =====================
BOT_TOKEN = "8852402958:AAFSRwT8opVM8BNOuwVq42cNFUuMRAZCTec"
ADMIN_ID = 8698662234                      # ваш Telegram ID
CHANNEL_ID = "@velrum_money"              # канал проекта (бот должен быть в нём админом)
CHANNEL_URL = "https://t.me/velrum_money"
DATABASE_URL = "postgresql://neondb_owner:npg_W68skquPXcxb@ep-withered-wind-bny6jwth-pooler.c-10.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require"

PIARFLOW_KEY = "mOJzZIJQpW3X4oCDRp89M4RVmH2_gSpE"            # пусто "" = отключить
TRAFSLY_KEY = "at_8fa4468b622f89c798acc9581dc78c7f"              # токен вида at_...
MGRAM_KEY = "7f887940952acdb06a96361c334edc753f006814e32cbe2cb299a429bfe6d072"
TGRASS_KEY = ""                           # API-ключ из @tgrassbot, пусто = отключено

REWARD = Decimal("0.008")                 # USDT за 1 задание
REF_PERCENT = Decimal("15")               # % пригласившему (сверху, не из заработка друга)
HOLD_HOURS = 24                           # холд на вывод и срок штрафа за отписку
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
# ===================== ВТОРОЙ БОТ (BLACKFLOW) =====================
BOT2_TOKEN = "9236776218:AAHcPULRdaCeGnghhCAdieNIgLf-kTrx_Qc"
BOT2_ADMIN_ID = 8698662234
BOT2_PRICE = "5$"
# ==================================================================
# ===================== ТРЕТИЙ БОТ (SNOVTEAM) =====================
SNOV_TOKEN = "9173222609:AAF7cfPp-i14uH_kOnhfqAnRwxjU8C-pj98"                           # вставьте токен третьего бота
SNOV_ADMIN_ID = 8698662234
SNOV_CHANNEL = "@SnovTeam"                # бот должен быть в нём админом
SNOV_GOAL = 100                           # скриншотов до заявки на вывод
SNOV_HELP = (
    "🔗 <b>Что нужно делать?</b>\n\n"

    "1. Заходишь в TikTok и ищешь видео по словам: "
    "«чаттинг», «чаттинг обучение».\n\n"

    "2. Оставляешь комментарии под этими видео, например:\n\n"

    "Топ тима @ShovTeam\n"
    "Роскошная тима @ShovTeam\n"
    "Научат здесь @ShovTeam\n\n"

    "3. Также очень важно отвечать на комментарии "
    "с тегом @ShovTeam примерными сообщениями:\n\n"

    "1. Помогли, спасибо\n"
    "2. Работаю, лютые\n"
    "3. Лучшая тима, спасибо\n"
    "4. Лучшие ребята\n\n"

    "Лайкать свои комментарии.\n"
    "Лайкать комментарии коллег с @ShovTeam.\n"
    "Делать скрин каждого комментария.\n\n"

    "Выплата к 00:00 по МСК.\n\n"

    "💲 <b>Чем больше комментариев, тем выше выплата!</b> 💲"
)
# ================================================================
# ===================== ЧЕТВЁРТЫЙ БОТ =====================
BOT4_TOKEN = "9109381371:AAFbzhwqC2UagATXJAgcIAaHSLEJyrc84qg"                           # вставьте токен
BOT4_ADMIN_ID = 8698662234
BOT4_TITLE = "BLACKFLOW"
BOT4_SUBTITLE = "BLACKFLOW"
BOT4_CHANNEL = "@blackflowperexod"                         # "@канал" для обязательной подписки, "" = без неё
BOT4_GOAL = 100                           # скриншотов до заявки
# ваш текст инструкции между тройными кавычками
BOT4_HELP = (
    "Привет, на связи Winikson! ❗️\n\n"
    "🔗 <b>Что нужно делать?</b>\n\n"
    "1. Заходишь в TikTok и ищешь видео по хэштэгу: «чаттинг», «чаттинг обучение».\n\n"
    "2. Оставляешь комментарии под этими видео, например:\n\n"
    "Топ тима @blackflowperexod\n"
    "Роскошная тима @blackflowperexod\n"
    "Научат здесь @blackflowperexod\n\n"
    "3. Также очень важно отвечать на комментарии с тегом @blackflowperexod примерными сообщениями:\n\n"
    "1. Помогли, спасибо\n"
    "2. Работаю, лютые\n"
    "3. Лучшая тима, спасибо\n"
    "4. Лучшие ребята\n\n"
    "🔥 <b>ВАЖНЫЕ ПРАВИЛА:</b>\n\n"
    "ПЕРЕД НАЧАЛОМ РАБОТЫ С ТИК ТОКОМ ОТПРАВЬТЕ + С ТЕКСТОМ ТТ ТИПА (ТТ +) В ЧАТ КОМАНДЫ ЗАЯВКА В ТИМУ\n\n"
    "Минимум 100 комментариев.\n"
    "Лайкать свои комментарии.\n"
    "Не более 3-х комментариев на видео.\n"
    "Лайкать комментарии коллег с @blackflowperexod.\n"
    "Делать скрин каждого комментария.\n\n"
    "Выплата к 00:00 по МСК.\n\n"
    "💲 <b>Чем больше комментариев, тем выше выплата!</b> 💲\n\n"
    "Скриншоты отправлять в бота\n"
    "<b>тут/Отчетность/Выплаты</b>"
)
#=========================================================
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


STYLES = {"✅": "success", "❌": "danger", "🗑": "danger", "⛔": "danger", "✖": "danger", "⬅": "danger",
          "🎯": "primary", "💸": "primary", "➕": "primary"}


def paint(text):
    return next((v for k, v in STYLES.items() if text.startswith(k)), "primary")


def button(text, data):
    kind = "url" if data.startswith(("http", "tg://")) else "callback_data"
    style = paint(text)
    return InlineKeyboardButton(text=text, style=style, **{kind: data})


def kb(*rows):
    """kb([("Текст", "callback или https://ссылка")], ...)"""
    return InlineKeyboardMarkup(inline_keyboard=[[button(t, d) for t, d in row] for row in rows])


# постоянное меню внизу экрана
BOTTOM = ReplyKeyboardMarkup(resize_keyboard=True, is_persistent=True, keyboard=[
    [KeyboardButton(text="🎯 Задания", style="primary")],
    [KeyboardButton(text="👤 Профиль"), KeyboardButton(text="👥 Друзья")],
    [KeyboardButton(text="📊 Статистика"), KeyboardButton(text="🏠 Меню")]])


MENU = kb([("🎯 Выполнять задания", "earn")],
          [("👤 Профиль", "profile"), ("👥 Друзья", "refs")],
          [("📊 Статистика", "stats"), ("❓ Как это работает", "help")],
          [("📢 Новости", CHANNEL_URL), ("💳 Выплаты", PAYOUT_URL)])
BACK = kb([("⬅️ Меню", "menu")])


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
    text = (f"{note}🎯 <b>ЗАДАНИЯ</b>  •  осталось {page['total']}\n\n"
            f"<blockquote>💰 За задание: <b>{money(REWARD)} USDT</b>\n"
            f"📈 На этой странице: <b>{money(REWARD * len(items))} USDT</b></blockquote>\n"
            f"<b>1.</b> Нажмите кнопку с каналом и подпишитесь\n"
            f"<b>2.</b> Нажмите «✅ Проверить»\n\n"
            f"⏳ Сохраняй подписку <b>{HOLD_HOURS} часа</b>, иначе {money(REWARD)} USDT спишется.")
    rows = [[(f"➕ {i}. {BOT_NAME} +{money(REWARD)}", t["link"]), ("✅ Проверить", f"chk:{tid(t)}")]
            for i, t in enumerate(items, 1)]
    rows += [[("✅ Проверить все", "chkall")],
             [("↻ Обновить", "earn"), ("⬅️ Меню", "menu")]]
    await edit(message, text, kb(*rows))


# ===================== ХОЛД =====================
async def on_hold(con, uid):
    """Начисления моложе HOLD_HOURS (свои и реферальные) пока нельзя вывести."""
    return await con.fetchval(
        "SELECT COALESCE((SELECT sum(reward) FROM done WHERE user_id=$1 AND paid AND NOT refunded "
        "AND created > now() - make_interval(hours => $2)), 0) + "
        "COALESCE((SELECT sum(ref_reward) FROM done WHERE ref_id=$1 AND NOT refunded "
        "AND created > now() - make_interval(hours => $2)), 0)", uid, HOLD_HOURS)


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
    """Списывает награду, если отписка случилась раньше HOLD_HOURS. Повторно не списывает."""
    async with db.acquire() as c, c.transaction():
        rows = await c.fetch(
            "UPDATE done SET refunded=true WHERE user_id=$1 AND provider=$2 AND paid AND NOT refunded "
            "AND (link=$3 OR ads_id=$4) AND created > now() - make_interval(hours => $5) "
            "RETURNING reward, ref_id, ref_reward", uid, provider, link, ads_id, HOLD_HOURS)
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
        await bot.send_message(uid, f"⚠️ Вы отписались от канала раньше {HOLD_HOURS} часов. Списано {money(total)} USDT.")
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
    app = web.Application(client_max_size=10 * 1024 ** 2)

    async def alive(request):             # сюда стучится UptimeRobot
        return web.Response(text="OK")

    app.router.add_get("/", alive)
    app.router.add_post(f"{base}/piarflow", hook_piarflow)
    app.router.add_post(f"{base}/trafsly", hook_trafsly)
    app.router.add_post(f"{base}/mgram", hook_mgram)
    app.router.add_post(f"{base}/tgrass", hook_tgrass)
    await wallet.setup(app, db, PUBLIC_URL)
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
            markup = kb([("📢 Подписаться", CHANNEL_URL)], [("✅ Я подписался", "joined")])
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
async def menu_text(uid):
    balance = await db.fetchval("SELECT balance FROM users WHERE id=$1", uid)
    return (f"💎 <b>{BOT_NAME}</b>\n\n"
            f"<blockquote>💰 Ваш баланс: <b>{money(balance)} USDT</b></blockquote>\n"
            f"Выполняйте задания, приглашайте друзей и выводите <b>USDT</b> на CryptoBot.\n\n"
            f"👇 Выберите раздел:")


async def welcome(message: Message, user):
    await message.answer(f"👋 Добро пожаловать в <b>{BOT_NAME}</b>!", reply_markup=BOTTOM)
    await message.answer(await menu_text(user.id), reply_markup=MENU)


@dp.message(CommandStart())
async def start(m: Message):
    await welcome(m, m.from_user)


@dp.callback_query(F.data == "joined")
async def joined(c: CallbackQuery):
    await c.answer("✅ Подписка подтверждена")
    await welcome(c.message, c.from_user)


@dp.callback_query(F.data == "menu")
async def menu(c: CallbackQuery):
    await c.answer()
    await edit(c.message, await menu_text(c.from_user.id), MENU)


@dp.message(F.text.in_({"🎯 Задания", "👤 Профиль", "👥 Друзья", "📊 Статистика", "🏠 Меню"}))
async def bottom_menu(m: Message):
    if m.from_user.id == ADMIN_ID:
        admin_state.clear()
    handler = {"🎯 Задания": earn, "👤 Профиль": profile, "👥 Друзья": refs,
               "📊 Статистика": stats, "🏠 Меню": menu}[m.text]
    sent = await m.answer("⏳ Загружаю…")

    async def skip(*args, **kwargs):
        pass

    await handler(SimpleNamespace(message=sent, from_user=m.from_user, answer=skip))


@dp.callback_query(F.data == "help")
async def help_screen(c: CallbackQuery):
    await c.answer()
    await edit(c.message,
        f"❓ <b>КАК ЭТО РАБОТАЕТ</b>\n\n"
        f"<blockquote>1️⃣ Подпишитесь на канал из заданий\n"
        f"2️⃣ Нажмите «Проверить» и получите <b>{money(REWARD)} USDT</b>\n"
        f"3️⃣ Через {HOLD_HOURS} часа деньги можно вывести\n"
        f"4️⃣ Минимальный вывод: <b>{money(MIN_WITHDRAW)} USDT</b></blockquote>\n"
        f"👥 За друзей вы получаете <b>{money(REF_PERCENT)}%</b> от их заработка.\n\n"
        f"⚠️ Отписка раньше {HOLD_HOURS} часов — награда списывается.",
        kb([("🎯 К заданиям", "earn")], [("⬅️ Меню", "menu")]))


@dp.callback_query(F.data == "profile")
async def profile(c: CallbackQuery):
    await c.answer()
    uid = c.from_user.id
    u = await db.fetchrow("SELECT balance, subs FROM users WHERE id=$1", uid)
    hold = await on_hold(db, uid)
    available = max(u["balance"] - hold, Decimal(0))
    percent = min(int(available * 100 / MIN_WITHDRAW), 100)
    bar = "🟩" * (percent // 10) + "⬜" * (10 - percent // 10)
    await edit(c.message,
        f"👤 <b>ПРОФИЛЬ</b>\n\n"
        f"<blockquote>🆔 <code>{uid}</code>\n"
        f"💰 Баланс: <b>{money(u['balance'])} USDT</b>\n"
        f"✅ Доступно: <b>{money(available)} USDT</b>\n"
        f"⏳ В холде {HOLD_HOURS} ч: {money(hold)} USDT\n"
        f"📢 Подписок: {u['subs']}</blockquote>\n"
        f"До вывода ({money(MIN_WITHDRAW)} USDT):\n{bar} {percent}%",
        kb([("💸 Вывести на CryptoBot", "withdraw")],
           [("🎯 Заработать ещё", "earn"), ("⬅️ Меню", "menu")]))


@dp.callback_query(F.data == "refs")
async def refs(c: CallbackQuery):
    await c.answer()
    uid = c.from_user.id
    count = await db.fetchval("SELECT count(*) FROM users WHERE ref_id=$1", uid)
    earned = await db.fetchval("SELECT ref_earned FROM users WHERE id=$1", uid)
    link = f"https://t.me/{(await bot.me()).username}?start=ref{uid}"
    await edit(c.message,
        f"👥 <b>ДРУЗЬЯ</b>\n\n"
        f"Получайте <b>{money(REF_PERCENT)}%</b> от заработка каждого приглашённого.\n\n"
        f"<blockquote>🙋 Приглашено: <b>{count}</b>\n"
        f"💰 Заработано: <b>{money(earned)} USDT</b></blockquote>\n"
        f"🔗 Ваша ссылка (нажмите, чтобы скопировать):\n<code>{link}</code>",
        kb([("➕ Пригласить друга", f"https://t.me/share/url?url={link}")], [("⬅️ Меню", "menu")]))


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
        f"📊 <b>СТАТИСТИКА {BOT_NAME.upper()}</b>\n\n"
        f"<blockquote>📅 Дней с запуска: <b>{r['days']}</b>\n"
        f"👥 Пользователей: <b>{r['users']}</b>\n"
        f"🆕 Новых сегодня: <b>{r['today']}</b>\n"
        f"🔥 Активных за 24 часа: <b>{r['active']}</b>\n"
        f"🤝 По приглашению: <b>{r['invited']}</b></blockquote>\n"
        f"<blockquote>✅ Оплачено заданий: <b>{r['tasks']}</b>\n"
        f"💰 Начислено: <b>{money(r['earned'])} USDT</b>\n"
        f"💸 Выведено: <b>{money(r['out'])} USDT</b></blockquote>\n"
        f"📢 Новости: {CHANNEL_ID}\n💳 Выплаты: {PAYOUT_CHANNEL}",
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
                [("📣 Рассылка", "adm:cast")],
                [("⬅️ Меню", "menu")])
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
    await m.answer(await menu_text(m.from_user.id), reply_markup=MENU)


# ##########################################################################
#                        ВТОРОЙ БОТ: BLACKFLOW
# ##########################################################################
async def blackflow_read():
    return await db.fetchval("SELECT value FROM settings WHERE key='blackflow_db'")


async def blackflow_write(data):
    await db.execute("INSERT INTO settings VALUES('blackflow_db',$1) "
                     "ON CONFLICT(key) DO UPDATE SET value=$1", data)


def make_blackflow():
    """Всё внутри функции, чтобы имена двух ботов не пересекались."""
    BASE = Path(__file__).parent
    DB_FILE = BASE / "db.json"
    LINE = "━━━━━━━━━━━━━━━━━━"

    bot = Bot(BOT2_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
    dp = Dispatcher()
    dp.message.filter(F.chat.type == "private")
    admin_wait = {}   # что админ сейчас вводит


    # ---------- база JSON ----------
    db = {"settings": {"pay_link": "", "materials": ""}, "users": {}}
    save_lock = asyncio.Lock()
    save_tasks = set()

    async def load():
        raw = await blackflow_read()
        if raw is None and DB_FILE.exists():
            raw = DB_FILE.read_text(encoding="utf-8")
        if raw:
            db.update(json.loads(raw))
            save_db()

    async def flush():
        async with save_lock:
            try:
                await blackflow_write(json.dumps(db, ensure_ascii=False))
            except Exception:
                logging.exception("BLACKFLOW: не удалось сохранить базу")

    def save_db():
        task = asyncio.get_running_loop().create_task(flush())
        save_tasks.add(task)
        task.add_done_callback(save_tasks.discard)

    def get_user(tg):
        u = db["users"].setdefault(str(tg.id), {"status": "new"})
        u["name"] = tg.full_name
        u["username"] = tg.username or ""
        save_db()
        return u

    def has_access(uid):
        return uid == BOT2_ADMIN_ID or db["users"].get(str(uid), {}).get("status") == "paid"

    async def send_backup():
        data = json.dumps(db, ensure_ascii=False, indent=2).encode()
        await bot.send_document(BOT2_ADMIN_ID, BufferedInputFile(data, "db.json"),
                                caption="💾 Копия базы. Сохрани этот файл.")


    # ---------- клавиатуры ----------
    def kb(*rows):
        return InlineKeyboardMarkup(inline_keyboard=[
            [b.model_copy(update={"style": paint(b.text)}) for b in r] for r in rows])

    def cb(text, data):
        return Btn(text=text, callback_data=data)

    PAY_KB = kb([cb(f"💸 Оплатить {BOT2_PRICE}", "pay")])
    MENU_KB = kb([cb("📂 Материалы", "materials")], [cb("👤 Мой профиль", "profile")])
    ADMIN_KB = kb([cb("🔗 Ссылка на оплату", "a_pay_link")],
                  [cb("📂 Ссылка на материалы", "a_materials")],
                  [cb("📊 Статистика", "a_stats"), cb("💾 База", "a_backup")],
                  [cb("⬅️ Назад", "home")])


    async def screen(chat_id, image, text, markup):
        if not (BASE / image).exists():
            return await bot.send_message(chat_id, text, reply_markup=markup)
        await bot.send_photo(chat_id, FSInputFile(BASE / image), caption=text, reply_markup=markup)


    # ---------- пользователь ----------
    @dp.message(CommandStart())
    async def start(m: Message):
        get_user(m.from_user)
        admin_wait.pop(m.from_user.id, None)
        if has_access(m.from_user.id):
            await screen(m.chat.id, "welcome.png",
                         f"💎 <b>BLACKFLOW</b>\n{LINE}\n✅ Доступ активен\n\n💰 Выбирай раздел 👇", MENU_KB)
        else:
            await screen(m.chat.id, "welcome.png",
                         "💎 <b>Добро пожаловать в BLACKFLOW</b> 💎\n"
                         f"{LINE}\n"
                         "🔐 Для доступа к боту и материалам необходимо оплатить подписку.\n\n"
                         f"💵 Стоимость: <b>{BOT2_PRICE}</b>\n"
                         "♾ Срок: <b>навсегда</b>\n"
                         "🪙 Оплату принимаем на <b>CryptoBot</b>\n"
                         f"{LINE}\n👇 Жми кнопку ниже", PAY_KB)


    @dp.callback_query(F.data == "home")
    async def go_home(c: CallbackQuery):
        await c.answer()
        admin_wait.pop(c.from_user.id, None)
        u = get_user(c.from_user)
        if u["status"] == "wait_check":
            u["status"] = "new"
            save_db()
        if has_access(c.from_user.id):
            await screen(c.message.chat.id, "welcome.png", "💎 <b>BLACKFLOW</b>\n✅ Доступ активен", MENU_KB)
        else:
            await screen(c.message.chat.id, "welcome.png",
                         f"💎 <b>BLACKFLOW</b>\n💵 Подписка навсегда: <b>{BOT2_PRICE}</b>", PAY_KB)

    @dp.callback_query(F.data == "pay")
    async def pay(c: CallbackQuery):
        await c.answer()
        u = get_user(c.from_user)
        if has_access(c.from_user.id):
            return await c.message.answer("✅ Доступ уже открыт", reply_markup=MENU_KB)
        if u["status"] == "pending":
            return await c.message.answer("⏳ Твой чек уже на проверке")
        link = db["settings"]["pay_link"]
        if not link:
            return await c.message.answer("🛠 Оплата временно недоступна, попробуй позже")
        await c.message.answer(
            f"💳 <b>ОПЛАТА ПОДПИСКИ</b>\n{LINE}\n"
            f"💵 Сумма: <b>{BOT2_PRICE}</b>\n\n"
            "1️⃣ Открой CryptoBot по кнопке\n"
            "2️⃣ Оплати счёт\n"
            "3️⃣ Вернись и нажми «Я оплатил»",
            reply_markup=kb([Btn(text="🪙 Перейти к оплате", url=link)],
                            [cb("✅ Я оплатил(а)", "paid")], [cb("⬅️ Назад", "home")]))


    @dp.callback_query(F.data == "paid")
    async def paid(c: CallbackQuery):
        await c.answer()
        u = get_user(c.from_user)
        if has_access(c.from_user.id) or u["status"] == "pending":
            return await c.message.answer("👌 Повторно отправлять не нужно")
        u["status"] = "wait_check"
        save_db()
        await c.message.answer("🧾 <b>Отправь чек об оплате</b>\n\nСкриншот (фото) или файл 👇",
                                   reply_markup=kb([cb("⬅️ Назад", "home")]))


    @dp.message(F.photo | F.document)
    async def files(m: Message):
        uid = m.from_user.id
        if uid == BOT2_ADMIN_ID:
            return await restore(m)
        u = get_user(m.from_user)
        if u["status"] != "wait_check":
            return await m.answer("ℹ️ Сначала нажми /start, затем «Оплатить» и «Я оплатил»")
        username = f"@{u['username']}" if u["username"] else "нет"
        await m.copy_to(BOT2_ADMIN_ID)
        await bot.send_message(
            BOT2_ADMIN_ID,
            f"💰 <b>НОВАЯ ОПЛАТА</b>\n{LINE}\n👤 {escape(u['name'])}\n"
            f"🔗 {username}\n🆔 <code>{uid}</code>\n💵 {BOT2_PRICE}",
            reply_markup=kb([cb("✅ Подтвердить", f"ok:{uid}"), cb("❌ Отклонить", f"no:{uid}")]))
        u["status"] = "pending"
        save_db()
        await m.answer("⏳ <b>Чек отправлен на проверку</b>\nОжидай ответа 🤝")


    @dp.callback_query(F.data.startswith(("ok:", "no:")))
    async def decide(c: CallbackQuery):
        if c.from_user.id != BOT2_ADMIN_ID:
            return await c.answer("Нет доступа", show_alert=True)
        action, uid = c.data.split(":")
        u = db["users"].get(uid)
        if not u or u["status"] != "pending":
            return await c.answer("Заявка уже обработана или не найдена в базе", show_alert=True)
        await c.answer()
        ok = action == "ok"
        u["status"] = "paid" if ok else "new"
        if ok:
            u["paid_at"] = datetime.now().strftime("%d.%m.%Y")
        save_db()
        await c.message.edit_text(c.message.html_text +
                                  ("\n\n✅ ПОДТВЕРЖДЕНО" if ok else "\n\n❌ ОТКЛОНЕНО"))
        try:
            if ok:
                await screen(int(uid), "success.png",
                             f"🎉 <b>ОПЛАТА ПОДТВЕРЖДЕНА</b>\n{LINE}\n"
                             "💎 Подписка BLACKFLOW активна <b>навсегда</b>\n"
                             "🚀 Добро пожаловать в команду!", MENU_KB)
            else:
                await bot.send_message(int(uid), "❌ <b>Чек отклонён</b>\nПроверь оплату и отправь заново",
                                       reply_markup=PAY_KB)
        except Exception as e:
            await c.message.answer(f"⚠️ Не удалось написать пользователю: {escape(str(e))}")
        if ok:
            await send_backup()


    @dp.callback_query(F.data.in_({"materials", "profile"}))
    async def menu(c: CallbackQuery):
        if not has_access(c.from_user.id):
            return await c.answer("🔒 Нужна подписка: /start", show_alert=True)
        await c.answer()
        if c.data == "profile":
            u = get_user(c.from_user)
            since = u.get("paid_at", "—")
            return await c.message.answer(
                f"👤 <b>ПРОФИЛЬ</b>\n{LINE}\n🆔 <code>{c.from_user.id}</code>\n"
                f"💎 Подписка: навсегда\n📅 С: {since}", reply_markup=kb([cb("⬅️ Назад", "home")]))
        link = db["settings"]["materials"]
        if not link:
            return await c.message.answer("📭 Материалы пока не добавлены")
        await c.message.answer("📂 <b>Твои материалы</b> 👇",
                               reply_markup=kb([Btn(text="🚀 Открыть", url=link)], [cb("⬅️ Назад", "home")]),
                               protect_content=True)


    # ---------- админка ----------
    @dp.message(Command("admin"))
    async def admin(m: Message):
        if m.from_user.id != BOT2_ADMIN_ID:
            return
        admin_wait.pop(BOT2_ADMIN_ID, None)
        await m.answer(f"👑 <b>АДМИН ПАНЕЛЬ</b>\n{LINE}\n"
                       f"🔗 Оплата: {escape(db['settings']['pay_link'] or 'не задана')}\n"
                       f"📂 Материалы: {escape(db['settings']['materials'] or 'не заданы')}\n\n"
                       "♻️ Чтобы восстановить базу, просто пришли сюда файл db.json",
                       reply_markup=ADMIN_KB)


    @dp.callback_query(F.data.startswith("a_"))
    async def admin_buttons(c: CallbackQuery):
        if c.from_user.id != BOT2_ADMIN_ID:
            return await c.answer("Нет доступа", show_alert=True)
        await c.answer()
        action = c.data[2:]
        if action == "stats":
            statuses = [u["status"] for u in db["users"].values()]
            count = statuses.count("paid")
            return await c.message.answer(
                f"📊 <b>СТАТИСТИКА</b>\n{LINE}\n👥 Всего: {len(statuses)}\n"
                f"✅ Оплатили: {count}\n⏳ На проверке: {statuses.count('pending')}")
        if action == "backup":
            return await send_backup()
        admin_wait[BOT2_ADMIN_ID] = action
        await c.message.answer("✍️ Пришли ссылку (начинается с https://)")


    @dp.message(F.text)
    async def text(m: Message):
        key = admin_wait.get(m.from_user.id)
        if not key:
            return await m.answer("Нажми /start 👈")
        link = m.text.strip()
        if not link.startswith("https://") or " " in link:
            return await m.answer("⚠️ Нужна одна ссылка, начинающаяся с https://")
        db["settings"][key] = link
        save_db()
        admin_wait.pop(m.from_user.id)
        await m.answer("✅ Сохранено! /admin")
        await send_backup()


    async def restore(m: Message):
        if not m.document or not m.document.file_name.endswith(".json"):
            return await m.answer("Для восстановления пришли файл db.json")
        try:
            data = json.load(await bot.download(m.document))
            assert isinstance(data["users"], dict)
            assert {"pay_link", "materials"} <= data["settings"].keys()
        except Exception:
            return await m.answer("❌ Это не файл базы")
        db.clear()
        db.update(data)
        save_db()
        await m.answer(f"♻️ База восстановлена. Пользователей: {len(db['users'])}")

    return bot, dp, load


async def run_blackflow():
    """Ошибка второго бота не должна останавливать первый."""
    while True:
        try:
            bot2, dp2, load = make_blackflow()
            await load()
            await bot2.delete_webhook()
            await dp2.start_polling(bot2, handle_signals=False)
            return
        except Exception:
            log.exception("BLACKFLOW упал, перезапуск через 30 секунд")
            await asyncio.sleep(30)


# ##########################################################################
#                          ТРЕТИЙ БОТ: SNOVTEAM
# ##########################################################################
def make_shots(cfg):
    p = cfg.prefix
    bot = Bot(cfg.token, default=DefaultBotProperties(parse_mode="HTML"))
    dp = Dispatcher()
    uploading = set()                 # кто сейчас загружает
    ulocks = defaultdict(asyncio.Lock)
    notes = {}                        # одно сообщение на весь альбом

    def button(text, data, style="primary"):
        kind = "url" if data.startswith("https://") else "callback_data"
        return InlineKeyboardButton(text=text, style=style, **{kind: data})

    back = button("⬅️ Назад", "home", "danger")

    def markup(*rows):
        return InlineKeyboardMarkup(inline_keyboard=[list(r) for r in rows])

    async def init():
        await db.execute(f"""
        CREATE TABLE IF NOT EXISTS {p}_users(
            id BIGINT PRIMARY KEY, username TEXT, name TEXT,
            count INT NOT NULL DEFAULT 0, total INT NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS {p}_requests(
            id INT PRIMARY KEY, user_id BIGINT NOT NULL, shots INT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending', created TIMESTAMPTZ DEFAULT now());
        CREATE TABLE IF NOT EXISTS {p}_shots(
            id SERIAL PRIMARY KEY, user_id BIGINT NOT NULL, file_id TEXT NOT NULL,
            unique_id TEXT NOT NULL UNIQUE, posted BOOLEAN NOT NULL DEFAULT false);
        """)

    async def get_user(tg):
        return await db.fetchrow(
            f"INSERT INTO {p}_users(id,username,name) VALUES($1,$2,$3) "
            "ON CONFLICT(id) DO UPDATE SET username=$2, name=$3 RETURNING *",
            tg.id, tg.username or "", tg.full_name)

    async def subscribed(uid):
        if not cfg.channel:
            return True
        try:
            m = await bot.get_chat_member(cfg.channel, uid)
            return m.status in ("creator", "administrator", "member") or bool(getattr(m, "is_member", False))
        except Exception as e:
            log.warning(f"{cfg.title}, проверка канала (бот должен быть админом): %s", e)
            return False

    class Sub(BaseMiddleware):
        async def __call__(self, handler, event, data):
            message = event.message if isinstance(event, CallbackQuery) else event
            if message.chat.type != "private":
                return await handler(event, data)
            if event.from_user.id != cfg.admin and not await subscribed(event.from_user.id):
                if isinstance(event, CallbackQuery):
                    await event.answer("Сначала подпишитесь на канал", show_alert=True)
                await message.answer(
                    f"Чтобы пользоваться ботом, подпишитесь на {cfg.channel}",
                    reply_markup=markup([button("📢 Подписаться", f"https://t.me/{cfg.channel[1:]}")],
                                        [button("✅ Проверить", "home", "success")]))
                return
            return await handler(event, data)

    dp.message.middleware(Sub())
    dp.callback_query.middleware(Sub())

    async def home(message, tg):
        uploading.discard(tg.id)
        u = await get_user(tg)
        await message.answer(
            f"🚀 <b>{cfg.title}</b>\n{cfg.subtitle}",
            reply_markup=markup(
                [button(f"📤 Загрузить скриншоты {u['count']}/{cfg.goal}", "upload", "success")],
                [button("👤 Профиль", "profile")],
                [button("📖 Инструкция", "help", "danger")]))

    @dp.message(CommandStart(), F.chat.type == "private")
    async def start(m: Message):
        await home(m, m.from_user)

    @dp.message(Command("setgroup"), F.chat.type.in_({"group", "supergroup"}))
    async def setgroup(m: Message):
        if m.from_user.id != cfg.admin:
            return await m.answer("Команда только для админа. Отключите анонимность и повторите.")
        await db.execute(f"INSERT INTO settings VALUES('{p}_group',$1) "
                         "ON CONFLICT(key) DO UPDATE SET value=$1", str(m.chat.id))
        await m.answer("✅ Группа привязана: скриншоты и заявки будут приходить сюда.")

    @dp.callback_query(F.data == "home")
    async def on_home(c: CallbackQuery):
        await c.answer()
        await home(c.message, c.from_user)

    @dp.callback_query(F.data == "upload")
    async def upload(c: CallbackQuery):
        await c.answer()
        u = await get_user(c.from_user)
        uploading.add(c.from_user.id)
        await c.message.answer(f"📤 Отправляйте скриншоты как фото.\nЗагружено: <b>{u['count']}/{cfg.goal}</b>",
                               reply_markup=markup([back]))

    @dp.callback_query(F.data == "profile")
    async def profile(c: CallbackQuery):
        await c.answer()
        u = await get_user(c.from_user)
        nick = f"@{u['username']}" if u["username"] else escape(u["name"])
        await c.message.answer(
            f"👤 <b>Профиль</b>\n\nНик: {nick}\nID: <code>{u['id']}</code>\n"
            f"Отправлено скриншотов: <b>{u['total']}</b>\nДо заявки: {u['count']}/{cfg.goal}",
            reply_markup=markup([back]))

    @dp.callback_query(F.data == "help")
    async def help_(c: CallbackQuery):
        await c.answer()
        await c.message.answer(cfg.help, reply_markup=markup([back]))

    async def progress(m, tg, text):
        """Ждём конца альбома и отвечаем один раз."""
        await asyncio.sleep(1.5)
        await m.answer(text, reply_markup=markup([back]))
        notes.pop(tg.id, None)

    @dp.message(F.from_user.id == cfg.admin, F.reply_to_message, F.text, F.chat.type == "private")
    async def send_link(m: Message):
        found = re.search(r"№(\d+)", m.reply_to_message.text or "")
        link = m.text.strip()
        if not found or not re.fullmatch(r"https://t\.me/\S+", link):
            return await m.answer("Ответьте на запрос ссылкой вида https://t.me/...")
        rid = int(found.group(1))
        uid = await db.fetchval(
            f"UPDATE {p}_requests SET status='paid' WHERE id=$1 AND status='pending' RETURNING user_id", rid)
        if not uid:
            return await m.answer("Заявка уже обработана")
        try:
            await bot.send_message(uid, f"✅ Заявка №{rid} выплачена.",
                                   reply_markup=markup([button("🎁 Получить выплату", link, "success")]))
            await m.answer("Ссылка отправлена.")
        except Exception as e:
            await m.answer(f"Не доставлено, отправьте вручную пользователю {uid}: {escape(str(e))}")

    @dp.message(F.photo, F.chat.type == "private")
    async def shot(m: Message):
        uid = m.from_user.id
        async with ulocks[uid]:
            await get_user(m.from_user)
            photo = m.photo[-1]
            request = None
            async with db.acquire() as con, con.transaction():
                new = await con.fetchval(
                    f"INSERT INTO {p}_shots(user_id,file_id,unique_id) VALUES($1,$2,$3) "
                    "ON CONFLICT(unique_id) DO NOTHING RETURNING id", uid, photo.file_id, photo.file_unique_id)
                if not new:
                    return await m.answer("⚠️ Этот скриншот уже был отправлен.", reply_markup=markup([back]))
                count = await con.fetchval(
                    f"UPDATE {p}_users SET count=count+1, total=total+1 WHERE id=$1 RETURNING count", uid)
                if count >= cfg.goal:
                    while not request:
                        request = await con.fetchval(
                            f"INSERT INTO {p}_requests(id,user_id,shots) VALUES($1,$2,$3) "
                            "ON CONFLICT DO NOTHING RETURNING id",
                            random.randint(100000, 999999), uid, count)
                    await con.execute(f"UPDATE {p}_users SET count=0 WHERE id=$1", uid)
        if uid in notes:
            notes.pop(uid).cancel()
        if not request:
            notes[uid] = asyncio.create_task(
                progress(m, m.from_user, f"✅ Принято: <b>{count}/{cfg.goal}</b>"))
            return
        await m.answer(f"🎉 <b>Заявка на вывод №{request} создана!</b>\nМожно отправлять скриншоты дальше.",
                       reply_markup=markup([back]))
        nick = f"@{m.from_user.username}" if m.from_user.username else escape(m.from_user.full_name)
        text = (f"💸 <b>Заявка на вывод №{request}</b>\n{nick}\nID: <code>{uid}</code>\n"
                f"Скриншотов: {count}")
        group = await db.fetchval(f"SELECT value FROM settings WHERE key='{p}_group'")
        for chat in filter(None, (cfg.admin, group)):
            buttons = markup([button("✅ Выплачено", f"req:ok:{request}", "success"),
                              button("❌ Отклонить", f"req:no:{request}", "danger")])
            try:
                await bot.send_message(int(chat), text,
                                       reply_markup=buttons if int(chat) == cfg.admin else None)
            except Exception as e:
                log.warning(f"{cfg.title}, заявка в %s: %s", chat, e)

    @dp.message(F.chat.type == "private")
    async def other(m: Message):
        if m.from_user.id in uploading:
            return await m.answer("Отправьте скриншот как фото, не файлом.", reply_markup=markup([back]))
        await home(m, m.from_user)
def make_shots(cfg):
    p = cfg.prefix
    group_mode = getattr(cfg, "need_link", False)   # четвёртый бот: заявки решает группа
    bot = Bot(cfg.token, default=DefaultBotProperties(parse_mode="HTML"))
    dp = Dispatcher()
    uploading = set()                 # кто сейчас загружает
    ulocks = defaultdict(asyncio.Lock)
    notes = {}                        # одно сообщение на весь альбом

    def button(text, data, style="primary"):
        kind = "url" if data.startswith("https://") else "callback_data"
        return InlineKeyboardButton(text=text, style=style, **{kind: data})

    back = button("⬅️ Назад", "home", "danger")

    def markup(*rows):
        return InlineKeyboardMarkup(inline_keyboard=[list(r) for r in rows])

    async def init():
        await db.execute(f"""
        CREATE TABLE IF NOT EXISTS {p}_users(
            id BIGINT PRIMARY KEY, username TEXT, name TEXT,
            count INT NOT NULL DEFAULT 0, total INT NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS {p}_requests(
            id INT PRIMARY KEY, user_id BIGINT NOT NULL, shots INT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending', created TIMESTAMPTZ DEFAULT now());
        CREATE TABLE IF NOT EXISTS {p}_shots(
            id SERIAL PRIMARY KEY, user_id BIGINT NOT NULL, file_id TEXT NOT NULL,
            unique_id TEXT NOT NULL UNIQUE, posted BOOLEAN NOT NULL DEFAULT false);
        """)

    async def get_group():
        return await db.fetchval(f"SELECT value FROM settings WHERE key='{p}_group'")

    async def can_manage(uid, chat):
        """Админ в личке; в четвёртом боте ещё и любой участник привязанной группы."""
        if group_mode and str(chat.id) == await get_group():
            return True
        return uid == cfg.admin and chat.type == "private"

    async def get_user(tg):
        return await db.fetchrow(
            f"INSERT INTO {p}_users(id,username,name) VALUES($1,$2,$3) "
            "ON CONFLICT(id) DO UPDATE SET username=$2, name=$3 RETURNING *",
            tg.id, tg.username or "", tg.full_name)

    async def subscribed(uid):
        if not cfg.channel:
            return True
        try:
            m = await bot.get_chat_member(cfg.channel, uid)
            return m.status in ("creator", "administrator", "member") or bool(getattr(m, "is_member", False))
        except Exception as e:
            log.warning(f"{cfg.title}, проверка канала (бот должен быть админом): %s", e)
            return False

    class Sub(BaseMiddleware):
        async def __call__(self, handler, event, data):
            message = event.message if isinstance(event, CallbackQuery) else event
            if message.chat.type != "private":
                return await handler(event, data)
            if event.from_user.id != cfg.admin and not await subscribed(event.from_user.id):
                if isinstance(event, CallbackQuery):
                    await event.answer("Сначала подпишитесь на канал", show_alert=True)
                await message.answer(
                    f"Чтобы пользоваться ботом, подпишитесь на {cfg.channel}",
                    reply_markup=markup([button("📢 Подписаться", f"https://t.me/{cfg.channel[1:]}")],
                                        [button("✅ Проверить", "home", "success")]))
                return
            return await handler(event, data)

    dp.message.middleware(Sub())
    dp.callback_query.middleware(Sub())

    async def home(message, tg):
        uploading.discard(tg.id)
        u = await get_user(tg)
        await message.answer(
            f"🚀 <b>{cfg.title}</b>\n{cfg.subtitle}",
            reply_markup=markup(
                [button(f"📤 Загрузить скриншоты {u['count']}/{cfg.goal}", "upload", "success")],
                [button("👤 Профиль", "profile")],
                [button("📖 Инструкция", "help", "danger")]))

    @dp.message(CommandStart(), F.chat.type == "private")
    async def start(m: Message):
        await home(m, m.from_user)

    @dp.message(Command("setgroup"), F.chat.type.in_({"group", "supergroup"}))
    async def setgroup(m: Message):
        if m.from_user.id != cfg.admin:
            return await m.answer("Команда только для админа. Отключите анонимность и повторите.")
        await db.execute(f"INSERT INTO settings VALUES('{p}_group',$1) "
                         "ON CONFLICT(key) DO UPDATE SET value=$1", str(m.chat.id))
        await m.answer("✅ Группа привязана: заявки будут приходить сюда.")

    @dp.callback_query(F.data == "home")
    async def on_home(c: CallbackQuery):
        await c.answer()
        await home(c.message, c.from_user)

    @dp.callback_query(F.data == "upload")
    async def upload(c: CallbackQuery):
        await c.answer()
        u = await get_user(c.from_user)
        uploading.add(c.from_user.id)
        await c.message.answer(f"📤 Отправляйте скриншоты как фото.\nЗагружено: <b>{u['count']}/{cfg.goal}</b>",
                               reply_markup=markup([back]))

    @dp.callback_query(F.data == "profile")
    async def profile(c: CallbackQuery):
        await c.answer()
        u = await get_user(c.from_user)
        nick = f"@{u['username']}" if u["username"] else escape(u["name"])
        await c.message.answer(
            f"👤 <b>Профиль</b>\n\nНик: {nick}\nID: <code>{u['id']}</code>\n"
            f"Отправлено скриншотов: <b>{u['total']}</b>\nДо заявки: {u['count']}/{cfg.goal}",
            reply_markup=markup([back]))

    @dp.callback_query(F.data == "help")
    async def help_(c: CallbackQuery):
        await c.answer()
        await c.message.answer(cfg.help, reply_markup=markup([back]))

    async def progress(m, tg, text):
        """Ждём конца альбома и отвечаем один раз."""
        await asyncio.sleep(1.5)
        await m.answer(text, reply_markup=markup([back]))
        notes.pop(tg.id, None)

    def is_link_reply(m):
        r = m.reply_to_message
        return bool(r and m.text and r.from_user and r.from_user.id == bot.id
                    and "ссылкой на выплату" in (r.text or ""))

    @dp.message(is_link_reply)
    async def send_link(m: Message):
        if not await can_manage(m.from_user.id, m.chat):
            return
        found = re.search(r"№(\d+)", m.reply_to_message.text)
        link = m.text.strip()
        if not found or not re.fullmatch(r"https://t\.me/\S+", link):
            return await m.reply("Нужна ссылка вида https://t.me/... Ответьте на то же сообщение ещё раз.")
        rid = int(found.group(1))
        uid = await db.fetchval(
            f"UPDATE {p}_requests SET status='paid' WHERE id=$1 AND status='pending' RETURNING user_id", rid)
        if not uid:
            return await m.reply("Заявка уже обработана")
        try:
            await bot.send_message(uid, f"✅ Заявка №{rid} выплачена.",
                                   reply_markup=markup([button("🎁 Получить выплату", link, "success")]))
        except Exception as e:
            # не дошло: возвращаем заявку, чтобы можно было повторить
            await db.execute(f"UPDATE {p}_requests SET status='pending' WHERE id=$1", rid)
            return await m.reply(f"Не доставлено пользователю {uid}: {escape(str(e))}")
        await m.reply(f"✅ Чек по заявке №{rid} отправлен игроку.")

    @dp.message(F.photo, F.chat.type == "private")
    async def shot(m: Message):
        uid = m.from_user.id
        async with ulocks[uid]:
            await get_user(m.from_user)
            photo = m.photo[-1]
            request = None
            async with db.acquire() as con, con.transaction():
                new = await con.fetchval(
                    f"INSERT INTO {p}_shots(user_id,file_id,unique_id) VALUES($1,$2,$3) "
                    "ON CONFLICT(unique_id) DO NOTHING RETURNING id", uid, photo.file_id, photo.file_unique_id)
                if not new:
                    return await m.answer("⚠️ Этот скриншот уже был отправлен.", reply_markup=markup([back]))
                count = await con.fetchval(
                    f"UPDATE {p}_users SET count=count+1, total=total+1 WHERE id=$1 RETURNING count", uid)
                if count >= cfg.goal:
                    while not request:
                        request = await con.fetchval(
                            f"INSERT INTO {p}_requests(id,user_id,shots) VALUES($1,$2,$3) "
                            "ON CONFLICT DO NOTHING RETURNING id",
                            random.randint(100000, 999999), uid, count)
                    await con.execute(f"UPDATE {p}_users SET count=0 WHERE id=$1", uid)
        if uid in notes:
            notes.pop(uid).cancel()
        if not request:
            notes[uid] = asyncio.create_task(
                progress(m, m.from_user, f"✅ Принято: <b>{count}/{cfg.goal}</b>"))
            return
        await m.answer(f"🎉 <b>Заявка на вывод №{request} создана!</b>\nМожно отправлять скриншоты дальше.",
                       reply_markup=markup([back]))
        nick = f"@{m.from_user.username}" if m.from_user.username else escape(m.from_user.full_name)
        text = (f"💸 <b>Заявка на вывод №{request}</b>\n"
                f"Пользователь {nick} сделал {count} скриншотов\nID: <code>{uid}</code>")
        buttons = markup([button("✅ Подтвердить", f"req:ok:{request}", "success"),
                          button("❌ Отклонить", f"req:no:{request}", "danger")])
        group = await get_group()
        if group_mode:
            # только в группу; админу в личку, если группа не привязана или недоступна
            for chat in filter(None, (group, cfg.admin)):
                try:
                    await bot.send_message(int(chat), text, reply_markup=buttons)
                    break
                except Exception as e:
                    log.warning(f"{cfg.title}, заявка в %s: %s", chat, e)
            return
        for chat in filter(None, (cfg.admin, group)):
            try:
                await bot.send_message(int(chat), text,
                                       reply_markup=buttons if int(chat) == cfg.admin else None)
            except Exception as e:
                log.warning(f"{cfg.title}, заявка в %s: %s", chat, e)

    @dp.message(F.chat.type == "private")
    async def other(m: Message):
        if m.from_user.id in uploading:
            return await m.answer("Отправьте скриншот как фото, не файлом.", reply_markup=markup([back]))
        await home(m, m.from_user)

    @dp.callback_query(F.data.startswith("req:"))
    async def decide(c: CallbackQuery):
        if not await can_manage(c.from_user.id, c.message.chat):
            return await c.answer("Нет доступа", show_alert=True)
        _, action, rid = c.data.split(":")
        who = f"<a href='tg://user?id={c.from_user.id}'>{escape(c.from_user.full_name)}</a>"
        if action == "ok" and group_mode:
            status = await db.fetchval(f"SELECT status FROM {p}_requests WHERE id=$1", int(rid))
            if status != "pending":
                return await c.answer("Заявка уже обработана", show_alert=True)
            await c.answer()
            return await c.message.answer(
                f"{who}, ответьте на это сообщение ссылкой на выплату по заявке №{rid}",
                reply_markup=ForceReply(selective=True))
        status = "paid" if action == "ok" else "rejected"
        uid = await db.fetchval(
            f"UPDATE {p}_requests SET status=$2 WHERE id=$1 AND status='pending' RETURNING user_id",
            int(rid), status)
        if not uid:
            return await c.answer("Заявка уже обработана", show_alert=True)
        await c.answer()
        result = "✅ выплачена" if action == "ok" else "❌ отклонена"
        await c.message.edit_text(f"{c.message.html_text}\n\nЗаявка {result}: {who}")
        try:
            await bot.send_message(uid, f"Ваша заявка №{rid} {result}.", reply_markup=markup([back]))
        except Exception as e:
            log.warning("%s: %s", cfg.title, e)

    async def post_loop():
        """Отправляет скриншоты в группу по одному (в четвёртом боте отключено)."""
        while not group_mode:
            await asyncio.sleep(3.2)
            try:
                group = await get_group()
                if not group:
                    continue
                row = await db.fetchrow(
                    f"SELECT s.id, s.file_id, s.user_id, u.username, u.name FROM {p}_shots s "
                    f"JOIN {p}_users u ON u.id=s.user_id WHERE NOT s.posted ORDER BY s.id LIMIT 1")
                if not row:
                    continue
                nick = f"@{row['username']}" if row["username"] else escape(row["name"])
                await bot.send_photo(int(group), row["file_id"],
                                     caption=f"Скриншот пользователя {nick}\nID: <code>{row['user_id']}</code>")
                await db.execute(f"UPDATE {p}_shots SET posted=true WHERE id=$1", row["id"])
            except TelegramRetryAfter as e:
                await asyncio.sleep(e.retry_after)
            except Exception as e:
                log.warning(f"{cfg.title}, группа: %s", e)
                await asyncio.sleep(30)

    return bot, dp, init, post_loop


async def run_shots(cfg):
    if not cfg.token:
        log.warning("Бот %s не запущен: пустой токен", cfg.title)
        return
    while True:
        poster = None
        try:
            bot_, dp_, init, post_loop = make_shots(cfg)
            await init()
            await bot_.delete_webhook()
            poster = asyncio.create_task(post_loop())
            await dp_.start_polling(bot_, handle_signals=False)
            return
        except Exception:
            log.exception("%s упал, перезапуск через 30 секунд", cfg.title)
            await asyncio.sleep(30)
        finally:
            if poster:
                poster.cancel()


SNOV = SimpleNamespace(prefix="snov", token=SNOV_TOKEN, admin=SNOV_ADMIN_ID, channel=SNOV_CHANNEL,
                       goal=SNOV_GOAL, help=SNOV_HELP, title="SnovTeam", subtitle="Арбитраж команда")
BOT4 = SimpleNamespace(prefix="bot4", token=BOT4_TOKEN, admin=BOT4_ADMIN_ID, channel=BOT4_CHANNEL,
                       goal=BOT4_GOAL, need_link=True, help=BOT4_HELP, title=BOT4_TITLE, subtitle=BOT4_SUBTITLE)



# ##########################################################################
#                       КОШЕЛЁК CRYPTO BLOS
# ##########################################################################
def make_wallet():
    import asyncio, hashlib, hmac, html, json, logging, os, re, secrets, time
    from decimal import Decimal, InvalidOperation
    from urllib.parse import parse_qsl

    from aiohttp import web
    from aiogram import Bot, Dispatcher, F
    from aiogram.client.default import DefaultBotProperties
    from aiogram.filters import CommandStart
    from aiogram.types import (BufferedInputFile, CallbackQuery, ForceReply, InlineKeyboardButton as B,
                               InlineKeyboardMarkup as M, Message, WebAppInfo)

    TOKEN = os.getenv("WALLET_TOKEN", "")     # токен нового бота от @BotFather
    ADMIN = 8698662234
    MIN_OUT = Decimal("100")

    log = logging.getLogger("wallet")
    bot = Bot(TOKEN, default=DefaultBotProperties(parse_mode="HTML")) if TOKEN else None
    dp = Dispatcher()
    db = None
    URL = ""


    class Fail(Exception):
        pass


    async def setup(app, pool, public_url):
        nonlocal db, URL
        if not bot:
            return log.warning("Crypto Blos: нет WALLET_TOKEN")
        db, URL = pool, public_url + "/wallet"
        await db.execute("""
        CREATE TABLE IF NOT EXISTS w_users(id BIGINT PRIMARY KEY, name TEXT, acc TEXT UNIQUE NOT NULL,
            balance NUMERIC(14,2) NOT NULL DEFAULT 0 CHECK(balance>=0), verify TEXT NOT NULL DEFAULT 'none');
        CREATE TABLE IF NOT EXISTS w_checks(code TEXT PRIMARY KEY, amount NUMERIC(14,2) NOT NULL,
            total INT NOT NULL, remaining INT NOT NULL, active BOOLEAN NOT NULL DEFAULT true,
            created TIMESTAMPTZ DEFAULT now());
        CREATE TABLE IF NOT EXISTS w_claims(code TEXT, user_id BIGINT, PRIMARY KEY(code,user_id));
        CREATE TABLE IF NOT EXISTS w_tx(id SERIAL PRIMARY KEY, user_id BIGINT, amount NUMERIC(14,2),
            note TEXT, created TIMESTAMPTZ DEFAULT now());
        CREATE TABLE IF NOT EXISTS w_out(id SERIAL PRIMARY KEY, user_id BIGINT, amount NUMERIC(14,2),
            status TEXT NOT NULL DEFAULT 'pending');
        """)
        app.router.add_get("/wallet", page)
        app.router.add_post("/wallet/api/{action}", api)


    async def run():
        if not bot:
            return
        while True:
            try:
                await bot.delete_webhook()
                return await dp.start_polling(bot, handle_signals=False)
            except Exception:
                log.exception("Crypto Blos: перезапуск через 30 секунд")
                await asyncio.sleep(30)


    # ---------- данные ----------
    async def user(uid, name):
        while True:
            row = await db.fetchrow("UPDATE w_users SET name=$2 WHERE id=$1 RETURNING *", uid, name)
            if row:
                return row
            acc = "CB" + str(secrets.randbelow(10**10)).zfill(10)
            await db.execute("INSERT INTO w_users(id,name,acc) VALUES($1,$2,$3) ON CONFLICT DO NOTHING",
                             uid, name, acc)


    def amount_of(value):
        try:
            a = Decimal(str(value).replace(",", ".").strip())
            if not a.is_finite() or not 0 < a <= 100000 or a != a.quantize(Decimal("0.01")):
                raise Fail("Неверная сумма")
        except InvalidOperation:
            raise Fail("Неверная сумма")
        return a


    async def move(c, uid, amount, note):
        ok = await c.fetchval("UPDATE w_users SET balance=balance+$2 WHERE id=$1 AND balance+$2>=0 "
                              "RETURNING 1", uid, amount)
        if not ok:
            raise Fail("Недостаточно средств")
        await c.execute("INSERT INTO w_tx(user_id,amount,note) VALUES($1,$2,$3)", uid, amount, note)


    async def notify(uid, text, markup=None):
        try:
            await bot.send_message(uid, text, reply_markup=markup)
        except Exception as e:
            log.warning("notify %s: %s", uid, e)


    # ---------- API мини-аппа ----------
    def auth(request):
        """Проверяет подпись Telegram, чтобы нельзя было выдать себя за другого."""
        data = dict(parse_qsl(request.headers.get("X-Init-Data", "")))
        sign = data.pop("hash", "")
        check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
        key = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
        good = hmac.new(key, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(good, sign) or time.time() - int(data.get("auth_date", 0)) > 86400:
            raise Fail("Откройте кошелёк заново из бота")
        u = json.loads(data["user"])
        return u["id"], u.get("first_name", "Пользователь")[:64]


    async def api(request):
        try:
            uid, name = auth(request)
            me = await user(uid, name)
            action = request.match_info["action"]
            if action == "verify":
                await verify(request, me)
            elif action != "state":
                d = await request.json()
                if action == "claim":
                    await claim(uid, str(d.get("code", "")))
                elif action == "transfer":
                    await transfer(me, str(d.get("acc", "")).replace(" ", "").upper(), amount_of(d.get("amount")))
                elif action == "withdraw":
                    await withdraw(me, amount_of(d.get("amount")))
                elif action in ("create", "off") and uid == ADMIN:
                    if action == "off":
                        await db.execute("UPDATE w_checks SET active=false WHERE code=$1", str(d.get("code")))
                    else:
                        count = str(d.get("count", ""))
                        if not count.isdecimal() or not 0 < int(count) <= 10000:
                            raise Fail("Активаций: от 1 до 10000")
                        await db.execute("INSERT INTO w_checks(code,amount,total,remaining) VALUES($1,$2,$3,$3)",
                                         secrets.token_urlsafe(12), amount_of(d.get("amount")), int(count))
                else:
                    raise Fail("Нет доступа")
            return web.json_response(await state(uid, name))
        except Fail as e:
            return web.json_response({"error": str(e)}, status=400)
        except Exception:
            log.exception("api")
            return web.json_response({"error": "Ошибка сервера, попробуйте ещё раз"}, status=500)


    async def state(uid, name):
        u = await user(uid, name)
        tx = await db.fetch("SELECT amount,note,to_char(created,'DD.MM HH24:MI') AS at FROM w_tx "
                            "WHERE user_id=$1 ORDER BY id DESC LIMIT 30", uid)
        res = {"name": name, "acc": u["acc"], "balance": str(u["balance"]), "verify": u["verify"],
               "min": str(MIN_OUT), "admin": uid == ADMIN,
               "tx": [{"amount": str(t["amount"]), "note": t["note"], "at": t["at"]} for t in tx]}
        if uid == ADMIN:
            me = (await bot.me()).username
            rows = await db.fetch("SELECT * FROM w_checks WHERE active AND remaining>0 ORDER BY created DESC LIMIT 30")
            res["checks"] = [{"code": r["code"], "amount": str(r["amount"]), "left": r["remaining"],
                              "total": r["total"], "link": f"https://t.me/{me}?start={r['code']}"} for r in rows]
        return res


    async def claim(uid, code):
        async with db.acquire() as c, c.transaction():
            if not await c.fetchval("INSERT INTO w_claims VALUES($1,$2) ON CONFLICT DO NOTHING RETURNING 1", code, uid):
                raise Fail("Вы уже активировали этот чек")
            amount = await c.fetchval("UPDATE w_checks SET remaining=remaining-1 WHERE code=$1 AND active "
                                      "AND remaining>0 RETURNING amount", code)
            if amount is None:
                raise Fail("Чек закончился или отключён")
            await move(c, uid, amount, "Активация чека")
    ADMINS = {ADMIN, 71166131498}      # у кого есть админ-панель


    def auth(request):
        """Проверяет подпись Telegram, чтобы нельзя было выдать себя за другого."""
        data = dict(parse_qsl(request.headers.get("X-Init-Data", "")))
        sign = data.pop("hash", "")
        check = "\n".join(f"{k}={v}" for k, v in sorted(data.items()))
        key = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
        good = hmac.new(key, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(good, sign) or time.time() - int(data.get("auth_date", 0)) > 86400:
            raise Fail("Откройте кошелёк заново из бота")
        u = json.loads(data["user"])
        return u["id"], u.get("first_name", "Пользователь")[:64]


    async def api(request):
        try:
            uid, name = auth(request)
            me = await user(uid, name)
            action = request.match_info["action"]
            if action == "verify":
                await verify(request, me)
            elif action != "state":
                d = await request.json()
                if action == "claim":
                    await claim(uid, str(d.get("code", "")))
                elif action == "transfer":
                    await transfer(me, str(d.get("acc", "")).replace(" ", "").upper(), amount_of(d.get("amount")))
                elif action == "withdraw":
                    await withdraw(me, amount_of(d.get("amount")))
                elif action in ("create", "off") and uid in ADMINS:
                    if action == "off":
                        await db.execute("UPDATE w_checks SET active=false WHERE code=$1", str(d.get("code")))
                    else:
                        count = str(d.get("count", ""))
                        if not count.isdecimal() or not 0 < int(count) <= 10000:
                            raise Fail("Активаций: от 1 до 10000")
                        await db.execute("INSERT INTO w_checks(code,amount,total,remaining) VALUES($1,$2,$3,$3)",
                                         secrets.token_urlsafe(12), amount_of(d.get("amount")), int(count))
                else:
                    raise Fail("Нет доступа")
            return web.json_response(await state(uid, name))
        except Fail as e:
            return web.json_response({"error": str(e)}, status=400)
        except Exception:
            log.exception("api")
            return web.json_response({"error": "Ошибка сервера, попробуйте ещё раз"}, status=500)


    async def state(uid, name):
        u = await user(uid, name)
        tx = await db.fetch("SELECT amount,note,to_char(created,'DD.MM HH24:MI') AS at FROM w_tx "
                            "WHERE user_id=$1 ORDER BY id DESC LIMIT 30", uid)
        res = {"name": name, "acc": u["acc"], "balance": str(u["balance"]), "verify": u["verify"],
               "min": str(MIN_OUT), "admin": uid in ADMINS,
               "tx": [{"amount": str(t["amount"]), "note": t["note"], "at": t["at"]} for t in tx]}
        if uid in ADMINS:
            me = (await bot.me()).username
            rows = await db.fetch("SELECT * FROM w_checks WHERE active AND remaining>0 ORDER BY created DESC LIMIT 30")
            res["checks"] = [{"code": r["code"], "amount": str(r["amount"]), "left": r["remaining"],
                              "total": r["total"], "link": f"https://t.me/{me}?start={r['code']}"} for r in rows]
        return res


    async def claim(uid, code):
        async with db.acquire() as c, c.transaction():
            if not await c.fetchval("INSERT INTO w_claims VALUES($1,$2) ON CONFLICT DO NOTHING RETURNING 1", code, uid):
                raise Fail("Вы уже активировали этот чек")
            amount = await c.fetchval("UPDATE w_checks SET remaining=remaining-1 WHERE code=$1 AND active "
                                      "AND remaining>0 RETURNING amount", code)
            if amount is None:
                raise Fail("Чек закончился или отключён")
            await move(c, uid, amount, "Активация чека · BlackFlow Limited Corporation")


    async def transfer(me, acc, amount):
        async with db.acquire() as c, c.transaction():
            to = await c.fetchval("SELECT id FROM w_users WHERE acc=$1", acc)
            if not to or to == me["id"]:
                raise Fail("Счёт получателя не найден")
            await move(c, me["id"], -amount, f"Перевод на {acc}")
            await move(c, to, amount, f"Перевод от {me['acc']}")
        await notify(to, f"Вам перевели <b>{amount} $</b> со счёта <code>{me['acc']}</code>")


    async def withdraw(me, amount):
        if amount < MIN_OUT:
            raise Fail(f"Минимальный вывод {MIN_OUT} $")
        async with db.acquire() as c, c.transaction():
            u = await c.fetchrow("SELECT verify FROM w_users WHERE id=$1 FOR UPDATE", me["id"])
            if u["verify"] != "ok":
                raise Fail("Сначала пройдите верификацию")
            if await c.fetchval("SELECT 1 FROM w_out WHERE user_id=$1 AND status='pending'", me["id"]):
                raise Fail("Заявка уже в обработке")
            await move(c, me["id"], -amount, "Вывод на CryptoBot")
            wid = await c.fetchval("INSERT INTO w_out(user_id,amount) VALUES($1,$2) RETURNING id", me["id"], amount)
        await notify(ADMIN, f"Вывод W#{wid}\n{html.escape(me['name'])} (<code>{me['id']}</code>)\n<b>{amount} $</b>",
                     M(inline_keyboard=[[B(text="Отправить ссылку", callback_data=f"w:pay:{wid}", style="success"),
                                         B(text="Отклонить", callback_data=f"w:no:{wid}", style="danger")]]))


    async def verify(request, me):
        """Фото пересылается админу и на сервере не сохраняется."""
        if me["verify"] != "none":
            raise Fail("Документ уже на проверке или подтверждён")
        field = (await request.post()).get("photo")
        if not hasattr(field, "file"):
            raise Fail("Выберите фото")
        raw = field.file.read()
        kb = M(inline_keyboard=[[B(text="Подтвердить", callback_data=f"v:ok:{me['id']}", style="success"),
                                 B(text="Отклонить", callback_data=f"v:no:{me['id']}", style="danger")]])
        try:
            await bot.send_photo(ADMIN, BufferedInputFile(raw, "doc.jpg"), reply_markup=kb, protect_content=True,
                                 caption=f"Верификация\n{html.escape(me['name'])} (<code>{me['id']}</code>)\n"
                                         "Проверьте: есть 18 лет. После решения фото удалится из чата.")
        except Exception as e:
            log.warning("verify: %s", e)
            raise Fail("Не удалось отправить. Нужно фото JPG или PNG до 10 МБ")
        await db.execute("UPDATE w_users SET verify='pending' WHERE id=$1", me["id"])


    # ---------- бот ----------
    @dp.message(CommandStart(), F.chat.type == "private")
    async def start(m: Message):
        await user(m.from_user.id, m.from_user.first_name)
        parts = m.text.split(maxsplit=1)
        code = parts[1] if len(parts) > 1 and re.fullmatch(r"[\w-]{10,40}", parts[1]) else ""
        await m.answer("<b>Crypto Blos</b>\n" + ("Вам отправили чек. Откройте кошелёк, чтобы получить."
                       if code else "Кошелёк для выплат работникам компании.\nВыплаты приходят чеками CryptoBot."),
                       reply_markup=M(inline_keyboard=[[B(text="Получить чек" if code else "Открыть кошелёк",
                           web_app=WebAppInfo(url=URL + (f"?check={code}" if code else "")), style="primary")]]))


    @dp.callback_query(F.from_user.id == ADMIN, F.data.regexp(r"^(v|w):(ok|no|pay):\d+$"))
    async def decide(c: CallbackQuery):
        kind, action, num = c.data.split(":")
        num = int(num)
        if kind == "v":
            status = "ok" if action == "ok" else "none"
            done = await db.fetchval("UPDATE w_users SET verify=$2 WHERE id=$1 AND verify='pending' RETURNING 1",
                                     num, status)
            await c.answer("Готово" if done else "Уже обработано")
            if done:
                await notify(num, "Личность подтверждена, вывод открыт." if status == "ok"
                             else "Фото отклонено. Отправьте чёткое фото ещё раз.")
            await c.message.delete()
            return
        await c.answer()
        if action == "pay":
            return await c.message.answer(f"Ответьте на это сообщение ссылкой на чек CryptoBot. W#{num}",
                                          reply_markup=ForceReply())
        async with db.acquire() as con, con.transaction():
            r = await con.fetchrow("UPDATE w_out SET status='rejected' WHERE id=$1 AND status='pending' "
                                   "RETURNING user_id,amount", num)
            if r:
                await move(con, r["user_id"], r["amount"], "Возврат: вывод отклонён")
        if r:
            await notify(r["user_id"], f"Вывод {r['amount']} $ отклонён, сумма возвращена.")
        await c.message.edit_text(f"W#{num}: " + ("отклонён" if r else "уже обработан"))


    @dp.message(F.from_user.id == ADMIN, F.reply_to_message, F.text)
    async def send_link(m: Message):
        found = re.search(r"W#(\d+)", m.reply_to_message.text or "")
        link = m.text.strip()
        if not found or not re.fullmatch(r"https://t\.me/\S+", link):
            return await m.answer("Ответьте на запрос ссылкой вида https://t.me/...")
        r = await db.fetchrow("UPDATE w_out SET status='paid' WHERE id=$1 AND status='pending' "
                              "RETURNING user_id,amount", int(found.group(1)))
        if not r:
            return await m.answer("Заявка уже закрыта")
        await notify(r["user_id"], f"Выплата <b>{r['amount']} $</b>",
                     M(inline_keyboard=[[B(text="Получить", url=link, style="success")]]))
        await m.answer(f"Ссылка отправлена. Если не дошла, ID: <code>{r['user_id']}</code>")


    # ---------- мини-апп ----------
    async def page(request):
        return web.Response(text=PAGE, content_type="text/html")

    PAGE = """<!doctype html><html lang="ru"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover">
    <script src="https://telegram.org/js/telegram-web-app.js"></script>
    <link href="https://fonts.googleapis.com/css2?family=Onest:wght@400;600&family=Unbounded:wght@500;700&display=swap" rel="stylesheet">
    <style>
    *{box-sizing:border-box;margin:0}
    html,body{touch-action:pan-x pan-y}
    body{background:#0c1130;color:#eef0ff;font:16px Onest,system-ui,sans-serif;padding:16px 16px calc(96px + env(safe-area-inset-bottom))}
    h1{font:700 17px Unbounded,sans-serif;margin-bottom:14px;display:flex;gap:10px;align-items:center}
    h2{font:500 15px Unbounded,sans-serif;margin:22px 0 10px}
    .card{position:relative;overflow:hidden;border-radius:24px;padding:22px;background:linear-gradient(135deg,#4b5cf0,#7a3fc4 60%,#b8467f);min-height:200px}
    .card svg.wave{position:absolute;right:-50px;top:-40px;width:260px;opacity:.28;pointer-events:none}
    .sum{position:relative;font:700 38px Unbounded,sans-serif;margin:34px 0 28px;overflow-wrap:anywhere;cursor:pointer;user-select:none}
    .acc{display:flex;justify-content:space-between;align-items:center;letter-spacing:.08em}
    button{font:600 15px Onest,sans-serif;border:0;border-radius:14px;padding:13px 16px;background:#e9c46a;color:#191634;width:100%;cursor:pointer}
    button:disabled{opacity:.5}
    input{width:100%;font:inherit;color:inherit;background:#171e47;border:1px solid #333c78;border-radius:14px;padding:13px;margin-bottom:10px}
    .row{display:flex;justify-content:space-between;gap:12px;padding:13px 0;border-bottom:1px solid #252d61}
    .row small,p{color:#a3a9d6;font-size:13px;display:block}p{margin-bottom:12px;line-height:1.5}
    .plus{color:#7fe0b0}
    nav{position:fixed;left:0;right:0;bottom:0;display:flex;background:#141a40;padding:8px 8px calc(8px + env(safe-area-inset-bottom))}
    nav button{background:none;color:#8990c4;font-size:12px;padding:6px}
    nav button.on{color:#e9c46a}
    svg.i{width:24px;height:24px;display:block;margin:0 auto 4px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
    section{display:none}section.on{display:block}
    [hidden]{display:none!important}
    </style></head><body>
    <h1><svg width="30" height="30" viewBox="0 0 32 32"><path d="M16 2l12 7v14l-12 7-12-7V9z" fill="#e9c46a"/><path d="M20 11.500a6 6 0 100 9" fill="none" stroke="#0c1130" stroke-width="3" stroke-linecap="round"/></svg>Crypto Blos</h1>

    <section id="home" class="on">
    <div class="card"><svg class="wave" viewBox="0 0 200 200" fill="none" stroke="#fff"><circle cx="100" cy="100" r="30"/><circle cx="100" cy="100" r="50"/><circle cx="100" cy="100" r="70"/><circle cx="100" cy="100" r="90"/></svg>
    <div id="name"></div><div class="sum" id="bal">…</div>
    <div class="acc"><span id="acc"></span></div></div>
    <div id="claimBox" hidden style="margin-top:14px"><button id="claim">Получить чек</button></div>
    <h2>История</h2><div id="tx"></div>
    </section>

    <section id="send"><h2>Перевод</h2>
    <input id="to" placeholder="Номер счёта CB…"><input id="sendSum" inputmode="decimal" placeholder="Сумма, $">
    <button id="doSend">Перевести</button></section>

    <section id="out"><h2>Вывод на CryptoBot</h2><p id="hint"></p>
    <div id="kyc"><p>Пришлите фото водительских прав. Оставьте видимыми только ФИО и дату рождения, всё остальное (фото лица, номер, адрес) закройте. Фото увидит только администратор, на сервере оно не хранится. Отправляя его, вы соглашаетесь на эту проверку.</p>
    <input type="file" id="photo" accept="image/jpeg,image/png"><button id="doKyc">Отправить на проверку</button></div>
    <div id="wd"><input id="outSum" inputmode="decimal" placeholder="Сумма, $"><button id="doOut">Вывести</button></div></section>

    <section id="adm"><h2>Новый чек</h2>
    <input id="cSum" inputmode="decimal" placeholder="Сумма одной активации, $"><input id="cNum" inputmode="numeric" placeholder="Количество активаций">
    <button id="doCheck">Создать чек</button><h2>Активные чеки</h2><div id="checks"></div></section>

    <nav></nav>
    <script>
    const tg=Telegram.WebApp;tg.ready();tg.expand();tg.setHeaderColor('#0c1130');
    document.addEventListener('gesturestart',e=>e.preventDefault());
    const $=id=>document.getElementById(id);
    let code=new URLSearchParams(location.search).get('check'),S,hide=false;
    const tabs=[['home','Кошелёк','M3 7h16a2 2 0 012 2v9a2 2 0 01-2 2H5a2 2 0 01-2-2V6a2 2 0 012-2h12M16 13h2'],
    ['send','Перевод','M21 3L10 14M21 3l-7 18-4-7-7-4z'],
    ['out','Вывод','M12 15V3m-5 5l5-5 5 5M4 15v4a2 2 0 002 2h12a2 2 0 002-2v-4'],
    ['adm','Админ','M12 3l8 3v6c0 5-4 8-8 9-4-1-8-4-8-9V6zM9 12l2 2 4-4']];
    tabs.forEach(([id,label,d])=>{const b=document.createElement('button');b.id='t_'+id;
    b.innerHTML=`<svg class="i" viewBox="0 0 24 24"><path d="${d}"/></svg>${label}`;
    b.onclick=()=>{document.querySelectorAll('section,nav button').forEach(e=>e.classList.remove('on'));$(id).classList.add('on');b.classList.add('on')};
    document.querySelector('nav').append(b)});
    $('t_home').classList.add('on');$('t_adm').hidden=true;
    async function call(action,body){
     const file=body instanceof FormData,headers={'X-Init-Data':tg.initData};
     if(!file)headers['Content-Type']='application/json';
     try{const r=await fetch('/wallet/api/'+action,{method:'POST',headers,body:file?body:JSON.stringify(body||{})});
      const d=await r.json();if(!r.ok){tg.showAlert(d.error);return false}S=d;draw();return true}
     catch(e){tg.showAlert('Нет связи, попробуйте ещё раз');return false}}
    function row(box,title,sub,right,cls){const r=document.createElement('div');r.className='row';
     const a=document.createElement('div'),s=document.createElement('small'),b=document.createElement('div');
     a.textContent=title;s.textContent=sub;a.append(s);b.textContent=right;b.className=cls||'';r.append(a,b);box.append(r);return b}
    function copy(t){navigator.clipboard.writeText(t).then(()=>tg.showAlert('Скопировано'),()=>tg.showAlert(t))}
    function showBal(){$('bal').textContent=hide?'******':Number(S.balance).toLocaleString('ru',{minimumFractionDigits:2})+' $'}
    $('bal').onclick=()=>{if(!S)return;hide=!hide;showBal()};
    function draw(){
     $('name').textContent=S.name;showBal();
     $('acc').textContent=S.acc;$('t_adm').hidden=!S.admin;$('claimBox').hidden=!code;
     $('tx').textContent=S.tx.length?'':'Операций пока нет';
     S.tx.forEach(t=>row($('tx'),t.note,t.at,(t.amount>0?'+':'')+t.amount+' $',t.amount>0?'plus':''));
     $('kyc').hidden=S.verify!=='none';$('wd').hidden=S.verify!=='ok';
     $('hint').textContent=`Минимум ${S.min} $. `+({none:'Для вывода нужна верификация.',pending:'Документ на проверке.',ok:'Личность подтверждена.'})[S.verify];
     $('checks').textContent='';(S.checks||[]).forEach(c=>{const b=row($('checks'),c.amount+' $',`Осталось ${c.left} из ${c.total}`,'');
      [['Копировать ссылку',()=>copy(c.link)],['Отключить',()=>call('off',{code:c.code})]].forEach(([t,f])=>{
       const x=document.createElement('button');x.textContent=t;x.onclick=f;x.style.margin='3px 0';b.append(x)})})}
    function on(id,fn){$(id).onclick=async()=>{$(id).disabled=true;try{await fn()}finally{$(id).disabled=false}}}
    on('claim',async()=>{if(await call('claim',{code})){code=null;draw();tg.showAlert('Чек получен')}});
    on('doSend',async()=>{if(await call('transfer',{acc:$('to').value,amount:$('sendSum').value})){$('sendSum').value='';tg.showAlert('Переведено')}});
    on('doOut',async()=>{if(await call('withdraw',{amount:$('outSum').value})){$('outSum').value='';tg.showAlert('Заявка отправлена')}});
    on('doKyc',async()=>{const f=new FormData(),p=$('photo').files[0];if(!p)return tg.showAlert('Выберите фото');f.append('photo',p);
     if(await call('verify',f))$('photo').value=''});
    on('doCheck',async()=>{if(await call('create',{amount:$('cSum').value,count:$('cNum').value}))tg.showAlert('Чек создан, ссылка ниже')});
    call('state');
    </script></body></html>"""

    return SimpleNamespace(setup=setup, run=run)


wallet = make_wallet()


async def main():
    global http
    await init_db()
    await load_channels()
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as http:
        await start_webhooks()
        notifier = asyncio.create_task(notify_loop())
        await bot.delete_webhook()
        await asyncio.gather(dp.start_polling(bot, handle_signals=False), run_blackflow(), run_shots(SNOV), run_shots(BOT4), wallet.run())


if __name__ == "__main__":
    asyncio.run(main())
