"""Crypto Blos: внутренний кошелёк выплат команды (бот + мини-апп)."""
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
    global db, URL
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
                   if code else "Кошелёк выплат команды."),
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
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<link href="https://fonts.googleapis.com/css2?family=Onest:wght@400;600&family=Unbounded:wght@500;700&display=swap" rel="stylesheet">
<style>
*{box-sizing:border-box;margin:0}
body{background:#0c1130;color:#eef0ff;font:16px Onest,system-ui,sans-serif;padding:16px 16px calc(96px + env(safe-area-inset-bottom))}
h1{font:700 17px Unbounded,sans-serif;margin-bottom:14px;display:flex;gap:10px;align-items:center}
h2{font:500 15px Unbounded,sans-serif;margin:22px 0 10px}
.card{position:relative;overflow:hidden;border-radius:24px;padding:22px;background:linear-gradient(135deg,#4b5cf0,#7a3fc4 60%,#b8467f);min-height:200px}
.card svg.wave{position:absolute;right:-50px;top:-40px;width:260px;opacity:.28}
.sum{font:700 38px Unbounded,sans-serif;margin:34px 0 28px;overflow-wrap:anywhere}
.acc{display:flex;justify-content:space-between;align-items:center;letter-spacing:.08em}
button{font:600 15px Onest,sans-serif;border:0;border-radius:14px;padding:13px 16px;background:#e9c46a;color:#191634;width:100%;cursor:pointer}
button:disabled{opacity:.5}
.acc button{width:auto;padding:7px 12px;background:#ffffff2e;color:#fff;letter-spacing:0}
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
<div class="acc"><span id="acc"></span><button id="copy">Копировать</button></div></div>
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
const $=id=>document.getElementById(id);
let code=new URLSearchParams(location.search).get('check'),S;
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
function draw(){
 $('name').textContent=S.name;$('bal').textContent=Number(S.balance).toLocaleString('ru',{minimumFractionDigits:2})+' $';
 $('acc').textContent=S.acc;$('t_adm').hidden=!S.admin;$('claimBox').hidden=!code;
 $('tx').textContent=S.tx.length?'':'Операций пока нет';
 S.tx.forEach(t=>row($('tx'),t.note,t.at,(t.amount>0?'+':'')+t.amount+' $',t.amount>0?'plus':''));
 $('kyc').hidden=S.verify!=='none';$('wd').hidden=S.verify!=='ok';
 $('hint').textContent=`Минимум ${S.min} $. `+({none:'Для вывода нужна верификация.',pending:'Документ на проверке.',ok:'Личность подтверждена.'})[S.verify];
 $('checks').textContent='';(S.checks||[]).forEach(c=>{const b=row($('checks'),c.amount+' $',`Осталось ${c.left} из ${c.total}`,'');
  [['Копировать ссылку',()=>copy(c.link)],['Отключить',()=>call('off',{code:c.code})]].forEach(([t,f])=>{
   const x=document.createElement('button');x.textContent=t;x.onclick=f;x.style.margin='3px 0';b.append(x)})})}
function on(id,fn){$(id).onclick=async()=>{$(id).disabled=true;try{await fn()}finally{$(id).disabled=false}}}
on('copy',()=>copy(S.acc));
on('claim',async()=>{if(await call('claim',{code})){code=null;draw();tg.showAlert('Чек получен')}});
on('doSend',async()=>{if(await call('transfer',{acc:$('to').value,amount:$('sendSum').value})){$('sendSum').value='';tg.showAlert('Переведено')}});
on('doOut',async()=>{if(await call('withdraw',{amount:$('outSum').value})){$('outSum').value='';tg.showAlert('Заявка отправлена')}});
on('doKyc',async()=>{const f=new FormData(),p=$('photo').files[0];if(!p)return tg.showAlert('Выберите фото');f.append('photo',p);
 if(await call('verify',f))$('photo').value=''});
on('doCheck',async()=>{if(await call('create',{amount:$('cSum').value,count:$('cNum').value}))tg.showAlert('Чек создан, ссылка ниже')});
call('state');
</script></body></html>"""
