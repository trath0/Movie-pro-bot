import os
import re
import io
import urllib.parse
import asyncio
import aiohttp
import qrcode
from pyrogram import Client, filters, enums
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from pyrogram.errors import UserNotParticipant, FloodWait

from config import Config
from Script import script
import database as db_helper

app = Client(
    "MovieFilterPro",
    api_id=Config.API_ID,
    api_hash=Config.API_HASH,
    bot_token=Config.BOT_TOKEN,
    parse_mode=enums.ParseMode.HTML
)

user_client = None
if Config.SESSION_STRING:
    user_client = Client(
        "UserIndexer",
        api_id=Config.API_ID,
        api_hash=Config.API_HASH,
        session_string=Config.SESSION_STRING
    )

SEARCH_CACHE = {}
PAYMENT_WAIT = {}  # {user_id: {"plan": "1 Month", "amount": "49"}}

# --- Helpers ---
def get_force_chat():
    fc = str(Config.FORCE_CHANNEL).strip()
    if not fc:
        return None
    if fc.lstrip("-").isdigit():
        return int(fc)
    return fc

async def get_force_link(client):
    if Config.FORCE_LINK:
        return Config.FORCE_LINK
    fc = get_force_chat()
    if not fc:
        return None
    if isinstance(fc, str):
        return f"https://t.me/{fc}"
    try:
        chat = await client.get_chat(fc)
        return chat.invite_link or await client.export_chat_invite_link(fc)
    except Exception:
        return None

async def get_short_link(long_url: str) -> str:
    if not Config.SHORTENER_API:
        return long_url
    api_url = f"https://{Config.SHORTENER_DOMAIN}/api?api={Config.SHORTENER_API}&url={long_url}"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(api_url, timeout=10) as resp:
                data = await resp.json()
                if data.get("status") == "success" and data.get("shortenedUrl"):
                    return data.get("shortenedUrl")
    except Exception as e:
        print(f"[Shortener Error] {e}")
    return long_url

async def is_subscribed(client, user_id: int) -> bool:
    fc = get_force_chat()
    if not fc:
        return True
    try:
        member = await client.get_chat_member(fc, user_id)
        return member.status not in [enums.ChatMemberStatus.LEFT, enums.ChatMemberStatus.BANNED]
    except UserNotParticipant:
        return False
    except Exception:
        return True

async def auto_delete_task(messages: list, delay: int):
    if delay <= 0:
        return
    await asyncio.sleep(delay)
    for msg in messages:
        try:
            await msg.delete()
        except Exception:
            pass

def human_readable_size(size_bytes: int) -> str:
    if not size_bytes:
        return "LINK"
    for unit in ["B", "KB", "MB", "GB"]:
        if size_bytes < 1024:
            return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024
    return f"{size_bytes:.1f} TB"

def extract_movie_info(message):
    title = ""
    size_str = "FILE"
    if message.document:
        title = message.document.file_name or message.caption or ""
        size_str = human_readable_size(message.document.file_size)
    elif message.video:
        title = message.video.file_name or message.caption or ""
        size_str = human_readable_size(message.video.file_size)
    elif message.caption:
        title = message.caption.split("\n")[0]
        size_str = "POST"
    elif message.text:
        title = message.text.split("\n")[0]
        size_str = "LINK"

    clean_title = title.replace(".", " ").replace("_", " ").strip()
    return clean_title, size_str

def generate_upi_qr(amount: int, plan_name: str) -> io.BytesIO:
    upi_uri = (
        f"upi://pay?pa={urllib.parse.quote(Config.UPI_ID)}"
        f"&pn={urllib.parse.quote(Config.UPI_NAME)}"
        f"&am={amount}&cu=INR"
        f"&tn={urllib.parse.quote(plan_name)}"
    )
    qr = qrcode.QRCode(box_size=8, border=2)
    qr.add_data(upi_uri)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    bio = io.BytesIO()
    bio.name = "upi_qr.png"
    img.save(bio, "PNG")
    bio.seek(0)
    return bio

