import asyncio
import io
import random
import re
import string
import time
import urllib.parse
from datetime import datetime, timedelta
import aiohttp
import qrcode
from pyrogram import Client, filters, enums
from pyrogram.types import (
    InlineKeyboardMarkup, InlineKeyboardButton,
    InlineQueryResultArticle, InputTextMessageContent
)
from pyrogram.errors import UserNotParticipant, FloodWait
from config import Config
from Script import Script
from fonts import apply_font, FONT_LABELS
from database import db, ist_now, format_ist
from web_stream import start_web_server, build_links

app = Client(
    "MovieFilterProV3",
    api_id=Config.API_ID,
    api_hash=Config.API_HASH,
    bot_token=Config.BOT_TOKEN
)

PENDING_VERIFY = {}
USER_COOLDOWN = {}
SHORTENER_IDX = 0

HINDI_DAYS = {
    "Monday": "Somwar (Monday)",
    "Tuesday": "Mangalwar (Tuesday)",
    "Wednesday": "Budhwar (Wednesday)",
    "Thursday": "Guruwar (Thursday)",
    "Friday": "Shukrawar (Friday)",
    "Saturday": "Shaniwar (Saturday)",
    "Sunday": "Raviwar (Sunday)"
}

def f_txt(text: str, section: str = "welcome") -> str:
    style = db.data["settings"].get("fonts", {}).get(section, "normal")
    return apply_font(text, style)

def format_size(size_bytes: int) -> str:
    if not size_bytes:
        return "N/A"
    for unit in ["B", "KB", "MB", "GB"]:
        if size_bytes < 1024:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024
    return f"{size_bytes:.1f} TB"

async def send_log(client, text: str):
    target = Config.LOG_CHANNEL_ID if Config.LOG_CHANNEL_ID else Config.ADMIN_ID
    try:
        await client.send_message(target, text, disable_web_page_preview=True)
    except Exception as e:
        print(f"Log Error: {e}")

async def check_force_sub(client, user_id: int):
    if user_id == Config.ADMIN_ID:
        return True, []
    missing = []
    for ch in db.data.get("fsub_channels", []):
        try:
            member = await client.get_chat_member(ch, user_id)
            if member.status in [enums.ChatMemberStatus.BANNED, enums.ChatMemberStatus.LEFT]:
                missing.append(ch)
        except UserNotParticipant:
            missing.append(ch)
        except Exception:
            pass
    return len(missing) == 0, missing

def build_fsub_buttons(missing_channels, retry_url: str):
    rows = []
    for ch in missing_channels:
        link = ch if str(ch).startswith("http") else f"https://t.me/{str(ch).replace('@', '')}"
        rows.append([InlineKeyboardButton(f"📢 Join {ch}", url=link)])
    rows.append([InlineKeyboardButton("🔄 Try Again", url=retry_url)])
    return InlineKeyboardMarkup(rows)

async def get_shortlink(url: str) -> str:
    global SHORTENER_IDX
    pool = db.data.get("shorteners", [])
    if not pool:
        return url
    chosen = pool[SHORTENER_IDX % len(pool)]
    SHORTENER_IDX += 1
    api_url = f"https://{chosen['domain']}/api?api={chosen['api']}&url={urllib.parse.quote(url)}"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(api_url, timeout=10) as resp:
                data = await resp.json()
                if data.get("status") == "success" and data.get("shortenedUrl"):
                    return data["shortenedUrl"]
    except Exception as e:
        print(f"Shortener Error: {e}")
    return url

async def fetch_imdb_info(query: str):
    clean_q = urllib.parse.quote(query.strip())
    url = f"https://v3.sg.media-imdb.com/suggestion/x/{clean_q}.json"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=6) as resp:
                data = await resp.json()
                items = [d for d in data.get("d", []) if d.get("l")]
                if items:
                    top = items[0]
                    return {
                        "title": top.get("l"),
                        "year": top.get("y", ""),
                        "actors": top.get("s", ""),
                        "poster": top.get("i", {}).get("imageUrl", ""),
                        "suggestions": [x.get("l") for x in items[:3]]
                    }
    except Exception:
        pass
    return None

async def fetch_monthly_upcoming():
    now = ist_now()
    end = now + timedelta(days=30)
    entries = []
    # Manual entries first
    for item in db.data.get("upcoming", []):
        entries.append(item)

    if Config.TMDB_API_KEY:
        d1 = now.strftime("%Y-%m-%d")
        d2 = end.strftime("%Y-%m-%d")
        for rtype, plat in [("3", "🎭 Theatre"), ("4", "📺 OTT / Digital")]:
            url = (
                f"https://api.themoviedb.org/3/discover/movie?api_key={Config.TMDB_API_KEY}"
                f"&region=IN&primary_release_date.gte={d1}&primary_release_date.lte={d2}"
                f"&with_release_type={rtype}&sort_by=primary_release_date.asc"
            )
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.get(url, timeout=8) as resp:
                        data = await resp.json()
                        for m in data.get("results", [])[:15]:
                            rdate = m.get("release_date", "")
                            if not rdate:
                                continue
                            dt = datetime.strptime(rdate, "%Y-%m-%d")
                            entries.append({
                                "title": m.get("title"),
                                "date": rdate,
                                "day": HINDI_DAYS.get(dt.strftime("%A"), dt.strftime("%A")),
                                "pretty_date": dt.strftime("%d %B %Y"),
                                "platform": plat,
                                "lang": m.get("original_language", "IN").upper()
                            })
            except Exception:
                pass
    entries.sort(key=lambda x: x.get("date", "9999-99-99"))
    return entries

async def auto_delete_task(messages, delay: int):
    await asyncio.sleep(delay)
    for m in messages:
        try:
            await m.delete()
        except Exception:
            pass

# --- STARTUP & BACKGROUND EXPIRY WORKER ---
async def expiry_watcher():
    while True:
        await asyncio.sleep(3600)
        now = int(time.time())
        changed = False
        for uid, info in list(db.data["vip"].items()):
            if not isinstance(info, dict):
                continue
            exp = info.get("expiry", 0)
            if 0 < (exp - now) <= 86400 and not info.get("reminded"):
                info["reminded"] = True
                changed = True
                try:
                    await app.send_message(
                        int(uid),
                        f"⏳ **VIP Expiry Alert!**\nAapka VIP Plan kal ({format_ist(exp)}) khatam ho raha hai. Renew karne ke liye /vip bhejein!"
                    )
                    await send_log(app, f"⚠️ **VIP Expiring Soon:** User `{uid}` | Expiry: {format_ist(exp)}")
                except Exception:
                    pass
            elif exp <= now:
                del db.data["vip"][uid]
                changed = True
                await send_log(app, f"❌ **VIP Expired:** User `{uid}` | Ended at {format_ist(now)}")
        if changed:
            db.save()

