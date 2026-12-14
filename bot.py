import os, re, io, urllib.parse, asyncio, aiohttp, qrcode
from pyrogram import Client, filters, enums
from pyrogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from pyrogram.errors import UserNotParticipant, FloodWait
from config import Config
from Script import script
import database as db_helper

app = Client("MovieFilterPro", api_id=Config.API_ID, api_hash=Config.API_HASH, bot_token=Config.BOT_TOKEN, parse_mode=enums.ParseMode.HTML)
user_client = Client("UserIndexer", api_id=Config.API_ID, api_hash=Config.API_HASH, session_string=Config.SESSION_STRING) if Config.SESSION_STRING else None
SEARCH_CACHE, PAYMENT_WAIT = {}, {}

def get_force_chat():
    fc = str(Config.FORCE_CHANNEL).strip()
    if not fc: return None
    return int(fc) if fc.lstrip("-").isdigit() else fc

async def get_force_link(client):
    if Config.FORCE_LINK: return Config.FORCE_LINK
    fc = get_force_chat()
    if not fc: return None
    if isinstance(fc, str): return f"https://t.me/{fc}"
    try:
        chat = await client.get_chat(fc)
        return chat.invite_link or await client.export_chat_invite_link(fc)
    except Exception: return None

async def get_short_link(long_url: str) -> str:
    if not Config.SHORTENER_API: return long_url
    api_url = f"https://{Config.SHORTENER_DOMAIN}/api?api={Config.SHORTENER_API}&url={long_url}"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(api_url, timeout=10) as resp:
                data = await resp.json()
                if data.get("status") == "success" and data.get("shortenedUrl"):
                    return data.get("shortenedUrl")
    except Exception as e: print(f"[Shortener Error] {e}")
    return long_url

async def is_subscribed(client, user_id: int) -> bool:
    fc = get_force_chat()
    if not fc: return True
    try:
        member = await client.get_chat_member(fc, user_id)
        return member.status not in [enums.ChatMemberStatus.LEFT, enums.ChatMemberStatus.BANNED]
    except UserNotParticipant: return False
    except Exception: return True

async def auto_delete_task(messages: list, delay: int):
    if delay <= 0: return
    await asyncio.sleep(delay)
    for msg in messages:
        try: await msg.delete()
        except Exception: pass

def human_readable_size(size_bytes: int) -> str:
    if not size_bytes: return "LINK"
    for unit in ["B", "KB", "MB", "GB"]:
        if size_bytes < 1024: return f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024
    return f"{size_bytes:.1f} TB"

def extract_movie_info(message):
    title, size_str = "", "FILE"
    if message.document:
        title = message.document.file_name or message.caption or ""
        size_str = human_readable_size(message.document.file_size)
    elif message.video:
        title = message.video.file_name or message.caption or ""
        size_str = human_readable_size(message.video.file_size)
    elif message.caption:
        title, size_str = message.caption.split("\n")[0], "POST"
    elif message.text:
        title, size_str = message.text.split("\n")[0], "LINK"
    return title.replace(".", " ").replace("_", " ").strip(), size_str

def generate_upi_qr(amount: int, plan_name: str) -> io.BytesIO:
    upi_uri = f"upi://pay?pa={urllib.parse.quote(Config.UPI_ID)}&pn={urllib.parse.quote(Config.UPI_NAME)}&am={amount}&cu=INR&tn={urllib.parse.quote(plan_name)}"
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
    words = re.sub(r"[^a-z0-9\s]", " ", clean_q).strip().split()[:4]
    if not words: return None
    search_term = "_".join(words)
    url = f"https://v3.sg.media-imdb.com/suggestion/{search_term[0]}/{urllib.parse.quote(search_term)}.json"
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(url, timeout=6) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    for item in data.get("d", []):
                        if item.get("qid") in ["movie", "tvSeries", "tvMiniSeries"]:
                            return {"title": item.get("l", query), "year": item.get("y", "N/A"), "type": "Web Series" if "tv" in item.get("qid", "") else "Movie", "stars": item.get("s", "N/A"), "poster": item.get("i", {}).get("imageUrl"), "imdb_url": f"https://www.imdb.com/title/{item.get('id')}/"}
    except Exception as e: print(f"[IMDb Error] {e}")
    return None