async def fetch_imdb_info(query: str):
    clean_q = re.sub(r"\b(1080p|720p|480p|2160p|4k|hindi|english|dual|audio|bluray|web-dl|x264|x265|hevc|s\d+|e\d+|part\d+|mp4|mkv)\b", "", query.lower())
    clean_q = re.sub(r"[^a-z0-9\s]", " ", clean_q).strip()
    words = clean_q.split()[:4]
    if not words:
        return None
    search_term = "_".join(words)
    first_char = search_term[0]
    url = f"https://v3.sg.media-imdb.com/suggestion/{first_char}/{urllib.parse.quote(search_term)}.json"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=6) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    for item in data.get("d", []):
                        if item.get("qid") in ["movie", "tvSeries", "tvMiniSeries"]:
                            return {
                                "title": item.get("l", query),
                                "year": item.get("y", "N/A"),
                                "type": "Web Series" if "tv" in item.get("qid", "") else "Movie",
                                "stars": item.get("s", "N/A"),
                                "poster": item.get("i", {}).get("imageUrl"),
                                "imdb_url": f"https://www.imdb.com/title/{item.get('id')}/"
                            }
    except Exception as e:
        print(f"[IMDb Error] {e}")
    return None

# --- Auto-Index New Posts From Database Channel ---
@app.on_message(filters.chat(Config.DB_CHANNEL_ID) & (filters.document | filters.video | filters.text))
async def auto_index_handler(client, message):
    clean_title, size_str = extract_movie_info(message)
    if not clean_title:
        return
    added = db_helper.add_movie_entry({
        "title": clean_title,
        "msg_id": message.id,
        "size": size_str
    })
    if added:
        print(f"[Indexed] {clean_title} ({size_str})")