async def startup_tasks():
    await asyncio.sleep(3)
    if Config.BASE_URL:
        await start_web_server(app)
    now_str = format_ist(int(time.time()))
    summary = (
        f"🚀 **MovieFilterPro v3.0 Online!**\n"
        f"• **Time:** {now_str}\n"
        f"• **Total Files:** {len(db.data['files'])} | **Users:** {len(db.data['users'])}\n"
        f"• **Status:** All Systems Active ⚡"
    )
    await send_log(app, summary)

    if db.data["settings"].get("startup_user_notify", True):
        users = [int(u) for u in db.data["users"].keys() if int(u) not in db.data.get("banned", [])]
        for uid in users:
            try:
                await app.send_message(
                    uid,
                    "⚡ **Bot Online & Updated!**\nAb aap nayi movies, web series, `/upcoming` releases aur `/tv` dekh sakte hain. Movie ka naam likh kar bhejein! 🎬"
                )
                await asyncio.sleep(0.05)
            except FloodWait as fw:
                await asyncio.sleep(fw.value)
            except Exception:
                pass

# --- UNAUTHORIZED GROUP / CHANNEL PROTECTION ---
@app.on_message(filters.new_chat_members)
async def protect_new_group(client, message):
    me = await client.get_me()
    for member in message.new_chat_members:
        if member.id == me.id:
            chat_id = message.chat.id
            adder = message.from_user
            if adder and adder.id == Config.ADMIN_ID:
                if chat_id not in db.data["allowed_chats"]:
                    db.data["allowed_chats"].append(chat_id)
                    db.save()
                return await message.reply_text("✅ **Admin Approved Group!** Bot yahan active hai.")
            if chat_id not in db.data.get("allowed_chats", []):
                await message.reply_text(
                    f"⚠️ **Unauthorized Group / Channel!**\n"
                    f"Is bot ko kisi bhi Group ya Channel mein use karne ke liye Admin ki permission zaroori hai.\n"
                    f"💬 **Contact Admin:** {Config.SUPPORT_USER}"
                )
                await send_log(
                    client,
                    f"🚨 **Unauthorized Group Add Blocked!**\n"
                    f"• **Chat:** {message.chat.title} (`{chat_id}`)\n"
                    f"• **Added By:** {adder.mention if adder else 'Unknown'} (`{adder.id if adder else 'N/A'}`)\n"
                    f"Approve karne ke liye: `/allowchat {chat_id}`"
                )
                await asyncio.sleep(2)
                await client.leave_chat(chat_id)

# --- DB CHANNEL AUTO-INDEX + AUTO-POST ---
@app.on_message(filters.channel & (filters.video | filters.document))
async def auto_index_db(client, message):
    if message.chat.id not in db.data.get("db_channels", [Config.DB_CHANNEL_ID]):
        return
    media = message.video or message.document
    if not media:
        return
    added = db.add_file(message.id, media.file_name, media.file_size, message.caption or "", message.chat.id)
    if not added:
        return
    clean_title = db.data["files"][-1]["name"]
    await send_log(client, f"📥 **New File Indexed:** `{clean_title}` ({format_size(media.file_size)}) | Total: **{len(db.data['files'])}**")

    # Trigger User Reminders
    for q_key, uid_list in list(db.data.get("reminders", {}).items()):
        if q_key in clean_title.lower():
            for uid in uid_list:
                try:
                    await client.send_message(uid, f"🔔 **Reminder Alert!** Aapki requested/upcoming movie **`{clean_title}`** ab upload ho chuki hai! Naam likh kar download karein.")
                except Exception:
                    pass
            del db.data["reminders"][q_key]
            db.save()

    # Auto-Backup every 50 files
    if len(db.data["files"]) % 50 == 0:
        try:
            await client.send_document(
                Config.LOG_CHANNEL_ID or Config.ADMIN_ID,
                "database.json",
                caption=f"💾 **Auto-Backup ({len(db.data['files'])} Files)**"
            )
        except Exception:
            pass

    # Optional Auto-Post to Public Channel
    if db.data["settings"].get("auto_post_channel"):
        ch = db.data["settings"].get("result_channel", Config.FORCE_CHANNEL)
        if ch:
            me = await client.get_me()
            deep = f"https://t.me/{me.username}?start=file_{message.id}"
            btn = InlineKeyboardMarkup([[InlineKeyboardButton("📥 Download / Watch Now", url=deep)]])
            try:
                await client.send_message(
                    f"@{str(ch).replace('@', '')}",
                    f"🎬 **New Upload:** `{clean_title}`\n📦 **Size:** {format_size(media.file_size)}\n\n{db.data['settings']['watermark']}",
                    reply_markup=btn
                )
            except Exception:
                pass

# --- DEDICATED ADMIN PANEL (/admin & /settings) ---
def build_admin_panel():
    s = db.data["settings"]
    maint = "🔴 Maintenance: ON" if s.get("maintenance") else "🟢 Maintenance: OFF"
    rmode = f"📍 Result: {s.get('result_mode', 'dm').upper()}"
    prot = "🔒 Forward Lock: ON" if s.get("protect_content") else "🔓 Forward Lock: OFF"
    boot = "🚀 Startup Alert: ON" if s.get("startup_user_notify") else "🔕 Startup Alert: OFF"
    trial = "🎁 1st File Free: ON" if s.get("first_file_free") else "❌ 1st File Free: OFF"
    apost = "📢 Auto-Post: ON" if s.get("auto_post_channel") else "📴 Auto-Post: OFF"
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(maint, callback_data="adm_tog_maint"),
         InlineKeyboardButton(rmode, callback_data="adm_cycle_rmode")],
        [InlineKeyboardButton(prot, callback_data="adm_tog_prot"),
         InlineKeyboardButton(boot, callback_data="adm_tog_boot")],
        [InlineKeyboardButton(trial, callback_data="adm_tog_trial"),
         InlineKeyboardButton(apost, callback_data="adm_tog_apost")],
        [InlineKeyboardButton("🎨 Font Studio (/fonts)", callback_data="adm_fonts_menu"),
         InlineKeyboardButton("📊 Live Bot Stats", callback_data="adm_stats")],
        [InlineKeyboardButton("🧹 Clean Duplicates", callback_data="adm_cleandb"),
         InlineKeyboardButton("💾 Backup DB Now", callback_data="adm_backup")],
        [InlineKeyboardButton("📖 Admin Commands Help", callback_data="adm_cmds"),
         InlineKeyboardButton("❌ Close Panel", callback_data="close_msg")]
    ])

@app.on_message(filters.command(["admin", "settings", "setting"]) & filters.user(Config.ADMIN_ID))
async def admin_panel_cmd(client, message):
    await message.reply_text(
        f"🛠️ **MovieFilterPro v3.0 — Admin Control Panel**\n\n"
        f"• **Watermark:** `{db.data['settings']['watermark']}`\n"
        f"• **Result Channel:** `@{db.data['settings']['result_channel']}`\n"
        f"• **Approved Chats:** `{len(db.data['allowed_chats'])}`",
        reply_markup=build_admin_panel()
    )

