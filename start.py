"""Запуск всех ботов вместе с Crypto Blos: python start.py"""
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
# ваш основной файл находится сам, переименовывать его не нужно
found = [f for f in here.glob("*.py") if f.name not in ("start.py", "pravki.py", "wallet.py")
         and "def make_shots(cfg)" in f.read_text(encoding="utf-8")]
if len(found) != 1:
    sys.exit(f"Рядом должен быть ровно один основной файл бота, найдено: {[f.name for f in found]}")
path = found[0]
code = path.read_text(encoding="utf-8")
sys.path.insert(0, str(here))


def sub(old, new):
    global code
    if code.count(old) != 1:
        sys.exit(f"Не найдено место для вставки: {old!r}. Файл не изменён.")
    code = code.replace(old, new)


sub("import aiohttp\n", "import aiohttp\nimport wallet\n")
sub("    app = web.Application()\n", "    app = web.Application(client_max_size=10 * 1024 ** 2)\n")
sub("    runner = web.AppRunner(app, access_log=None)\n",
    "    await wallet.setup(app, db, PUBLIC_URL)\n    runner = web.AppRunner(app, access_log=None)\n")
sub("run_shots(SNOV), run_shots(BOT4))", "run_shots(SNOV), run_shots(BOT4), wallet.run())")
sub("goal=BOT4_GOAL, help=BOT4_HELP,", "goal=BOT4_GOAL, need_link=True, help=BOT4_HELP,")

# обработчик ссылки должен стоять раньше остальных обработчиков сообщений
sub('    @dp.message(F.photo, F.chat.type == "private")\n    async def shot',
    '''    @dp.message(F.from_user.id == cfg.admin, F.reply_to_message, F.text, F.chat.type == "private")
    async def send_link(m: Message):
        found = re.search(r"№(\\d+)", m.reply_to_message.text or "")
        link = m.text.strip()
        if not found or not re.fullmatch(r"https://t\\.me/\\S+", link):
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
    async def shot''')

sub('        _, action, rid = c.data.split(":")\n',
    '''        _, action, rid = c.data.split(":")
        if action == "ok" and getattr(cfg, "need_link", False):
            await c.answer()
            return await c.message.answer(f"Ответьте на это сообщение ссылкой на выплату по заявке №{rid}",
                                          reply_markup=ForceReply())
''')

# запускаем бота вместе с кошельком, ваш файл на диске не меняется
exec(compile(code, str(path), "exec"), {"__name__": "__main__", "__file__": str(path)})