# --- Fixed /index Scanner (Supports Both User Session & Bot API) ---
@app.on_message(filters.command(["index", "Index"]) & filters.user(Config.ADMIN_ID))
async def index_old_messages(client, message):
    db = db_helper.load_db()
    existing_ids = {m.get("msg_id") for m in db["movies"] if "msg_id" in m}

    # Mode 1: Full History Scan via SESSION_STRING
    if user_client:
        sts = await message.reply_text("<b>⏳ ᴄʜᴀɴɴᴇʟ ʜɪꜱᴛᴏʀʏ ꜱᴄᴀɴ ꜱʜᴜʀᴜ ʜᴏ ʀᴀʜɪ ʜᴀɪ...</b>")
        saved, scanned = 0, 0
        try:
            if not user_client.is_connected:
                await user_client.start()

            async for msg in user_client.get_chat_history(Config.DB_CHANNEL_ID):
                scanned += 1
                if scanned % 100 == 0:
                    try:
                        await sts.edit_text(f"<b>⏳ ꜱᴄᴀɴɴᴇᴅ: <code>{scanned}</code> | ɴᴇᴡ ꜱᴀᴠᴇᴅ: <code>{saved}</code>...</b>")
                    except Exception:
                        pass

                if msg.id in existing_ids:
                    continue

                if msg.document or msg.video or msg.text or msg.caption:
                    clean_title, size_str = extract_movie_info(msg)
                    if clean_title:
                        meta = db_helper.parse_media_metadata(clean_title)
                        entry = {"title": clean_title, "msg_id": msg.id, "size": size_str}
                        entry.update(meta)
                        db["movies"].append(entry)
                        existing_ids.add(msg.id)
                        saved += 1
        except Exception as e:
            return await sts.edit_text(f"<b>❌ ꜱᴄᴀɴ ᴇʀʀᴏʀ:</b> <code>{e}</code>")

        db_helper.save_db(db)
        return await sts.edit_text(
            f"<b>✅ ᴄʜᴀɴɴᴇʟ ꜱᴄᴀɴ ᴄᴏᴍᴘʟᴇᴛᴇ!\n\n"
            f"🔍 ᴛᴏᴛᴀʟ ꜱᴄᴀɴɴᴇᴅ: <code>{scanned}</code>\n"
            f"🆕 ɴᴇᴡ ᴍᴏᴠɪᴇꜱ ꜱᴀᴠᴇᴅ: <code>{saved}</code>\n"
            f"🎬 ᴛᴏᴛᴀʟ ᴅᴀᴛᴀʙᴀꜱᴇ: <code>{len(db['movies'])}</code></b>"
        )

    # Mode 2: Without SESSION_STRING (Reply to forwarded channel post OR Bulk Forward Guide)
    if message.reply_to_message and message.reply_to_message.forward_from_chat:
        f_chat = message.reply_to_message.forward_from_chat
        f_msg_id = message.reply_to_message.forward_from_message_id
        if f_chat.id != Config.DB_CHANNEL_ID:
            return await message.reply_text(
                f"<b>❌ ᴄʜᴀɴɴᴇʟ ɪᴅ ᴍɪꜱᴍᴀᴛᴄʜ!</b>\n"
                f"• ꜰᴏʀᴡᴀʀᴅᴇᴅ ᴄʜᴀɴɴᴇʟ: <code>{f_chat.id}</code>\n"
                f"• <code>DB_CHANNEL_ID</code>: <code>{Config.DB_CHANNEL_ID}</code>"
            )
        if f_msg_id in existing_ids:
            return await message.reply_text("<b>ℹ️ ʏᴇʜ ᴍᴏᴠɪᴇ ᴘᴇʜʟᴇ ꜱᴇ ᴅᴀᴛᴀʙᴀꜱᴇ ᴍᴇɪɴ ꜱᴀᴠᴇ ʜᴀɪ!</b>")

        clean_title, size_str = extract_movie_info(message.reply_to_message)
        if clean_title:
            db_helper.add_movie_entry({"title": clean_title, "msg_id": f_msg_id, "size": size_str})
            return await message.reply_text(f"<b>✅ ꜱᴀᴠᴇᴅ:</b> <code>{clean_title}</code>")

    await message.reply_text(
        "<b>📥 ᴘᴜʀᴀɴɪ ᴍᴏᴠɪᴇꜱ ꜱᴄᴀɴ ᴋᴀʀɴᴇ ᴋᴇ 2 ᴛᴀʀɪᴋᴇ:</b>\n\n"
        "<b>1️⃣ ꜱᴀʙꜱᴇ ᴀᴀꜱᴀɴ (10 ꜱᴇᴄᴏɴᴅ):</b> ᴀᴘɴᴇ ᴅᴀᴛᴀʙᴀꜱᴇ ᴄʜᴀɴɴᴇʟ ᴍᴇɪɴ ᴊᴀʏᴇɪɴ -> ᴘᴜʀᴀɴɪ ꜰɪʟᴇꜱ ᴋᴏ <b>ꜱᴇʟᴇᴄᴛ</b> ᴋᴀʀᴋᴇ <b>ᴜꜱɪ ᴄʜᴀɴɴᴇʟ ᴍᴇɪɴ ᴅᴏʙᴀʀᴀ ꜰᴏʀᴡᴀʀᴅ</b> ᴋᴀʀ ᴅᴇɪɴ (ʙᴏᴛ ꜱᴀʙᴋᴏ ᴀᴜᴛᴏ-ꜱᴀᴠᴇ ᴋᴀʀ ʟᴇɢᴀ).\n\n"
        "<b>2️⃣ ᴏɴᴇ-ᴄʟɪᴄᴋ ᴀᴜᴛᴏ ꜱᴄᴀɴ:</b> ʀᴀɪʟᴡᴀʏ ᴠᴀʀɪᴀʙʟᴇꜱ ᴍᴇɪɴ <code>SESSION_STRING</code> ᴀᴅᴅ ᴋᴀʀᴋᴇ <code>/index</code> ʙʜᴇᴊᴇɪɴ—ᴘᴏᴏʀᴀ ᴄʜᴀɴɴᴇʟ 1 ꜱᴇ ᴀᴀᴋʜɪʀɪ ᴛᴀᴋ ꜱᴄᴀɴ ʜᴏ ᴊᴀʏᴇɢᴀ!"
    )

# --- Admin Settings Panel (/settings) ---
def get_settings_markup():
    s = db_helper.get_settings()
    imdb_status = "✅ ON" if s.get("imdb", True) else "❌ OFF"
    mode_status = "🔘 BUTTONS" if s.get("result_mode", "button") == "button" else "📝 TEXT LINKS"
    wm_status = "✅ ON" if s.get("watermark") else "❌ OFF"
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(f"🎬 ɪᴍᴅʙ ᴘᴏꜱᴛᴇʀ & ɪɴꜰᴏ: {imdb_status}", callback_data="toggle_imdb")],
        [InlineKeyboardButton(f"📋 ʀᴇꜱᴜʟᴛ ꜱᴛʏʟᴇ: {mode_status}", callback_data="toggle_mode")],
        [InlineKeyboardButton(f"💧 ᴡᴀᴛᴇʀᴍᴀʀᴋ: {wm_status}", callback_data="toggle_wm")],
        [InlineKeyboardButton("❌ ᴄʟᴏꜱᴇ", callback_data="close_msg")]
    ])