# --- FONT STUDIO (/fonts) ---
def build_fonts_menu():
    f = db.data["settings"]["fonts"]
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🌐 Apply Font to ALL Sections", callback_data="fsec_all")],
        [InlineKeyboardButton(f"👋 Welcome: {f['welcome']}", callback_data="fsec_welcome")],
        [InlineKeyboardButton(f"💎 VIP Plans: {f['vip']}", callback_data="fsec_vip")],
        [InlineKeyboardButton(f"📅 Upcoming: {f['upcoming']}", callback_data="fsec_upcoming")],
        [InlineKeyboardButton(f"🎬 Search/Caption: {f['search']}", callback_data="fsec_search")],
        [InlineKeyboardButton(f"📖 Help/About: {f['help']}", callback_data="fsec_help")],
        [InlineKeyboardButton("🔙 Back to Admin Panel", callback_data="adm_home")]
    ])

@app.on_message(filters.command("fonts") & filters.user(Config.ADMIN_ID))
async def fonts_cmd(client, message):
    await message.reply_text(
        "🎨 **Font Studio — Global & Individual Font Control**\n\n"
        "Chunein ki aap **sabhi messages ka ek saath** font badalna chahte hain ya **alag-alag section** ka:",
        reply_markup=build_fonts_menu()
    )

# --- ADMIN MANAGEMENT COMMANDS ---
@app.on_message(filters.command("addvip") & filters.user(Config.ADMIN_ID))
async def addvip_cmd(client, message):
    if len(message.command) < 3:
        return await message.reply_text("Usage: `/addvip USER_ID DAYS`")
    uid, days = int(message.command[1]), int(message.command[2])
    info = db.add_vip(uid, days, source="Admin Manual")
    log_msg = (
        f"💎 **VIP Activated!**\n"
        f"• **User ID:** `{uid}`\n"
        f"• **Source:** Admin Added\n"
        f"• **Juda (Start):** {format_ist(info['start'])}\n"
        f"• **Duration:** {days} Days\n"
        f"• **Kab Khatam Hoga:** {format_ist(info['expiry'])}"
    )
    await message.reply_text(log_msg)
    await send_log(client, log_msg)
    try:
        await client.send_message(uid, f"🎉 **VIP Activated!**\n• **Plan:** {days} Days\n• **Valid Till:** {format_ist(info['expiry'])}")
    except Exception:
        pass

@app.on_message(filters.command("delvip") & filters.user(Config.ADMIN_ID))
async def delvip_cmd(client, message):
    if len(message.command) < 2:
        return await message.reply_text("Usage: `/delvip USER_ID`")
    uid = int(message.command[1])
    db.remove_vip(uid)
    await message.reply_text(f"🗑️ User `{uid}` ka VIP hata diya gaya.")

@app.on_message(filters.command("genkey") & filters.user(Config.ADMIN_ID))
async def genkey_cmd(client, message):
    days = int(message.command[1]) if len(message.command) > 1 else 7
    uses = int(message.command[2]) if len(message.command) > 2 else 1
    code = "VIP" + "".join(random.choices(string.ascii_uppercase + string.digits, k=6))
    db.data["redeem_keys"][code] = {"days": days, "uses": uses}
    db.save()
    await message.reply_text(f"🎟️ **Promo Code Created!**\n• **Code:** `{code}`\n• **VIP Days:** {days}\n• **Max Users:** {uses}\n\nUser command: `/redeem {code}`")

@app.on_message(filters.command("allowchat") & filters.user(Config.ADMIN_ID))
async def allowchat_cmd(client, message):
    cid = int(message.command[1]) if len(message.command) > 1 else message.chat.id
    if cid not in db.data["allowed_chats"]:
        db.data["allowed_chats"].append(cid)
        db.save()
    await message.reply_text(f"✅ Chat `{cid}` ab Approved Whitelist mein hai!")

@app.on_message(filters.command("removechat") & filters.user(Config.ADMIN_ID))
async def removechat_cmd(client, message):
    if len(message.command) < 2:
        return await message.reply_text("Usage: `/removechat CHAT_ID`")
    cid = int(message.command[1])
    if cid in db.data["allowed_chats"]:
        db.data["allowed_chats"].remove(cid)
        db.save()
    try:
        await client.leave_chat(cid)
    except Exception:
        pass
    await message.reply_text(f"🚫 Chat `{cid}` ko whitelist se hata kar bot leave kar diya gaya.")

@app.on_message(filters.command("addupcoming") & filters.user(Config.ADMIN_ID))
async def addupcoming_cmd(client, message):
    # Format: /addupcoming Title | YYYY-MM-DD | Platform | Language
    raw = message.text.split(" ", 1)[1] if len(message.command) > 1 else ""
    parts = [p.strip() for p in raw.split("|")]
    if len(parts) < 3:
        return await message.reply_text("Usage:\n`/addupcoming Pushpa 2 | 2026-12-25 | Netflix | Hindi`")
    title, rdate, plat = parts[0], parts[1], parts[2]
    lang = parts[3] if len(parts) > 3 else "Hindi"
    dt = datetime.strptime(rdate, "%Y-%m-%d")
    db.data["upcoming"].append({
        "title": title,
        "date": rdate,
        "day": HINDI_DAYS.get(dt.strftime("%A"), dt.strftime("%A")),
        "pretty_date": dt.strftime("%d %B %Y"),
        "platform": plat,
        "lang": lang
    })
    db.save()
    await message.reply_text(f"✅ Upcoming List mein joda gaya: **{title}** ({dt.strftime('%d %B %Y')}, {plat})")

@app.on_message(filters.command("addtv") & filters.user(Config.ADMIN_ID))
async def addtv_cmd(client, message):
    raw = message.text.split(" ", 1)[1] if len(message.command) > 1 else ""
    parts = [p.strip() for p in raw.split("|")]
    if len(parts) < 3:
        return await message.reply_text("Usage:\n`/addtv Sports | Star Sports Hindi | https://stream.m3u8`")
    db.data["live_tv"].append({"category": parts[0], "name": parts[1], "url": parts[2]})
    db.save()
    await message.reply_text(f"📺 Live TV Channel Added: **{parts[1]}** ({parts[0]})")

@app.on_message(filters.command("adddb") & filters.user(Config.ADMIN_ID))
async def adddb_cmd(client, message):
    if len(message.command) < 2:
        return await message.reply_text("Usage: `/adddb -100xxxxxxxxxx`")
    cid = int(message.command[1])
    if cid not in db.data["db_channels"]:
        db.data["db_channels"].append(cid)
        db.save()
    await message.reply_text(f"✅ Multi-DB Channel Added: `{cid}`")

@app.on_message(filters.command("addfsub") & filters.user(Config.ADMIN_ID))
async def addfsub_cmd(client, message):
    if len(message.command) < 2:
        return await message.reply_text("Usage: `/addfsub @channelusername`")
    ch = message.command[1].replace("@", "")
    if ch not in db.data["fsub_channels"]:
        db.data["fsub_channels"].append(ch)
        db.save()
    await message.reply_text(f"✅ Force-Sub Channel Added: `@{ch}`")