@app.on_message(filters.chat(Config.DB_CHANNEL_ID) & (filters.document | filters.video | filters.text))
async def auto_index_handler(client, message):
    clean_title, size_str = extract_movie_info(message)
    if clean_title:
        db_helper.add_movie_entry({"title": clean_title, "msg_id": message.id, "size": size_str})

@app.on_message(filters.command(["index", "Index"]) & filters.user(Config.ADMIN_ID))
async def index_old_messages(client, message):
    db = db_helper.load_db()
    existing_ids = {m.get("msg_id") for m in db["movies"] if "msg_id" in m}
    if user_client:
        sts = await message.reply_text("<b>⏳ ᴄʜᴀɴɴᴇʟ ʜɪꜱᴛᴏʀʏ ꜱᴄᴀɴ ꜱʜᴜʀᴜ ʜᴏ ʀᴀʜɪ ʜᴀɪ...</b>")
        saved, scanned = 0, 0
        try:
            if not user_client.is_connected: await user_client.start()
            async for msg in user_client.get_chat_history(Config.DB_CHANNEL_ID):
                scanned += 1
                if scanned % 100 == 0:
                    try: await sts.edit_text(f"<b>⏳ ꜱᴄᴀɴɴᴇᴅ: <code>{scanned}</code> | ɴᴇᴡ ꜱᴀᴠᴇᴅ: <code>{saved}</code>...</b>")
                    except Exception: pass
                if msg.id in existing_ids: continue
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
        return await sts.edit_text(f"<b>✅ ᴄʜᴀɴɴᴇʟ ꜱᴄᴀɴ ᴄᴏᴍᴘʟᴇᴛᴇ!\n\n🔍 ꜱᴄᴀɴɴᴇᴅ: <code>{scanned}</code>\n🆕 ɴᴇᴡ ꜱᴀᴠᴇᴅ: <code>{saved}</code>\n🎬 ᴛᴏᴛᴀʟ: <code>{len(db['movies'])}</code></b>")

    if message.reply_to_message and message.reply_to_message.forward_from_chat:
        f_chat, f_msg_id = message.reply_to_message.forward_from_chat, message.reply_to_message.forward_from_message_id
        if f_chat.id != Config.DB_CHANNEL_ID:
            return await message.reply_text("<b>❌ ᴄʜᴀɴɴᴇʟ ɪᴅ ᴍɪꜱᴍᴀᴛᴄʜ!</b>")
        if f_msg_id in existing_ids:
            return await message.reply_text("<b>ℹ️ ʏᴇʜ ᴍᴏᴠɪᴇ ᴘᴇʜʟᴇ ꜱᴇ ꜱᴀᴠᴇ ʜᴀɪ!</b>")
        clean_title, size_str = extract_movie_info(message.reply_to_message)
        if clean_title:
            db_helper.add_movie_entry({"title": clean_title, "msg_id": f_msg_id, "size": size_str})
            return await message.reply_text(f"<b>✅ ꜱᴀᴠᴇᴅ:</b> <code>{clean_title}</code>")
    await message.reply_text("<b>📥 ᴘᴜʀᴀɴɪ ꜰɪʟᴇꜱ ᴋᴏ ꜱᴇʟᴇᴄᴛ ᴋᴀʀᴋᴇ ᴜꜱɪ ᴄʜᴀɴɴᴇʟ ᴍᴇɪɴ ꜰᴏʀᴡᴀʀᴅ ᴋᴀʀᴇɪɴ ʏᴀ <code>SESSION_STRING</code> ᴀᴅᴅ ᴋᴀʀᴋᴇ <code>/index</code> ʙʜᴇᴊᴇɪɴ!</b>")

def get_settings_markup():
    s = db_helper.get_settings()
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(f"🎬 ɪᴍᴅʙ ᴘᴏꜱᴛᴇʀ & ɪɴꜰᴏ: {'✅ ON' if s.get('imdb', True) else '❌ OFF'}", callback_data="toggle_imdb")],
        [InlineKeyboardButton(f"📋 ʀᴇꜱᴜʟᴛ ꜱᴛʏʟᴇ: {'🔘 BUTTONS' if s.get('result_mode', 'button') == 'button' else '📝 TEXT LINKS'}", callback_data="toggle_mode")],
        [InlineKeyboardButton(f"💧 ᴡᴀᴛᴇʀᴍᴀʀᴋ: {'✅ ON' if s.get('watermark') else '❌ OFF'}", callback_data="toggle_wm")],
        [InlineKeyboardButton("❌ ᴄʟᴏꜱᴇ", callback_data="close_msg")]
    ])