@app.on_message(filters.command("settings") & filters.user(Config.ADMIN_ID))
async def settings_cmd(client, message):
    s = db_helper.get_settings()
    await message.reply_text(
        f"<b>⚙️ ʙᴏᴛ ᴄᴏɴᴛʀᴏʟ ᴘᴀɴᴇʟ\n\n"
        f"💧 ᴄᴜʀʀᴇɴᴛ ᴡᴀᴛᴇʀᴍᴀʀᴋ:</b>\n<code>{s.get('watermark', 'None')}</code>\n\n"
        f"<i>(ᴡᴀᴛᴇʀᴍᴀʀᴋ ʙᴀᴅᴀʟɴᴇ ᴋᴇ ʟɪʏᴇ <code>/setwatermark Your Text</code> ʙʜᴇᴊᴇɪɴ)</i>",
        reply_markup=get_settings_markup()
    )

@app.on_message(filters.command("setwatermark") & filters.user(Config.ADMIN_ID))
async def set_wm_cmd(client, message):
    if len(message.command) < 2:
        return await message.reply_text("<b>ᴜꜱᴇ:</b> <code>/setwatermark 📢 @southhindimovie476</code>")
    wm = message.text.split(" ", 1)[1].strip()
    db_helper.update_setting("watermark", wm)
    await message.reply_text(f"<b>✅ ᴡᴀᴛᴇʀᴍᴀʀᴋ ᴜᴘᴅᴀᴛᴇᴅ:</b>\n<code>{wm}</code>")