@app.on_message(filters.command("broadcast") & filters.user(Config.ADMIN_ID))
async def broadcast_cmd(client, message):
    if not message.reply_to_message:
        return await message.reply_text("Kisi message ko reply karke `/broadcast all` ya `/broadcast free` ya `/broadcast vip` likhein.")
    target = message.command[1].lower() if len(message.command) > 1 else "all"
    users = []
    for uid_str in db.data["users"].keys():
        uid = int(uid_str)
        if uid in db.data.get("banned", []):
            continue
        if target == "vip" and not db.is_vip(uid):
            continue
        if target == "free" and db.is_vip(uid):
            continue
        users.append(uid)

    status = await message.reply_text(f"📢 Broadcasting ({target.upper()}) to **{len(users)}** users...")
    sent, failed = 0, 0
    for uid in users:
        try:
            await message.reply_to_message.copy(uid)
            sent += 1
            await asyncio.sleep(0.05)
        except Exception:
            failed += 1
    await status.edit_text(f"✅ **Broadcast Complete ({target.upper()})!**\n• Sent: **{sent}**\n• Failed/Blocked: **{failed}**")

@app.on_message(filters.command("index") & filters.user(Config.ADMIN_ID))
async def index_cmd(client, message):
    target_ch = None
    last_id = int(message.command[1]) if len(message.command) > 1 and message.command[1].isdigit() else 1000

    if message.reply_to_message and message.reply_to_message.forward_from_chat:
        fchat = message.reply_to_message.forward_from_chat
        target_ch = fchat.id
        if message.reply_to_message.forward_from_message_id:
            last_id = max(last_id, message.reply_to_message.forward_from_message_id)
        if target_ch not in db.data["db_channels"]:
            db.data["db_channels"].append(target_ch)
            db.save()
        # Force Pyrogram to cache peer from forwarded chat object
        try:
            await client.resolve_peer(target_ch)
        except Exception:
            pass

    channels_to_scan = [target_ch] if target_ch else db.data["db_channels"]
    status = await message.reply_text(f"⏳ **Direct Indexing Shuru (1 to {last_id})...**")
    added = 0
    for ch in channels_to_scan:
        try:
            for batch_start in range(1, last_id + 1, 200):
                ids = list(range(batch_start, min(batch_start + 200, last_id + 1)))
                msgs = await client.get_messages(ch, ids)
                for msg in msgs:
                    if not msg or msg.empty:
                        continue
                    media = msg.video or msg.document
                    if media and db.add_file(msg.id, media.file_name, media.file_size, msg.caption or "", ch):
                        added += 1
                await asyncio.sleep(0.4)
        except Exception as e:
            await message.reply_text(
                f"⚠️ **Channel `{ch}` Error:** `{e}`\n\n"
                f"👉 **Pakka Fix (2 Steps):**\n"
                f"1️⃣ **`South Movie Upload`** channel kholein aur usmein koi bhi ek chhota message (jaise `hi`) bhej kar delete kar dein (is se Telegram bot ko channel ka access hash bhej dega).\n"
                f"2️⃣ Uske turant baad yahan `/index` bhej dein!"
            )
    await status.edit_text(f"✅ **Indexing Complete!** Newly Added: **{added}** | Total DB: **{len(db.data['files'])}**")

@app.on_message(filters.command("genlink") & filters.user(Config.ADMIN_ID))
async def genlink_cmd(client, message):
    if not message.reply_to_message or not (message.reply_to_message.video or message.reply_to_message.document):
        return await message.reply_text("Kisi video/document ko reply karke `/genlink` bhejein.")
    media = message.reply_to_message.video or message.reply_to_message.document
    fwd = await message.reply_to_message.copy(Config.DB_CHANNEL_ID)
    db.add_file(fwd.id, media.file_name, media.file_size, message.reply_to_message.caption or "", Config.DB_CHANNEL_ID)
    me = await client.get_me()
    tg_link = f"https://t.me/{me.username}?start=file_{fwd.id}"
    dl_url, watch_url = build_links(fwd.id)
    txt = f"🔗 **Generated Links:**\n\n• **Telegram Bot Link:** `{tg_link}`"
    if dl_url:
        txt += f"\n• **Direct Download:** {dl_url}\n• **Online Stream:** {watch_url}"
    await message.reply_text(txt, disable_web_page_preview=True)

# --- USER COMMANDS ---
@app.on_message(filters.command("start") & filters.private)
async def start_cmd(client, message):
    user = message.from_user
    uid = user.id
    if uid in db.data.get("banned", []):
        return
    is_new = db.add_user(uid)
    me = await client.get_me()

    if is_new:
        await send_log(client, f"🆕 **New User Joined:** {user.mention} (`{uid}`) | {format_ist(int(time.time()))}")

    if db.data["settings"].get("maintenance") and uid != Config.ADMIN_ID:
        return await message.reply_text(f_txt(Script.MAINTENANCE_TXT.format(force_link=Config.FORCE_LINK), "help"))

    if len(message.command) > 1:
        param = message.command[1]

        # Referral Tracking
        if param.startswith("ref_") and is_new:
            ref_id = param.split("_", 1)[1]
            if ref_id.isdigit() and int(ref_id) != uid:
                db.data["referrals"][ref_id] = db.data["referrals"].get(ref_id, 0) + 1
                count = db.data["referrals"][ref_id]
                target = db.data["settings"].get("ref_target", 5)
                if count % target == 0:
                    rdays = db.data["settings"].get("ref_reward_days", 3)
                    info = db.add_vip(int(ref_id), rdays, source="Refer & Earn")
                    await send_log(client, f"🎁 **Referral VIP Unlocked!** User `{ref_id}` | +{rdays} Days | Expiry: {format_ist(info['expiry'])}")
                    try:
                        await client.send_message(int(ref_id), f"🎉 **Badhai Ho!** {target} referrals poore hone par aapko **{rdays} Days Free VIP** mila hai!")
                    except Exception:
                        pass
                db.save()

        # Verification Callback
        if param.startswith("verify_"):
            tok = param.split("_", 1)[1]
            if PENDING_VERIFY.get(uid) == tok:
                db.set_verified(uid)
                del PENDING_VERIFY[uid]
                await message.reply_text(f"✅ **Verification Successful!** Agle **{Config.VERIFY_HOURS} ghante** tak direct access unlocked hai.")
            else:
                await message.reply_text("⚠️ Link expire ho gaya hai. Dobara search karein.")
            return

        # Direct File Deep-Link
        if param.startswith("file_"):
            msg_id = int(param.split("_", 1)[1])
            ok, missing = await check_force_sub(client, uid)
            if not ok:
                return await message.reply_text(
                    Script.FORCE_SUB_TXT,
                    reply_markup=build_fsub_buttons(missing, f"https://t.me/{me.username}?start=file_{msg_id}")
                )
            return await deliver_file_with_checks(client, message.chat.id, uid, msg_id)

    prices = db.data["settings"]["prices"]
    btns = InlineKeyboardMarkup([
        [InlineKeyboardButton("📅 Upcoming Releases (1 Month)", callback_data="menu_upcoming"),
         InlineKeyboardButton("📺 Live TV & Sports", callback_data="menu_tv")],
        [InlineKeyboardButton("🔥 Trending Movies", callback_data="menu_trending"),
         InlineKeyboardButton("📌 My Watchlist", callback_data="menu_watchlist")],
        [InlineKeyboardButton(f"💎 VIP Plans (₹{prices['7']}+)", callback_data="vip_plans"),
         InlineKeyboardButton("🎁 Refer & Earn VIP", callback_data="menu_refer")],
        [InlineKeyboardButton("📖 Help", callback_data="help_menu"),
         InlineKeyboardButton("ℹ️ About", callback_data="about_menu")]
    ])
    await message.reply_text(f_txt(Script.START_TXT.format(mention=user.mention), "welcome"), reply_markup=btns)

