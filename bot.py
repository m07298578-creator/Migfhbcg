import asyncio, json, logging, os
from datetime import datetime
from html import escape
from pathlib import Path

from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.filters import Command, CommandStart
from aiogram.types import (BufferedInputFile, CallbackQuery, FSInputFile,
                           InlineKeyboardButton as Btn, InlineKeyboardMarkup, Message)

# ══════════ ВСТАВЬ СВОИ ДАННЫЕ ══════════
BOT_TOKEN = "9236776218:AAHcPULRdaCeGnghhCAdieNIgLf-kTrx_Qc"
ADMIN_ID = 8698662234          # твой ID (узнать: @userinfobot)
PRICE = "3$"
# ════════════════════════════════════════

BASE = Path(__file__).parent
DB_FILE = BASE / "db.json"
LINE = "━━━━━━━━━━━━━━━━━━"

bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
dp = Dispatcher()
dp.message.filter(F.chat.type == "private")
admin_wait = {}   # что админ сейчас вводит


# ---------- база JSON ----------
def load_db():
    if DB_FILE.exists():
        return json.loads(DB_FILE.read_text(encoding="utf-8"))
    return {"settings": {"pay_link": "", "materials": ""}, "users": {}}

db = load_db()

def save_db():
    tmp = DB_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(db, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(DB_FILE)

def get_user(tg):
    u = db["users"].setdefault(str(tg.id), {"status": "new"})
    u["name"] = tg.full_name
    u["username"] = tg.username or ""
    save_db()
    return u

def has_access(uid):
    return uid == ADMIN_ID or db["users"].get(str(uid), {}).get("status") == "paid"

async def send_backup():
    data = json.dumps(db, ensure_ascii=False, indent=2).encode()
    await bot.send_document(ADMIN_ID, BufferedInputFile(data, "db.json"),
                            caption="💾 Копия базы. Сохрани этот файл.")


# ---------- клавиатуры ----------
def kb(*rows):
    return InlineKeyboardMarkup(inline_keyboard=[list(r) for r in rows])

def cb(text, data):
    return Btn(text=text, callback_data=data)

PAY_KB = kb([cb(f"💸 Оплатить {PRICE}", "pay")])
MENU_KB = kb([cb("📂 Материалы", "materials")], [cb("👤 Мой профиль", "profile")])
ADMIN_KB = kb([cb("🔗 Ссылка на оплату", "a_pay_link")],
              [cb("📂 Ссылка на материалы", "a_materials")],
              [cb("📊 Статистика", "a_stats"), cb("💾 База", "a_backup")])


async def screen(chat_id, image, text, markup):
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
                     f"💵 Стоимость: <b>{PRICE}</b>\n"
                     "♾ Срок: <b>навсегда</b>\n"
                     "🪙 Оплату принимаем на <b>CryptoBot</b>\n"
                     f"{LINE}\n👇 Жми кнопку ниже", PAY_KB)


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
        f"💵 Сумма: <b>{PRICE}</b>\n\n"
        "1️⃣ Открой CryptoBot по кнопке\n"
        "2️⃣ Оплати счёт\n"
        "3️⃣ Вернись и нажми «Я оплатил»",
        reply_markup=kb([Btn(text="🪙 Перейти к оплате", url=link)],
                        [cb("✅ Я оплатил(а)", "paid")]))


@dp.callback_query(F.data == "paid")
async def paid(c: CallbackQuery):
    await c.answer()
    u = get_user(c.from_user)
    if has_access(c.from_user.id) or u["status"] == "pending":
        return await c.message.answer("👌 Повторно отправлять не нужно")
    u["status"] = "wait_check"
    save_db()
    await c.message.answer("🧾 <b>Отправь чек об оплате</b>\n\nСкриншот (фото) или файл 👇")


@dp.message(F.photo | F.document)
async def files(m: Message):
    uid = m.from_user.id
    if uid == ADMIN_ID:
        return await restore(m)
    u = get_user(m.from_user)
    if u["status"] != "wait_check":
        return await m.answer("ℹ️ Сначала нажми /start, затем «Оплатить» и «Я оплатил»")
    username = f"@{u['username']}" if u["username"] else "нет"
    await m.copy_to(ADMIN_ID)
    await bot.send_message(
        ADMIN_ID,
        f"💰 <b>НОВАЯ ОПЛАТА</b>\n{LINE}\n👤 {escape(u['name'])}\n"
        f"🔗 {username}\n🆔 <code>{uid}</code>\n💵 {PRICE}",
        reply_markup=kb([cb("✅ Подтвердить", f"ok:{uid}"), cb("❌ Отклонить", f"no:{uid}")]))
    u["status"] = "pending"
    save_db()
    await m.answer("⏳ <b>Чек отправлен на проверку</b>\nОжидай ответа 🤝")


@dp.callback_query(F.data.startswith(("ok:", "no:")))
async def decide(c: CallbackQuery):
    if c.from_user.id != ADMIN_ID:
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
            f"💎 Подписка: навсегда\n📅 С: {since}")
    link = db["settings"]["materials"]
    if not link:
        return await c.message.answer("📭 Материалы пока не добавлены")
    await c.message.answer("📂 <b>Твои материалы</b> 👇",
                           reply_markup=kb([Btn(text="🚀 Открыть", url=link)]),
                           protect_content=True)


# ---------- админка ----------
@dp.message(Command("admin"))
async def admin(m: Message):
    if m.from_user.id != ADMIN_ID:
        return
    admin_wait.pop(ADMIN_ID, None)
    await m.answer(f"👑 <b>АДМИН ПАНЕЛЬ</b>\n{LINE}\n"
                   f"🔗 Оплата: {escape(db['settings']['pay_link'] or 'не задана')}\n"
                   f"📂 Материалы: {escape(db['settings']['materials'] or 'не заданы')}\n\n"
                   "♻️ Чтобы восстановить базу, просто пришли сюда файл db.json",
                   reply_markup=ADMIN_KB)


@dp.callback_query(F.data.startswith("a_"))
async def admin_buttons(c: CallbackQuery):
    if c.from_user.id != ADMIN_ID:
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
    admin_wait[ADMIN_ID] = action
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


# ---------- веб-сервер для Render + UptimeRobot ----------
async def health(_):
    return web.Response(text="BLACKFLOW is alive")

async def main():
    app = web.Application()
    app.router.add_get("/", health)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.getenv("PORT", 10000))).start()
    await bot.delete_webhook()
    await dp.start_polling(bot)

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