# --- Start & Deep-Links ---
@app.on_message(filters.command("start") & filters.private)
async def start_handler(client, message):
    user_id = message.from_user.id
    db_helper.add_user(user_id)

    if not await is_subscribed(client, user_id):
        f_link = await get_force_link(client)
        buttons = []
        if f_link:
            buttons.append([InlineKeyboardButton("📢 ᴊᴏɪɴ ᴄʜᴀɴɴᴇʟ", url=f_link)])
        buttons.append([InlineKeyboardButton("🔄 ᴛʀʏ ᴀɢᴀɪɴ", url=f"https://t.me/{client.me.username}?start=check")])
        return await message.reply_text(script.FORCE_SUB_TXT, reply_markup=InlineKeyboardMarkup(buttons))

    if len(message.command) > 1:
        payload = message.command[1]

        if payload == f"verify_{user_id}":
            db_helper.set_verified(user_id)
            return await message.reply_text(script.VERIFIED_SUCCESS_TXT.format(Config.VERIFY_HOURS))

        if payload.startswith("get_"):
            try:
                index = int(payload.split("_")[1])
            except ValueError:
                return

            if not db_helper.is_verified(user_id):
                verify_url = f"https://t.me/{client.me.username}?start=verify_{user_id}"
                short_link = await get_short_link(verify_url)
                btn = InlineKeyboardMarkup([
                    [InlineKeyboardButton("🔓 ᴠᴇʀɪꜰʏ ɴᴏᴡ (ꜰʀᴇᴇ)", url=short_link)],
                    [InlineKeyboardButton("💎 ʙᴜʏ ᴠɪᴘ (ɴᴏ ᴀᴅꜱ)", callback_data="vip_menu")]
                ])
                return await message.reply_text(script.VERIFY_TXT.format(Config.VERIFY_HOURS), reply_markup=btn)

            data = db_helper.load_db()
            settings = db_helper.get_settings()
            wm = settings.get("watermark", "")

            if 0 <= index < len(data["movies"]):
                movie = data["movies"][index]
                sent_msg = None
                caption_text = f"<b>🎬 {movie['title']}</b>\n"
                if movie.get("is_series"):
                    caption_text += f"📺 <b>Season:</b> {movie.get('season') or 'All'} | <b>Episode:</b> {movie.get('episode') or 'Full'}\n"
                caption_text += f"💿 <b>Quality:</b> {movie.get('quality', 'HD')} | 🗣️ <b>Language:</b> {movie.get('language', 'Hindi')}\n"
                if wm:
                    caption_text += f"\n<b>{wm}</b>"

                if "msg_id" in movie:
                    sent_msg = await client.copy_message(
                        chat_id=user_id,
                        from_chat_id=Config.DB_CHANNEL_ID,
                        message_id=movie["msg_id"],
                        caption=caption_text
                    )
                elif "url" in movie:
                    sent_msg = await message.reply_text(
                        f"{caption_text}\n\n🔗 <b>ᴅᴏᴡɴʟᴏᴀᴅ ʟɪɴᴋ:</b> {movie['url']}"
                    )

                if sent_msg and Config.AUTO_DELETE_SECONDS > 0:
                    warn_msg = await message.reply_text(script.AUTO_DEL_TXT.format(Config.AUTO_DELETE_SECONDS // 60))
                    asyncio.create_task(auto_delete_task([sent_msg, warn_msg], Config.AUTO_DELETE_SECONDS))
                return

    f_link = await get_force_link(client)
    top_row = [InlineKeyboardButton("💎 ᴠɪᴘ ᴘʟᴀɴꜱ", callback_data="vip_menu")]
    if f_link:
        top_row.insert(0, InlineKeyboardButton("📢 ᴜᴘᴅᴀᴛᴇꜱ", url=f_link))

    btn = InlineKeyboardMarkup([
        top_row,
        [
            InlineKeyboardButton("📚 ʜᴇʟᴘ", callback_data="help_menu"),
            InlineKeyboardButton("🤖 ᴀʙᴏᴜᴛ", callback_data="about_menu")
        ]
    ])
    await message.reply_text(script.START_TXT.format(message.from_user.mention), reply_markup=btn)

# --- Search Results Formatter ---
def build_search_response(bot_username: str, query: str, results: list, season=None, quality=None, lang=None):
    settings = db_helper.get_settings()
    mode = settings.get("result_mode", "button")

    all_matches = db_helper.search_movies_db(query)
    seasons = sorted({m.get("season") for _, m in all_matches if m.get("season")})
    qualities = sorted({m.get("quality") for _, m in all_matches if m.get("quality")})

    filter_buttons = []
    if seasons:
        s_row = [
            InlineKeyboardButton(
                f"{'✅ ' if season == s else ''}{s}",
                callback_data=f"flt_s_{s}"
            ) for s in seasons[:5]
        ]
        filter_buttons.append(s_row)

    if len(qualities) > 1:
        q_row = [
            InlineKeyboardButton(
                f"{'✅ ' if quality == q else ''}{q}",
                callback_data=f"flt_q_{q}"
            ) for q in qualities[:4]
        ]
        filter_buttons.append(q_row)

    if season or quality or lang:
        filter_buttons.append([InlineKeyboardButton("🔄 ʀᴇꜱᴇᴛ ꜰɪʟᴛᴇʀꜱ", callback_data="flt_reset")])

    header = f"<b>🎬 ʀᴇꜱᴜʟᴛꜱ ꜰᴏʀ: <code>{query}</code> (ꜰᴏᴜɴᴅ: {len(results)})</b>\n"
    if season or quality:
        header += f"<i>ꜰɪʟᴛᴇʀ: {season or 'All Seasons'} • {quality or 'All Qualities'}</i>\n"

    if mode == "text":
        lines = [header]
        for idx, m in results[:12]:
            link = f"https://t.me/{bot_username}?start=get_{idx}"
            meta_tag = f"[{m.get('season', '')} {m.get('episode', '')} • {m.get('quality', 'HD')} • {m.get('language', '')}]".replace("  ", " ").strip()
            lines.append(f"🎬 <a href='{link}'><b>{m['title'][:45]}</b></a>\n   └ <code>{meta_tag}</code> • 📦 <b>{m.get('size', 'FILE')}</b>")
        text_body = "\n\n".join(lines)
        return text_body, InlineKeyboardMarkup(filter_buttons) if filter_buttons else None
    else:
        btn_rows = list(filter_buttons)
        for idx, m in results[:10]:
            s_ep = f"{m.get('season') or ''}{m.get('episode') or ''}"
            tag = f"{s_ep} • {m.get('quality', 'HD')}" if s_ep else f"{m.get('quality', 'HD')} • {m.get('size', 'FILE')}"
            btn_rows.append([
                InlineKeyboardButton(
                    f"📁 [{tag}] {m['title'][:32]}",
                    url=f"https://t.me/{bot_username}?start=get_{idx}"
                )
            ])
        return header, InlineKeyboardMarkup(btn_rows)

# --- Receive Payment Screenshot From User & Forward to Admin ---
@app.on_message(filters.photo & filters.private)
async def payment_screenshot_handler(client, message):
    user_id = message.from_user.id
    if user_id == Config.ADMIN_ID:
        return

    plan_info = PAYMENT_WAIT.pop(user_id, {"plan": "VIP Plan", "amount": "?"})
    admin_caption = (
        f"<b>💳 ɴᴇᴡ ᴠɪᴘ ᴘᴀʏᴍᴇɴᴛ ꜱᴄʀᴇᴇɴꜱʜᴏᴛ!</b>\n\n"
        f"👤 <b>ᴜꜱᴇʀ:</b> {message.from_user.mention} (<code>{user_id}</code>)\n"
        f"📦 <b>ᴘʟᴀɴ:</b> {plan_info['plan']} (₹{plan_info['amount']})\n\n"
        f"<i>👇 ɴɪᴄʜᴇ ʙᴜᴛᴛᴏɴ ᴅᴀʙᴀ ᴋᴀʀ 1-ᴄʟɪᴄᴋ ᴍᴇɪɴ ᴠɪᴘ ᴀᴄᴛɪᴠᴀᴛᴇ ᴋᴀʀᴇɪɴ:</i>"
    )
    admin_btns = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Approve 1M", callback_data=f"apv_{user_id}_1M"),
            InlineKeyboardButton("✅ Approve 3M", callback_data=f"apv_{user_id}_3M"),
            InlineKeyboardButton("✅ Lifetime", callback_data=f"apv_{user_id}_LT")
        ],
        [InlineKeyboardButton("❌ Reject Payment", callback_data=f"rej_{user_id}")]
    ])

    await client.send_photo(
        chat_id=Config.ADMIN_ID,
        photo=message.photo.file_id,
        caption=admin_caption,
        reply_markup=admin_btns
    )
    await message.reply_text(
        "<b>✅ ᴀᴀᴘᴋᴀ ᴘᴀʏᴍᴇɴᴛ ꜱᴄʀᴇᴇɴꜱʜᴏᴛ ᴀᴅᴍɪɴ ᴋᴏ ʙʜᴇᴊ ᴅɪʏᴀ ɢᴀʏᴀ ʜᴀɪ!</b>\n\n"
        "⏳ <i>ᴠᴇʀɪꜰʏ ʜᴏᴛᴇ ʜɪ ᴀᴀᴘᴋᴀ ᴠɪᴘ ᴀᴄᴄᴇꜱꜱ ᴀᴜᴛᴏᴍᴀᴛɪᴄ ᴀᴄᴛɪᴠᴀᴛᴇ ʜᴏ ᴊᴀʏᴇɢᴀ.</i>"
    )