@app.on_message(filters.command("upcoming"))
async def upcoming_cmd(client, message):
    entries = await fetch_monthly_upcoming()
    if not entries:
        return await message.reply_text("📅 Agle 30 dinon ki list abhi update ho rahi hai. Jald hi nayi releases dikhengi!")
    lines = ["📅 **NEXT 30 DAYS — OTT & THEATRE RELEASES**\n"]
    buttons = []
    for idx, item in enumerate(entries[:20], 1):
        lines.append(
            f"**{idx}. {item['title']}** ({item.get('lang', 'Hindi')})\n"
            f"   🗓️ {item['day']} — **{item['pretty_date']}**\n"
            f"   📺 Platform: **{item['platform']}**"
        )
        buttons.append([InlineKeyboardButton(f"🔔 Remind: {item['title'][:32]}", callback_data=f"rem_{item['title'][:30]}")])
    text = f_txt("\n".join(lines), "upcoming")
    await message.reply_text(text, reply_markup=InlineKeyboardMarkup(buttons[:10]))

@app.on_message(filters.command(["tv", "livetv"]))
async def livetv_cmd(client, message):
    channels = db.data.get("live_tv", [])
    if not channels:
        return await message.reply_text("📺 Abhi koi Live TV channel active nahi hai.")
    btns = []
    for idx, ch in enumerate(channels[:20]):
        btns.append([InlineKeyboardButton(f"📺 [{ch['category']}] {ch['name']}", callback_data=f"tvplay_{idx}")])
    await message.reply_text("📡 **Live TV & Sports Channels**\nApna pasandida channel chunein:", reply_markup=InlineKeyboardMarkup(btns))

@app.on_message(filters.command("redeem") & filters.private)
async def redeem_cmd(client, message):
    if len(message.command) < 2:
        return await message.reply_text("Usage: `/redeem CODE`")
    code = message.command[1].upper()
    kdata = db.data.get("redeem_keys", {}).get(code)
    if not kdata or kdata["uses"] <= 0:
        return await message.reply_text("❌ Invalid ya expired Promo Code!")
    kdata["uses"] -= 1
    if kdata["uses"] <= 0:
        del db.data["redeem_keys"][code]
    info = db.add_vip(message.from_user.id, kdata["days"], source=f"Redeem ({code})")
    await send_log(client, f"🎟️ **Promo Redeemed:** User `{message.from_user.id}` | Code `{code}` | +{kdata['days']} Days | Expiry: {format_ist(info['expiry'])}")
    await message.reply_text(f"🎉 **Code Redeemed!** Aapko **{kdata['days']} Days VIP** mil gaya hai!\nValid Till: {format_ist(info['expiry'])}")

@app.on_message(filters.command("refer") & filters.private)
async def refer_cmd(client, message):
    me = await client.get_me()
    uid = str(message.from_user.id)
    cnt = db.data["referrals"].get(uid, 0)
    target = db.data["settings"].get("ref_target", 5)
    rdays = db.data["settings"].get("ref_reward_days", 3)
    link = f"https://t.me/{me.username}?start=ref_{uid}"
    await message.reply_text(
        f"🎁 **Refer & Earn Free VIP!**\n\n"
        f"Har **{target} doston** ko invite karne par aapko **{rdays} Days Free VIP** milega!\n"
        f"• **Aapke Referrals:** {cnt}/{target}\n"
        f"• **Aapka Invite Link:**\n`{link}`"
    )

@app.on_message(filters.command("vip") & filters.private)
async def vip_cmd(client, message):
    p = db.data["settings"]["prices"]
    btns = InlineKeyboardMarkup([
        [InlineKeyboardButton(f"⚡ 7 Days — ₹{p['7']}", callback_data=f"pay_{p['7']}_7")],
        [InlineKeyboardButton(f"🔥 30 Days — ₹{p['30']}", callback_data=f"pay_{p['30']}_30")],
        [InlineKeyboardButton(f"👑 90 Days — ₹{p['90']}", callback_data=f"pay_{p['90']}_90")]
    ])
    await message.reply_text(f_txt(Script.VIP_PLANS_TXT.format(p7=p["7"], p30=p["30"], p90=p["90"]), "vip"), reply_markup=btns)

@app.on_message(filters.photo & filters.private)
async def payment_proof(client, message):
    user = message.from_user
    if user.id == Config.ADMIN_ID:
        return
    await message.forward(Config.LOG_CHANNEL_ID or Config.ADMIN_ID)
    await send_log(
        client,
        f"💳 **New VIP Payment Screenshot!**\n• **User:** {user.mention} (`{user.id}`)\n• **Time:** {format_ist(int(time.time()))}\n\nActivate:\n`/addvip {user.id} 30`"
    )
    await message.reply_text(f"✅ **Screenshot bhej diya gaya hai!** Verify hote hi aapka VIP activate ho jayega. Help: {Config.SUPPORT_USER}")

# --- DELIVER FILE WITH VERIFICATION, FREE TRIAL & STREAM LINKS ---
async def deliver_file_with_checks(client, chat_id: int, user_id: int, msg_id: int):
    uid_str = str(user_id)
    free_trial = db.data["settings"].get("first_file_free", True) and uid_str not in db.data.get("trial_used", [])

    if not db.is_verified(user_id):
        if free_trial:
            db.data["trial_used"].append(uid_str)
            db.save()
            await client.send_message(chat_id, "🎁 **Welcome Gift:** Aapki pehli movie file bina kisi verification link ke direct bheji ja rahi hai!")
        else:
            me = await client.get_me()
            tok = f"{user_id}{int(time.time())}"
            PENDING_VERIFY[user_id] = tok
            surl = await get_shortlink(f"https://t.me/{me.username}?start=verify_{tok}")
            btn = InlineKeyboardMarkup([
                [InlineKeyboardButton("🔐 Verify Now (1-Step)", url=surl)],
                [InlineKeyboardButton("💎 Buy VIP (Zero Ads)", callback_data="vip_plans")]
            ])
            return await client.send_message(chat_id, Script.VERIFY_TXT.format(verify_hours=Config.VERIFY_HOURS), reply_markup=btn)

    file_info = db.get_file(msg_id)
    if not file_info:
        return await client.send_message(chat_id, "❌ Yeh file database mein nahi mili.")

    wm = db.data["settings"]["watermark"]
    cap = f_txt(f"🎬 **{file_info['name']}**\n📦 **Size:** {format_size(file_info['size'])}\n\n{wm}", "search")
    protect = db.data["settings"].get("protect_content", False)

    extra_rows = []
    if db.data["settings"].get("web_stream"):
        dl_url, watch_url = build_links(msg_id)
        if dl_url and watch_url:
            extra_rows.append([
                InlineKeyboardButton("▶️ Watch Online", url=watch_url),
                InlineKeyboardButton("⚡ Direct Download", url=dl_url)
            ])
    extra_rows.append([
        InlineKeyboardButton("📌 Save Watchlist", callback_data=f"wl_add_{msg_id}"),
        InlineKeyboardButton("🎥 YouTube Recap", url=Config.YT_CHANNEL)
    ])

    try:
        sent = await client.copy_message(
            chat_id=chat_id,
            from_chat_id=file_info.get("chat_id", Config.DB_CHANNEL_ID),
            message_id=msg_id,
            caption=cap,
            protect_content=protect,
            reply_markup=InlineKeyboardMarkup(extra_rows)
        )
        warn = await client.send_message(
            chat_id,
            f"⏳ Copyright safety ke liye yeh file **{Config.AUTO_DELETE_SECONDS // 60} minute** mein auto-delete ho jayegi!"
        )
        asyncio.create_task(auto_delete_task([sent, warn], Config.AUTO_DELETE_SECONDS))
    except Exception as e:
        await client.send_message(chat_id, f"❌ Error: `{e}`")