@app.on_message(filters.command(["settings", "setting", "admin"]) & filters.user(Config.ADMIN_ID))
async def settings_cmd(client, message):
    s = db_helper.get_settings()
    await message.reply_text(f"<b>⚙️ ʙᴏᴛ ᴄᴏɴᴛʀᴏʟ ᴘᴀɴᴇʟ\n\n💧 ᴡᴀᴛᴇʀᴍᴀʀᴋ:</b> <code>{s.get('watermark', 'None')}</code>\n<i>(<code>/setwatermark Text</code> ꜱᴇ ʙᴀᴅʟᴇɪɴ)</i>", reply_markup=get_settings_markup())

@app.on_message(filters.command("setwatermark") & filters.user(Config.ADMIN_ID))
async def set_wm_cmd(client, message):
    if len(message.command) < 2: return await message.reply_text("<b>ᴜꜱᴇ:</b> <code>/setwatermark 📢 @southhindimovie476</code>")
    wm = message.text.split(" ", 1)[1].strip()
    db_helper.update_setting("watermark", wm)
    await message.reply_text(f"<b>✅ ᴡᴀᴛᴇʀᴍᴀʀᴋ ᴜᴘᴅᴀᴛᴇᴅ:</b> <code>{wm}</code>")

@app.on_message(filters.command("start") & filters.private)
async def start_handler(client, message):
    user_id = message.from_user.id
    db_helper.add_user(user_id)
    if not await is_subscribed(client, user_id):
        f_link = await get_force_link(client)
        buttons = [[InlineKeyboardButton("📢 ᴊᴏɪɴ ᴄʜᴀɴɴᴇʟ", url=f_link)]] if f_link else []
        buttons.append([InlineKeyboardButton("🔄 ᴛʀʏ ᴀɢᴀɪɴ", url=f"https://t.me/{client.me.username}?start=check")])
        return await message.reply_text(script.FORCE_SUB_TXT, reply_markup=InlineKeyboardMarkup(buttons))

    if len(message.command) > 1:
        payload = message.command[1]
        if payload == f"verify_{user_id}":
            db_helper.set_verified(user_id)
            return await message.reply_text(script.VERIFIED_SUCCESS_TXT.format(Config.VERIFY_HOURS))
        if payload.startswith("get_"):
            try: index = int(payload.split("_")[1])
            except ValueError: return
            if not db_helper.is_verified(user_id):
                short_link = await get_short_link(f"https://t.me/{client.me.username}?start=verify_{user_id}")
                btn = InlineKeyboardMarkup([[InlineKeyboardButton("🔓 ᴠᴇʀɪꜰʏ ɴᴏᴡ (ꜰʀᴇᴇ)", url=short_link)], [InlineKeyboardButton("💎 ʙᴜʏ ᴠɪᴘ (ɴᴏ ᴀᴅꜱ)", callback_data="vip_menu")]])
                return await message.reply_text(script.VERIFY_TXT.format(Config.VERIFY_HOURS), reply_markup=btn)
            data = db_helper.load_db()
            wm = db_helper.get_settings().get("watermark", "")
            if 0 <= index < len(data["movies"]):
                movie = data["movies"][index]
                caption_text = f"<b>🎬 {movie['title']}</b>\n"
                if movie.get("is_series"): caption_text += f"📺 <b>Season:</b> {movie.get('season') or 'All'} | <b>Episode:</b> {movie.get('episode') or 'Full'}\n"
                caption_text += f"💿 <b>Quality:</b> {movie.get('quality', 'HD')} | 🗣️ <b>Language:</b> {movie.get('language', 'Hindi')}\n"
                if wm: caption_text += f"\n<b>{wm}</b>"
                sent_msg = await client.copy_message(user_id, Config.DB_CHANNEL_ID, movie["msg_id"], caption=caption_text) if "msg_id" in movie else await message.reply_text(f"{caption_text}\n\n🔗 <b>ʟɪɴᴋ:</b> {movie['url']}")
                if sent_msg and Config.AUTO_DELETE_SECONDS > 0:
                    warn_msg = await message.reply_text(script.AUTO_DEL_TXT.format(Config.AUTO_DELETE_SECONDS // 60))
                    asyncio.create_task(auto_delete_task([sent_msg, warn_msg], Config.AUTO_DELETE_SECONDS))
                return

    f_link = await get_force_link(client)
    top_row = [InlineKeyboardButton("💎 ᴠɪᴘ ᴘʟᴀɴꜱ", callback_data="vip_menu")]
    if f_link: top_row.insert(0, InlineKeyboardButton("📢 ᴜᴘᴅᴀᴛᴇꜱ", url=f_link))
    await message.reply_text(script.START_TXT.format(message.from_user.mention), reply_markup=InlineKeyboardMarkup([top_row, [InlineKeyboardButton("📚 ʜᴇʟᴘ", callback_data="help_menu"), InlineKeyboardButton("🤖 ᴀʙᴏᴜᴛ", callback_data="about_menu")]]))

def build_search_response(bot_username: str, query: str, results: list, season=None, quality=None):
    mode = db_helper.get_settings().get("result_mode", "button")
    all_matches = db_helper.search_movies_db(query)
    seasons = sorted({m.get("season") for _, m in all_matches if m.get("season")})
    qualities = sorted({m.get("quality") for _, m in all_matches if m.get("quality")})
    filter_buttons = []
    if seasons: filter_buttons.append([InlineKeyboardButton(f"{'✅ ' if season == s else ''}{s}", callback_data=f"flt_s_{s}") for s in seasons[:5]])
    if len(qualities) > 1: filter_buttons.append([InlineKeyboardButton(f"{'✅ ' if quality == q else ''}{q}", callback_data=f"flt_q_{q}") for q in qualities[:4]])
    if season or quality: filter_buttons.append([InlineKeyboardButton("🔄 ʀᴇꜱᴇᴛ ꜰɪʟᴛᴇʀꜱ", callback_data="flt_reset")])
    header = f"<b>🎬 ʀᴇꜱᴜʟᴛꜱ ꜰᴏʀ: <code>{query}</code> (ꜰᴏᴜɴᴅ: {len(results)})</b>\n"
    if mode == "text":
        lines = [header]
        for idx, m in results[:12]:
            link = f"https://t.me/{bot_username}?start=get_{idx}"
            meta_tag = f"[{m.get('season', '')} {m.get('episode', '')} • {m.get('quality', 'HD')} • {m.get('language', '')}]".replace("  ", " ").strip()
            lines.append(f"🎬 <a href='{link}'><b>{m['title'][:45]}</b></a>\n   └ <code>{meta_tag}</code> • 📦 <b>{m.get('size', 'FILE')}</b>")
        return "\n\n".join(lines), InlineKeyboardMarkup(filter_buttons) if filter_buttons else None
    btn_rows = list(filter_buttons)
    for idx, m in results[:10]:
        s_ep = f"{m.get('season') or ''}{m.get('episode') or ''}"
        tag = f"{s_ep} • {m.get('quality', 'HD')}" if s_ep else f"{m.get('quality', 'HD')} • {m.get('size', 'FILE')}"
        btn_rows.append([InlineKeyboardButton(f"📁 [{tag}] {m['title'][:32]}", url=f"https://t.me/{bot_username}?start=get_{idx}")])
    return header, InlineKeyboardMarkup(btn_rows)

@app.on_message(filters.photo & filters.private)
async def payment_screenshot_handler(client, message):
    user_id = message.from_user.id
    if user_id == Config.ADMIN_ID: return
    plan_info = PAYMENT_WAIT.pop(user_id, {"plan": "VIP Plan", "amount": "?"})
    admin_caption = f"<b>💳 ɴᴇᴡ ᴠɪᴘ ᴘᴀʏᴍᴇɴᴛ ꜱᴄʀᴇᴇɴꜱʜᴏᴛ!</b>\n\n👤 <b>ᴜꜱᴇʀ:</b> {message.from_user.mention} (<code>{user_id}</code>)\n📦 <b>ᴘʟᴀɴ:</b> {plan_info['plan']} (₹{plan_info['amount']})"
    admin_btns = InlineKeyboardMarkup([[InlineKeyboardButton("✅ Approve 1M", callback_data=f"apv_{user_id}_1M"), InlineKeyboardButton("✅ Approve 3M", callback_data=f"apv_{user_id}_3M"), InlineKeyboardButton("✅ Lifetime", callback_data=f"apv_{user_id}_LT")], [InlineKeyboardButton("❌ Reject", callback_data=f"rej_{user_id}")]])
    await client.send_photo(Config.ADMIN_ID, message.photo.file_id, caption=admin_caption, reply_markup=admin_btns)
    await message.reply_text("<b>✅ ᴀᴀᴘᴋᴀ ᴘᴀʏᴍᴇɴᴛ ꜱᴄʀᴇᴇɴꜱʜᴏᴛ ᴀᴅᴍɪɴ ᴋᴏ ʙʜᴇᴊ ᴅɪʏᴀ ɢᴀʏᴀ ʜᴀɪ!</b>")

@app.on_callback_query()
async def callback_handler(client, query):
    data, user_id = query.data, query.from_user.id
    if data == "vip_menu":
        btn = InlineKeyboardMarkup([[InlineKeyboardButton("🥉 1 ᴍᴏɴᴛʜ — ₹49/-", callback_data="qr_49_1_Month")], [InlineKeyboardButton("🥈 3 ᴍᴏɴᴛʜꜱ — ₹119/-", callback_data="qr_119_3_Months")], [InlineKeyboardButton("🥇 ʟɪꜰᴇᴛɪᴍᴇ — ₹299/-", callback_data="qr_299_Lifetime")], [InlineKeyboardButton("🔙 ʙᴀᴄᴋ", callback_data="home_menu")]])
        await query.message.edit_text(script.VIP_TXT, reply_markup=btn)
    elif data.startswith("qr_"):
        _, amt, plan = data.split("_", 2)
        plan_clean = plan.replace("_", " ")
        PAYMENT_WAIT[user_id] = {"plan": plan_clean, "amount": amt}
        btn = InlineKeyboardMarkup([[InlineKeyboardButton("📸 ꜱᴇɴᴅ ᴘᴀʏᴍᴇɴᴛ ꜱᴄʀᴇᴇɴꜱʜᴏᴛ", callback_data="ask_ss")], [InlineKeyboardButton("🔄 ᴄʜᴀɴɢᴇ ᴘʟᴀɴ", callback_data="vip_menu")]])
        await query.message.reply_photo(photo=generate_upi_qr(int(amt), f"VIP {plan_clean}"), caption=script.QR_PAY_TXT.format(amt, plan_clean, Config.UPI_ID, user_id), reply_markup=btn)
        await query.answer(f"₹{amt} QR Generated!")
    elif data == "ask_ss":
        await query.message.reply_text("<b>📸 ᴋʀɪᴘʏᴀ ᴀᴘɴᴀ ᴘᴀʏᴍᴇɴᴛ ꜱᴄʀᴇᴇɴꜱʜᴏᴛ ᴀʙʜɪ ɪꜱɪ ᴄʜᴀᴛ ᴍᴇɪɴ ʙʜᴇᴊᴇɪɴ!</b>")
        await query.answer()
    elif data.startswith("apv_") and user_id == Config.ADMIN_ID:
        _, target_id, plan_code = data.split("_")
        target_id = int(target_id)
        db = db_helper.load_db()
        if target_id not in db["vip"]:
            db["vip"].append(target_id)
            db_helper.save_db(db)
        await query.message.edit_caption(f"{query.message.caption}\n\n<b>✅ APPROVED ({plan_code}) BY ADMIN!</b>")
        try: await client.send_message(target_id, f"<b>🎉 ᴀᴀᴘᴋᴀ ᴠɪᴘ ᴘʟᴀɴ ({plan_code}) ᴀᴄᴛɪᴠᴀᴛᴇ ᴋᴀʀ ᴅɪʏᴀ ɢᴀʏᴀ ʜᴀɪ!</b>")
        except Exception: pass
    elif data.startswith("rej_") and user_id == Config.ADMIN_ID:
        target_id = int(data.split("_")[1])
        await query.message.edit_caption(f"{query.message.caption}\n\n<b>❌ REJECTED BY ADMIN.</b>")
        try: await client.send_message(target_id, "<b>❌ ᴀᴀᴘᴋᴀ ᴘᴀʏᴍᴇɴᴛ ꜱᴄʀᴇᴇɴꜱʜᴏᴛ ʀᴇᴊᴇᴄᴛ ʜᴏ ɢᴀʏᴀ ʜᴀɪ.</b>")
        except Exception: pass
    elif data.startswith("flt_"):
        state = SEARCH_CACHE.get(user_id)
        if not state: return await query.answer("Search expired!", show_alert=True)
        if data == "flt_reset": state["season"], state["quality"] = None, None
        elif data.startswith("flt_s_"):
            val = data.split("_", 2)[2]
            state["season"] = None if state.get("season") == val else val
        elif data.startswith("flt_q_"):
            val = data.split("_", 2)[2]
            state["quality"] = None if state.get("quality") == val else val
        results = db_helper.search_movies_db(state["query"], state.get("season"), state.get("quality"))
        text, markup = build_search_response(client.me.username, state["query"], results, state.get("season"), state.get("quality"))
        await query.message.edit_text(text, reply_markup=markup, disable_web_page_preview=True)
    elif data == "toggle_imdb" and user_id == Config.ADMIN_ID:
        db_helper.update_setting("imdb", not db_helper.get_settings().get("imdb", True))
        await query.message.edit_reply_markup(get_settings_markup())
    elif data == "toggle_mode" and user_id == Config.ADMIN_ID:
        curr = db_helper.get_settings().get("result_mode", "button")
        db_helper.update_setting("result_mode", "text" if curr == "button" else "button")
        await query.message.edit_reply_markup(get_settings_markup())
    elif data == "toggle_wm" and user_id == Config.ADMIN_ID:
        curr = db_helper.get_settings().get("watermark", "")
        db_helper.update_setting("watermark", "" if curr else Config.WATERMARK_TEXT)
        await query.message.edit_reply_markup(get_settings_markup())
    elif data == "close_msg": await query.message.delete()
    elif data == "help_menu": await query.message.edit_text(script.HELP_TXT.format(Config.VERIFY_HOURS), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 ʙᴀᴄᴋ", callback_data="home_menu")]]))
    elif data == "about_menu": await query.message.edit_text(script.ABOUT_TXT.format(client.me.mention), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 ʙᴀᴄᴋ", callback_data="home_menu")]]))
    elif data == "home_menu":
        f_link = await get_force_link(client)
        top_row = [InlineKeyboardButton("💎 ᴠɪᴘ ᴘʟᴀɴꜱ", callback_data="vip_menu")]
        if f_link: top_row.insert(0, InlineKeyboardButton("📢 ᴜᴘᴅᴀᴛᴇꜱ", url=f_link))
        await query.message.edit_text(script.START_TXT.format(query.from_user.mention), reply_markup=InlineKeyboardMarkup([top_row, [InlineKeyboardButton("📚 ʜᴇʟᴘ", callback_data="help_menu"), InlineKeyboardButton("🤖 ᴀʙᴏᴜᴛ", callback_data="about_menu")]]))

@app.on_message(filters.command("add") & filters.user(Config.ADMIN_ID))
async def manual_add(client, message):
    try:
        title, link = [x.strip() for x in message.text.split(" ", 1)[1].split("|", 1)]
        db_helper.add_movie_entry({"title": title, "url": link, "size": "LINK"})
        await message.reply_text(f"<b>✅ ᴀᴅᴅᴇᴅ:</b> <code>{title}</code>")
    except Exception: await message.reply_text("<b>ꜰᴏʀᴍᴀᴛ:</b> <code>/add Name | Link</code>")

@app.on_message(filters.command("addvip") & filters.user(Config.ADMIN_ID))
async def add_vip(client, message):
    try:
        vip_id = int(message.text.split()[1])
        data = db_helper.load_db()
        if vip_id not in data["vip"]: data["vip"].append(vip_id); db_helper.save_db(data)
        await message.reply_text(f"<b>💎 <code>{vip_id}</code> ɪꜱ ɴᴏᴡ ᴠɪᴘ!</b>")
    except Exception: await message.reply_text("<b>ᴜꜱᴇ:</b> <code>/addvip 123456789</code>")

@app.on_message(filters.command("delvip") & filters.user(Config.ADMIN_ID))
async def del_vip(client, message):
    try:
        vip_id = int(message.text.split()[1])
        data = db_helper.load_db()
        if vip_id in data["vip"]: data["vip"].remove(vip_id); db_helper.save_db(data)
        await message.reply_text(f"<b>🚫 ᴠɪᴘ ʀᴇᴍᴏᴠᴇᴅ: <code>{vip_id}</code></b>")
    except Exception: await message.reply_text("<b>ᴜꜱᴇ:</b> <code>/delvip 123456789</code>")

@app.on_message(filters.command("stats") & filters.user(Config.ADMIN_ID))
async def stats_cmd(client, message):
    data = db_helper.load_db()
    await message.reply_text(f"<b>📊 ꜱᴛᴀᴛꜱ\n🎬 ᴍᴏᴠɪᴇꜱ: <code>{len(data['movies'])}</code>\n👥 ᴜꜱᴇʀꜱ: <code>{len(data['users'])}</code>\n💎 ᴠɪᴘ: <code>{len(data['vip'])}</code></b>")

@app.on_message(filters.command("backup") & filters.user(Config.ADMIN_ID))
async def backup_cmd(client, message):
    if os.path.exists(db_helper.DB_FILE): await message.reply_document(db_helper.DB_FILE, caption="<b>📦 ᴅᴀᴛᴀʙᴀꜱᴇ ʙᴀᴄᴋᴜᴘ</b>")

@app.on_message(filters.command("broadcast") & filters.user(Config.ADMIN_ID))
async def broadcast_cmd(client, message):
    if not message.reply_to_message: return await message.reply_text("<b>⚠️ ʀᴇᴘʟʏ ᴡɪᴛʜ /broadcast</b>")
    users = list(db_helper.load_db()["users"].keys())
    sent = 0
    for uid in users:
        try: await message.reply_to_message.copy(int(uid)); sent += 1; await asyncio.sleep(0.05)
        except Exception: pass
    await message.reply_text(f"<b>✅ ꜱᴇɴᴛ ᴛᴏ <code>{sent}</code> ᴜꜱᴇʀꜱ!</b>")

@app.on_message(filters.text & (filters.private | filters.group) & ~filters.command(["start", "index", "Index", "settings", "setting", "admin", "setwatermark", "add", "addvip", "delvip", "stats", "backup", "broadcast"]))
async def movie_filter(client, message):
    if not message.from_user or message.text.startswith("/"): return
    user_id = message.from_user.id
    if message.chat.type == enums.ChatType.PRIVATE and not await is_subscribed(client, user_id):
        f_link = await get_force_link(client)
        return await message.reply_text(script.FORCE_SUB_TXT, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("📢 ᴊᴏɪɴ ᴄʜᴀɴɴᴇʟ", url=f_link)]]) if f_link else None)
    query = message.text.strip()
    if len(query) < 2: return
    results = db_helper.search_movies_db(query)
    if not results:
        if message.chat.type == enums.ChatType.PRIVATE:
            await message.reply_text(f"<b>❌ ɴᴏ ʀᴇꜱᴜʟᴛꜱ ꜰᴏᴜɴᴅ ꜰᴏʀ <code>{query}</code></b>")
        return
    SEARCH_CACHE[user_id] = {"query": query, "season": None, "quality": None}
    text, markup = build_search_response(client.me.username, query, results)
    sent_msgs = []
    if db_helper.get_settings().get("imdb", True):
        imdb = await fetch_imdb_info(query)
        if imdb and imdb.get("poster"):
            cap = f"<b>🎥 <a href='{imdb['imdb_url']}'>{imdb['title']} ({imdb['year']})</a></b>\n📌 <b>ᴛʏᴘᴇ:</b> {imdb['type']}\n🎭 <b>ᴄᴀꜱᴛ:</b> <i>{imdb['stars']}</i>\n\n{text}"
            try: sent_msgs.append(await message.reply_photo(photo=imdb["poster"], caption=cap[:1024], reply_markup=markup))
            except Exception: sent_msgs.append(await message.reply_text(text, reply_markup=markup, disable_web_page_preview=True))
        else: sent_msgs.append(await message.reply_text(text, reply_markup=markup, disable_web_page_preview=True))
    else: sent_msgs.append(await message.reply_text(text, reply_markup=markup, disable_web_page_preview=True))
    if Config.AUTO_DELETE_SECONDS > 0 and sent_msgs: asyncio.create_task(auto_delete_task(sent_msgs, Config.AUTO_DELETE_SECONDS))

print("🚀 MovieFilterPro v2.1 Started Successfully!")
app.run()