# --- Callback Handler ---
@app.on_callback_query()
async def callback_handler(client, query):
    data = query.data
    user_id = query.from_user.id

    # 1. Plan Selection Menu (Price Buttons)
    if data == "vip_menu":
        btn = InlineKeyboardMarkup([
            [InlineKeyboardButton("🥉 1 ᴍᴏɴᴛʜ ᴘʟᴀɴ — ₹49/-", callback_data="qr_49_1_Month")],
            [InlineKeyboardButton("🥈 3 ᴍᴏɴᴛʜꜱ ᴘʟᴀɴ — ₹119/-", callback_data="qr_119_3_Months")],
            [InlineKeyboardButton("🥇 ʟɪꜰᴇᴛɪᴍᴇ ᴘʟᴀɴ — ₹299/-", callback_data="qr_299_Lifetime")],
            [InlineKeyboardButton("🔙 ʙᴀᴄᴋ", callback_data="home_menu")]
        ])
        await query.message.edit_text(script.VIP_TXT, reply_markup=btn)

    # 2. Generate QR Code on Plan Click
    elif data.startswith("qr_"):
        _, amt, plan = data.split("_", 2)
        plan_clean = plan.replace("_", " ")
        PAYMENT_WAIT[user_id] = {"plan": plan_clean, "amount": amt}
        qr_img = generate_upi_qr(int(amt), f"VIP {plan_clean}")

        btn = InlineKeyboardMarkup([
            [InlineKeyboardButton("📸 ꜱᴇɴᴅ ᴘᴀʏᴍᴇɴᴛ ꜱᴄʀᴇᴇɴꜱʜᴏᴛ", callback_data="ask_ss")],
            [InlineKeyboardButton("🔄 ᴄʜᴀɴɢᴇ ᴘʟᴀɴ", callback_data="vip_menu")]
        ])
        await query.message.reply_photo(
            photo=qr