# --- SMART SEARCH (DM + APPROVED GROUPS) ---
def render_results_markup(results, query: str, page: int = 0, q_filter: str = "ALL"):
    filtered = results
    if q_filter != "ALL":
        filtered = [r for r in results if q_filter.lower() in r["name"].lower()] or results

    per_page = 8
    total_pages = max(1, (len(filtered) + per_page - 1) // per_page)
    page = max(0, min(page, total_pages - 1))
    chunk = filtered[page * per_page : (page + 1) * per_page]

    rows = []
    # Quality Filter Row
    rows.append([
        InlineKeyboardButton("480p", callback_data=f"flt_480p_{query[:20]}"),
        InlineKeyboardButton("720p", callback_data=f"flt_720p_{query[:20]}"),
        InlineKeyboardButton("1080p", callback_data=f"flt_1080p_{query[:20]}"),
        InlineKeyboardButton("All", callback_data=f"flt_ALL_{query[:20]}")
    ])
    for item in chunk:
        rows.append([InlineKeyboardButton(f"📁 [{format_size(item['size'])}] {item['name'][:38]}", callback_data=f"get_{item['msg_id']}")])

    if total_pages > 1:
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton("⬅️ Prev", callback_data=f"pg_{page-1}_{q_filter}_{query[:18]}"))
        nav.append(InlineKeyboardButton(f"Page {page+1}/{total_pages}", callback_data="noop"))
        if page + 1 < total_pages:
            nav.append(InlineKeyboardButton("Next ➡️", callback_data=f"pg_{page+1}_{q_filter}_{query[:18]}"))
        rows.append(nav)

    if len(filtered) > 1:
        rows.append([InlineKeyboardButton(f"📦 Send All ({min(len(filtered), 10)} Files)", callback_data=f"batch_{query[:24]}")])
    rows.append([InlineKeyboardButton("💎 Buy VIP (Direct Download)", callback_data="vip_plans")])
    return InlineKeyboardMarkup(rows)

@app.on_message(filters.text & ~filters.command(["start", "admin", "settings", "setting", "fonts", "upcoming", "tv", "livetv", "redeem", "refer", "vip", "addvip", "delvip", "genkey", "allowchat", "removechat", "addupcoming", "addtv", "adddb", "addfsub", "broadcast", "index", "genlink"]))
async def unified_search_handler(client, message):
    if not message.from_user:
        return
    uid = message.from_user.id
    if uid in db.data.get("banned", []):
        return

    # Group Check
    if message.chat.type != enums.ChatType.PRIVATE:
        if message.chat.id not in db.data.get("allowed_chats", []):
            return

    # Anti-Flood Cooldown
    now = time.time()
    if uid != Config.ADMIN_ID and (now - USER_COOLDOWN.get(uid, 0)) < 2.0:
        return
    USER_COOLDOWN[uid] = now
    db.add_user(uid)

    if db.data["settings"].get("maintenance") and uid != Config.ADMIN_ID:
        return await message.reply_text(f_txt(Script.MAINTENANCE_TXT.format(force_link=Config.FORCE_LINK), "help"))

    query = message.text.strip()
    if len(query) < 2 or query.startswith("/"):
        return

    me = await client.get_me()
    ok, missing = await check_force_sub(client, uid)
    if not ok:
        return await message.reply_text(
            Script.FORCE_SUB_TXT,
            reply_markup=build_fsub_buttons(missing, f"https://t.me/{me.username}?start=start")
        )

    results = db.search_files(query)

    # 3-Layer Smart Spell-Check + IMDb Auto-Correct + Google Helper
    if not results:
        imdb = await fetch_imdb_info(query)
        rows = []
        spell_hint = ""
        if imdb and imdb.get("title"):
            corrected = imdb["title"]
            spell_hint = f"\n💡 **Kya aapka matlab yeh hai?** *(Tap karke copy karein)*:\n👉 `{corrected}` ({imdb.get('year', '')})\n"
            auto_res = db.search_files(corrected)
            if auto_res:
                results = auto_res
                query = corrected
            else:
                rows.append([InlineKeyboardButton(f"🔍 Search: {corrected[:35]}", callback_data=f"sug_{corrected[:30]}")])

        if not results:
            for s in db.fuzzy_suggestions(query):
                rows.append([InlineKeyboardButton(f"📁 {s[:40]}", callback_data=f"sug_{s[:30]}")])
            google_url = f"https://www.google.com/search?q={urllib.parse.quote(query + ' movie release name')}"
            rows.append([InlineKeyboardButton("🌐 Google Par Sahi Spelling Dekhein", url=google_url)])
            rows.append([InlineKeyboardButton("📩 Request This Movie", callback_data=f"req_{query[:35]}")])
            return await message.reply_text(
                f"❌ **\"{query}\" naam se koi file nahi mili!**\n{spell_hint}\n"
                f"• Google par sahi spelling check karke copy-paste karein, ya niche **Request** dabayein!",
                reply_markup=InlineKeyboardMarkup(rows)
            )

    # Respect Result Delivery Mode
    rmode = db.data["settings"].get("result_mode", "dm")
    if message.chat.type != enums.ChatType.PRIVATE and rmode == "dm":
        btn = InlineKeyboardMarkup([[InlineKeyboardButton("📩 Check Results in Bot DM", url=f"https://t.me/{me.username}?start=file_{results[0]['msg_id']}")]])
        m = await message.reply_text(f"🎬 **{len(results)} files** mili hain! Niche button dabakar DM mein lein:", reply_markup=btn)
        return asyncio.create_task(auto_delete_task([m], 120))

    if rmode == "channel" and uid != Config.ADMIN_ID:
        ch = db.data["settings"].get("result_channel", Config.FORCE_CHANNEL)
        btn = InlineKeyboardMarkup([[InlineKeyboardButton("📢 Channel Mein Dekhein & Download Karein", url=f"https://t.me/{str(ch).replace('@', '')}")]])
        return await message.reply_text(f"🎬 **{query}** ke **{len(results)}** prints hamare official channel par available hain:", reply_markup=btn)

    header = f_txt(f"🎬 **Search Results:** `{query}`\n📊 **Total Found:** {len(results)} files", "search")
    markup = render_results_markup(results, query, page=0)
    sent_msg = await message.reply_text(header, reply_markup=markup)
    if message.chat.type != enums.ChatType.PRIVATE:
        asyncio.create_task(auto_delete_task([sent_msg], 300))

# --- INLINE SEARCH MODE (@Bot movie) ---
@app.on_inline_query()
async def inline_search(client, iq):
    q = iq.query.strip()
    results = db.search_files(q) if q else db.data["files"][-10:]
    me = await client.get_me()
    articles = []
    for item in results[:20]:
        deep = f"https://t.me/{me.username}?start=file_{item['msg_id']}"
        articles.append(
            InlineQueryResultArticle(
                title=item["name"],
                description=f"Size: {format_size(item['size'])} • Tap to Download",
                input_message_content=InputTextMessageContent(f"🎬 **{item['name']}**\n📦 Size: {format_size(item['size'])}"),
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("📥 Download Now", url=deep)]])
            )
        )
    await iq.answer(articles, cache_time=10)

# --- ALL CALLBACK HANDLERS ---
@app.on_callback_query()
async def cb_handler(client, cq):
    data = cq.data
    uid = cq.from_user.id

    if data == "noop":
        return await cq.answer()
    if data == "close_msg":
        return await cq.message.delete()

    # Admin Panel Callbacks
    if uid == Config.ADMIN_ID:
        if data == "adm_home":
            return await cq.message.edit_text("🛠️ **MovieFilterPro v3.0 — Admin Control Panel**", reply_markup=build_admin_panel())
        if data == "adm_tog_maint":
            db.data["settings"]["maintenance"] = not db.data["settings"]["maintenance"]
            db.save()
            return await cq.message.edit_reply_markup(build_admin_panel())
        if data == "adm_cycle_rmode":
            modes = ["dm", "group", "channel", "hybrid"]
            cur = db.data["settings"].get("result_mode", "dm")
            db.data["settings"]["result_mode"] = modes[(modes.index(cur) + 1) % len(modes)]
            db.save()
            return await cq.message.edit_reply_markup(build_admin_panel())
        if data == "adm_tog_prot":
            db.data["settings"]["protect_content"] = not db.data["settings"]["protect_content"]
            db.save()
            return await cq.message.edit_reply_markup(build_admin_panel())
        if data == "adm_tog_boot":
            db.data["settings"]["startup_user_notify"] = not db.data["settings"]["startup_user_notify"]
            db.save()
            return await cq.message.edit_reply_markup(build_admin_panel())
        if data == "adm_tog_trial":
            db.data["settings"]["first_file_free"] = not db.data["settings"]["first_file_free"]
            db.save()
            return await cq.message.edit_reply_markup(build_admin_panel())
        if data == "adm_tog_apost":
            db.data["settings"]["auto_post_channel"] = not db.data["settings"]["auto_post_channel"]
            db.save()
            return await cq.message.edit_reply_markup(build_admin_panel())
        if data == "adm_fonts_menu":
            return await cq.message.edit_text("🎨 **Font Studio** — Section chunein:", reply_markup=build_fonts_menu())
        if data.startswith("fsec_"):
            sec = data.split("_", 1)[1]
            rows = [[InlineKeyboardButton(lbl, callback_data=f"fset_{sec}_{key}")] for key, lbl in FONT_LABELS.items()]
            rows.append([InlineKeyboardButton("🔙 Back", callback_data="adm_fonts_menu")])
            return await cq.message.edit_text(f"🎨 **{sec.upper()}** ke liye Font Style chunein:", reply_markup=InlineKeyboardMarkup(rows))
        if data.startswith("fset_"):
            _, sec, style = data.split("_", 2)
            if sec == "all":
                for k in db.data["settings"]["fonts"]:
                    db.data["settings"]["fonts"][k] = style
            else:
                db.data["settings"]["fonts"][sec] = style
            db.save()
            await cq.answer(f"✅ Font Updated: {style}")
            return await cq.message.edit_text("🎨 **Font Studio Updated!**", reply_markup=build_fonts_menu())
        if data == "adm_stats":
            now = time.time()
            vips = sum(1 for v in db.data["vip"].values() if (v["expiry"] if isinstance(v, dict) else v) > now)
            ds = db.data["daily_stats"]
            return await cq.answer(
                f"Files: {len(db.data['files'])} | Users: {len(db.data['users'])} | VIPs: {vips} | Today Searches: {ds.get('searches', 0)}",
                show_alert=True
            )
        if data == "adm_cleandb":
            rem = db.clean_duplicates()
            return await cq.answer(f"🧹 {rem} duplicate files deleted!", show_alert=True)
        if data == "adm_backup":
            db.save()
            await cq.answer("💾 Sending backup...")
            return await cq.message.reply_document("database.json", caption="💾 Manual Database Backup")
        if data == "adm_cmds":
            return await cq.message.edit_text(
                "📖 **Admin Commands:**\n"
                "• `/addvip ID DAYS` • `/delvip ID`\n"
                "• `/genkey DAYS USES` • `/broadcast all|free|vip`\n"
                "• `/addupcoming Title | YYYY-MM-DD | Platform | Lang`\n"
                "• `/addtv Cat | Name | URL` • `/genlink` (reply file)\n"
                "• `/allowchat ID` • `/removechat ID` • `/adddb ID` • `/addfsub @ch`",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="adm_home")]])
            )

    # User Menus & Actions
    if data == "help_menu":
        return await cq.message.edit_text(
            f_txt(Script.HELP_TXT.format(verify_hours=Config.VERIFY_HOURS, support=Config.SUPPORT_USER), "help"),
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="back_start")]])
        )
    if data == "about_menu":
        return await cq.message.edit_text(
            f_txt(Script.ABOUT_TXT.format(channel=f"@{Config.FORCE_CHANNEL}", auto_del=Config.AUTO_DELETE_SECONDS // 60, support=Config.SUPPORT_USER), "help"),
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="back_start")]])
        )
    if data == "back_start":
        p = db.data["settings"]["prices"]
        btns = InlineKeyboardMarkup([
            [InlineKeyboardButton("📅 Upcoming Releases (1 Month)", callback_data="menu_upcoming"),
             InlineKeyboardButton("📺 Live TV & Sports", callback_data="menu_tv")],
            [InlineKeyboardButton("🔥 Trending Movies", callback_data="menu_trending"),
             InlineKeyboardButton("📌 My Watchlist", callback_data="menu_watchlist")],
            [InlineKeyboardButton(f"💎 VIP Plans (₹{p['7']}+)", callback_data="vip_plans"),
             InlineKeyboardButton("🎁 Refer & Earn VIP", callback_data="menu_refer")],
            [InlineKeyboardButton("📖 Help", callback_data="help_menu"),
             InlineKeyboardButton("ℹ️ About", callback_data="about_menu")]
        ])
        return await cq.message.edit_text(f_txt(Script.START_TXT.format(mention=cq.from_user.mention), "welcome"), reply_markup=btns)

    if data == "menu_upcoming":
        await cq.answer()
        return await upcoming_cmd(client, cq.message)
    if data == "menu_tv":
        await cq.answer()
        return await livetv_cmd(client, cq.message)
    if data == "menu_refer":
        await cq.answer()
        cq.message.from_user = cq.from_user
        return await refer_cmd(client, cq.message)
    if data == "menu_trending":
        top = sorted(db.data.get("search_counts", {}).items(), key=lambda x: x[1], reverse=True)[:10]
        if not top:
            return await cq.answer("Abhi trending data ban raha hai!", show_alert=True)
        rows = [[InlineKeyboardButton(f"🔥 {k.title()} ({v}x)", callback_data=f"sug_{k[:30]}")] for k, v in top]
        return await cq.message.reply_text("🔥 **Top Trending Searches:**", reply_markup=InlineKeyboardMarkup(rows))
    if data == "menu_watchlist":
        wl = db.data.get("watchlist", {}).get(str(uid), [])
        if not wl:
            return await cq.answer("Aapki Watchlist abhi khali hai!", show_alert=True)
        rows = []
        for mid in wl[-15:]:
            fi = db.get_file(mid)
            if fi:
                rows.append([InlineKeyboardButton(f"🎬 {fi['name'][:40]}", callback_data=f"get_{mid}")])
        return await cq.message.reply_text("📌 **Aapki Saved Watchlist:**", reply_markup=InlineKeyboardMarkup(rows))

    if data.startswith("wl_add_"):
        mid = int(data.split("_")[2])
        wl = db.data["watchlist"].setdefault(str(uid), [])
        if mid not in wl:
            wl.append(mid)
            db.save()
        return await cq.answer("📌 Watchlist mein save ho gaya!", show_alert=True)

    if data.startswith("rem_"):
        title = data.split("_", 1)[1].lower()
        lst = db.data["reminders"].setdefault(title, [])
        if uid not in lst:
            lst.append(uid)
            db.save()
        return await cq.answer("🔔 Reminder set! Upload hote hi DM aa jayega.", show_alert=True)

    if data.startswith("req_"):
        mname = data.split("_", 1)[1]
        await cq.answer("✅ Request bhej di gayi hai!", show_alert=True)
        return await send_log(client, f"📩 **Movie Request:** `{mname}`\n• **User:** {cq.from_user.mention} (`{uid}`)")

    if data == "vip_plans":
        p = db.data["settings"]["prices"]
        btns = InlineKeyboardMarkup([
            [InlineKeyboardButton(f"⚡ 7 Days — ₹{p['7']}", callback_data=f"pay_{p['7']}_7")],
            [InlineKeyboardButton(f"🔥 30 Days — ₹{p['30']}", callback_data=f"pay_{p['30']}_30")],
            [InlineKeyboardButton(f"👑 90 Days — ₹{p['90']}", callback_data=f"pay_{p['90']}_90")],
            [InlineKeyboardButton("🔙 Back", callback_data="back_start")]
        ])
        return await cq.message.edit_text(f_txt(Script.VIP_PLANS_TXT.format(p7=p["7"], p30=p["30"], p90=p["90"]), "vip"), reply_markup=btns)

    if data.startswith("pay_"):
        _, amt, days = data.split("_")
        uri = f"upi://pay?pa={Config.UPI_ID}&pn={urllib.parse.quote(Config.UPI_NAME)}&am={amt}&cu=INR"
        qr = qrcode.make(uri)
        bio = io.BytesIO()
        bio.name = "qr.png"
        qr.save(bio, "PNG")
        bio.seek(0)
        await cq.answer()
        return await cq.message.reply_photo(
            photo=bio,
            caption=f_txt(Script.QR_PAY_TXT.format(amount=amt, days=days, upi_id=Config.UPI_ID, upi_name=Config.UPI_NAME, support=Config.SUPPORT_USER), "vip")
        )

    if data.startswith("tvplay_"):
        idx = int(data.split("_")[1])
        channels = db.data.get("live_tv", [])
        if idx >= len(channels):
            return await cq.answer("Channel not found", show_alert=True)
        ch = channels[idx]
        if not db.is_verified(uid):
            me = await client.get_me()
            tok = f"{uid}{int(time.time())}"
            PENDING_VERIFY[uid] = tok
            surl = await get_shortlink(f"https://t.me/{me.username}?start=verify_{tok}")
            return await cq.message.reply_text(
                Script.VERIFY_TXT.format(verify_hours=Config.VERIFY_HOURS),
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔐 Verify to Watch Live TV", url=surl)]])
            )
        rows = [[InlineKeyboardButton("▶️ Open Live Stream", url=ch["url"])]]
        if Config.BASE_URL and ".m3u8" in ch["url"]:
            p_url = f"{Config.BASE_URL.rstrip('/')}/tvplayer?url={urllib.parse.quote(ch['url'])}&name={urllib.parse.quote(ch['name'])}"
            rows.insert(0, [InlineKeyboardButton("🌐 Watch in Built-in Web Player", url=p_url)])
        await cq.answer()
        return await cq.message.reply_text(f"📺 **{ch['name']}** ({ch['category']})\nStream Link:\n`{ch['url']}`", reply_markup=InlineKeyboardMarkup(rows))

    if data.startswith("flt_"):
        _, qf, q = data.split("_", 2)
        res = db.search_files(q)
        await cq.answer(f"Filter: {qf}")
        return await cq.message.edit_reply_markup(render_results_markup(res, q, page=0, q_filter=qf))

    if data.startswith("pg_"):
        _, pg, qf, q = data.split("_", 3)
        res = db.search_files(q)
        await cq.answer()
        return await cq.message.edit_reply_markup(render_results_markup(res, q, page=int(pg), q_filter=qf))

    if data.startswith("sug_"):
        q = data.split("_", 1)[1]
        res = db.search_files(q)
        await cq.answer()
        if res:
            return await cq.message.reply_text(f"🎬 **Results for:** `{q}`", reply_markup=render_results_markup(res, q))
        return

    if data.startswith("batch_"):
        q = data.split("_", 1)[1]
        res = db.search_files(q)[:10]
        await cq.answer("📦 Sending all files...")
        for item in res:
            await deliver_file_with_checks(client, uid, uid, item["msg_id"])
            await asyncio.sleep(0.5)
        return

    if data.startswith("get_"):
        mid = int(data.split("_")[1])
        await cq.answer("📤 Processing...")
        return await deliver_file_with_checks(client, uid, uid, mid)

if __name__ == "__main__":
    loop = asyncio.get_event_loop()
    loop.create_task(startup_tasks())
    loop.create_task(expiry_watcher())
    print("🚀 MovieFilterPro v3.0 Running...")
    app.run()
