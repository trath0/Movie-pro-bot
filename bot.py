import os
import asyncio
import aiohttp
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

# --- Helper Functions ---
def get_force_chat():
    fc = str(Config.FORCE_CHANNEL).strip()
    if not fc:
        return None
    if fc.lstrip("-").isdigit():
        return int(fc)
    return fc

async def get_force_link(client):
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

# --- Bulk Scan Old Channel Messages (/index) ---
@app.on_message(filters.command("index") & filters.user(Config.ADMIN_ID))
async def index_old_messages(client, message):
    if not message.reply_to_message or not message.reply_to_message.forward_from_message_id:
        return await message.reply_text(
            "<b>📥 ᴘᴜʀᴀɴɪ ᴍᴏᴠɪᴇꜱ ꜱᴄᴀɴ ᴋᴀʀɴᴇ ᴋᴀ ᴛᴀʀɪᴋᴀ:</b>\n\n"
            "1️⃣ ᴀᴘɴᴇ ᴅᴀᴛᴀʙᴀꜱᴇ ᴄʜᴀɴɴᴇʟ ᴋɪ <b>ᴀᴀᴋʜɪʀɪ (ʟᴀᴛᴇꜱᴛ) ᴘᴏꜱᴛ</b> ᴋᴏ ʏᴀʜᴀ ʙᴏᴛ ᴍᴇɪɴ ꜰᴏʀᴡᴀʀᴅ ᴋᴀʀᴇɪɴ.\n"
            "2️⃣ ᴜꜱ ꜰᴏʀᴡᴀʀᴅᴇᴅ ᴍᴇꜱꜱᴀɢᴇ ᴘᴀʀ ʀᴇᴘʟʏ ᴋᴀʀᴋᴇ <code>/index</code> ʟɪᴋʜᴇɪɴ."
        )

    last_msg_id = message.reply_to_message.forward_from_message_id
    sts = await message.reply_text(f"<b>⏳ ꜱᴄᴀɴɴɪɴɢ 1 ᴛᴏ {last_msg_id} ᴍᴇꜱꜱᴀɢᴇꜱ ꜰʀᴏᴍ ᴅᴀᴛᴀʙᴀꜱᴇ ᴄʜᴀɴɴᴇʟ...</b>")

    db = db_helper.load_db()
    existing_ids = {m.get("msg_id") for m in db["movies"] if "msg_id" in m}
    saved = 0

    for batch_start in range(1, last_msg_id + 1, 200):
        batch_ids = list(range(batch_start, min(batch_start + 200, last_msg_id + 1)))
        try:
            msgs = await client.get_messages(Config.DB_CHANNEL_ID, batch_ids)
            for msg in msgs:
                if not msg or msg.empty or msg.id in existing_ids:
                    continue
                if msg.document or msg.video or msg.text or msg.caption:
                    clean_title, size_str = extract_movie_info(msg)
                    if clean_title:
                        db["movies"].append({
                            "title": clean_title,
                            "msg_id": msg.id,
                            "size": size_str
                        })
                        existing_ids.add(msg.id)
                        saved += 1
            await asyncio.sleep(0.5)
        except FloodWait as e:
            await asyncio.sleep(e.value)
        except Exception as e:
            print(f"[Index Batch Error] {e}")

    db_helper.save_db(db)
    await sts.edit_text(
        f"<b>✅ ɪɴᴅᴇxɪɴɢ ᴄᴏᴍᴘʟᴇᴛᴇ!\n\n"
        f"🆕 ɴᴇᴡ ᴍᴏᴠɪᴇꜱ ᴀᴅᴅᴇᴅ: <code>{saved}</code>\n"
        f"🎬 ᴛᴏᴛᴀʟ ᴅᴀᴛᴀʙᴀꜱᴇ: <code>{len(db['movies'])}</code></b>"
    )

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
                return await message.reply_text(
                    script.VERIFY_TXT.format(Config.VERIFY_HOURS),
                    reply_markup=btn
                )

            data = db_helper.load_db()
            if 0 <= index < len(data["movies"]):
                movie = data["movies"][index]
                sent_msg = None
                if "msg_id" in movie:
                    sent_msg = await client.copy_message(
                        chat_id=user_id,
                        from_chat_id=Config.DB_CHANNEL_ID,
                        message_id=movie["msg_id"]
                    )
                elif "url" in movie:
                    sent_msg = await message.reply_text(
                        f"<b>🎬 {movie['title']}\n\n🔗 ᴅᴏᴡɴʟᴏᴀᴅ ʟɪɴᴋ: {movie['url']}</b>"
                    )

                if sent_msg and Config.AUTO_DELETE_SECONDS > 0:
                    warn_msg = await message.reply_text(
                        script.AUTO_DEL_TXT.format(Config.AUTO_DELETE_SECONDS // 60)
                    )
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
    await message.reply_text(
        script.START_TXT.format(message.from_user.mention),
        reply_markup=btn
    )

# --- Callback Buttons ---
@app.on_callback_query()
async def callback_handler(client, query):
    data = query.data
    user_id = query.from_user.id

    if data == "vip_menu":
        btn = InlineKeyboardMarkup([
            [InlineKeyboardButton("💬 ꜱᴇɴᴅ ᴘᴀʏᴍᴇɴᴛ ᴘʀᴏᴏꜰ", url=f"https://t.me/{Config.SUPPORT_USER}")],
            [InlineKeyboardButton("🔙 ʙᴀᴄᴋ", callback_data="home_menu")]
        ])
        await query.message.edit_text(
            script.VIP_TXT.format(Config.UPI_ID, user_id, Config.SUPPORT_USER),
            reply_markup=btn
        )
    elif data == "help_menu":
        btn = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 ʙᴀᴄᴋ", callback_data="home_menu")]])
        await query.message.edit_text(script.HELP_TXT.format(Config.VERIFY_HOURS), reply_markup=btn)
    elif data == "about_menu":
        btn = InlineKeyboardMarkup([[InlineKeyboardButton("🔙 ʙᴀᴄᴋ", callback_data="home_menu")]])
        await query.message.edit_text(script.ABOUT_TXT.format(client.me.mention), reply_markup=btn)
    elif data == "home_menu":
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
        await query.message.edit_text(script.START_TXT.format(query.from_user.mention), reply_markup=btn)

# --- Admin Commands ---
@app.on_message(filters.command("add") & filters.user(Config.ADMIN_ID))
async def manual_add(client, message):
    try:
        text = message.text.split(" ", 1)[1]
        title, link = [x.strip() for x in text.split("|", 1)]
        db_helper.add_movie_entry({"title": title, "url": link, "size": "LINK"})
        await message.reply_text(f"<b>✅ ᴍᴏᴠɪᴇ ᴀᴅᴅᴇᴅ:</b> <code>{title}</code>")
    except Exception:
        await message.reply_text("<b>❌ ꜰᴏʀᴍᴀᴛ:</b> <code>/add Movie Name | https://link.com</code>")

@app.on_message(filters.command("addvip") & filters.user(Config.ADMIN_ID))
async def add_vip(client, message):
    try:
        vip_id = int(message.text.split()[1])
        data = db_helper.load_db()
        if vip_id not in data["vip"]:
            data["vip"].append(vip_id)
            db_helper.save_db(data)
        await message.reply_text(f"<b>💎 ᴜꜱᴇʀ <code>{vip_id}</code> ɪꜱ ɴᴏᴡ ᴀ ᴠɪᴘ!</b>")
    except Exception:
        await message.reply_text("<b>ᴜꜱᴇ:</b> <code>/addvip 123456789</code>")

@app.on_message(filters.command("delvip") & filters.user(Config.ADMIN_ID))
async def del_vip(client, message):
    try:
        vip_id = int(message.text.split()[1])
        data = db_helper.load_db()
        if vip_id in data["vip"]:
            data["vip"].remove(vip_id)
            db_helper.save_db(data)
        await message.reply_text(f"<b>🚫 ᴠɪᴘ ʀᴇᴍᴏᴠᴇᴅ ꜰᴏʀ <code>{vip_id}</code>.</b>")
    except Exception:
        await message.reply_text("<b>ᴜꜱᴇ:</b> <code>/delvip 123456789</code>")

@app.on_message(filters.command("stats") & filters.user(Config.ADMIN_ID))
async def stats_cmd(client, message):
    data = db_helper.load_db()
    await message.reply_text(
        f"<b>📊 ʙᴏᴛ ꜱᴛᴀᴛɪꜱᴛɪᴄꜱ\n\n"
        f"🎬 ᴛᴏᴛᴀʟ ᴍᴏᴠɪᴇꜱ: <code>{len(data['movies'])}</code>\n"
        f"👥 ᴛᴏᴛᴀʟ ᴜꜱᴇʀꜱ: <code>{len(data['users'])}</code>\n"
        f"💎 ᴠɪᴘ ᴜꜱᴇʀꜱ: <code>{len(data['vip'])}</code></b>"
    )

@app.on_message(filters.command("backup") & filters.user(Config.ADMIN_ID))
async def backup_cmd(client, message):
    if os.path.exists(db_helper.DB_FILE):
        await message.reply_document(db_helper.DB_FILE, caption="<b>📦 ʟᴀᴛᴇꜱᴛ ᴊꜱᴏɴ ᴅᴀᴛᴀʙᴀꜱᴇ ʙᴀᴄᴋᴜᴘ</b>")
    else:
        await message.reply_text("<b>⚠️ ɴᴏ ᴅᴀᴛᴀʙᴀꜱᴇ ꜰɪʟᴇ ꜰᴏᴜɴᴅ.</b>")

@app.on_message(filters.command("broadcast") & filters.user(Config.ADMIN_ID))
async def broadcast_cmd(client, message):
    if not message.reply_to_message:
        return await message.reply_text("<b>⚠️ ʀᴇᴘʟʏ ᴛᴏ ᴀ ᴍᴇꜱꜱᴀɢᴇ ᴡɪᴛʜ /broadcast</b>")
    data = db_helper.load_db()
    users = list(data["users"].keys())
    sent, failed = 0, 0
    sts = await message.reply_text(f"<b>⏳ ʙʀᴏᴀᴅᴄᴀꜱᴛɪɴɢ ᴛᴏ {len(users)} ᴜꜱᴇʀꜱ...</b>")
    for uid in users:
        try:
            await message.reply_to_message.copy(int(uid))
            sent += 1
            await asyncio.sleep(0.05)
        except FloodWait as e:
            await asyncio.sleep(e.value)
        except Exception:
            failed += 1
    await sts.edit_text(f"<b>✅ ʙʀᴏᴀᴅᴄᴀꜱᴛ ᴅᴏɴᴇ!\n\n📤 ꜱᴇɴᴛ: <code>{sent}</code>\n❌ ꜰᴀɪʟᴇᴅ: <code>{failed}</code></b>")

# --- Movie Filter / Search (Private & Group) ---
@app.on_message(filters.text & (filters.private | filters.group) & ~filters.command(["start", "index", "add", "addvip", "delvip", "stats", "backup", "broadcast"]))
async def movie_filter(client, message):
    if not message.from_user or message.text.startswith("/"):
        return
    user_id = message.from_user.id

    if message.chat.type == enums.ChatType.PRIVATE:
        if not await is_subscribed(client, user_id):
            f_link = await get_force_link(client)
            buttons = [[InlineKeyboardButton("📢 ᴊᴏɪɴ ᴄʜᴀɴɴᴇʟ", url=f_link)]] if f_link else []
            return await message.reply_text(script.FORCE_SUB_TXT, reply_markup=InlineKeyboardMarkup(buttons) if buttons else None)

    query = message.text.strip()
    if len(query) < 2:
        return

    results = db_helper.search_movies_db(query)
    if not results:
        if message.chat.type == enums.ChatType.PRIVATE:
            await message.reply_text(
                f"<b>❌ ɴᴏ ʀᴇꜱᴜʟᴛꜱ ꜰᴏᴜɴᴅ ꜰᴏʀ <code>{query}</code>\n\n"
                f"💡 <i>ᴄʜᴇᴄᴋ ꜱᴘᴇʟʟɪɴɢ ᴏʀ ʀᴇǫᴜᴇꜱᴛ ᴀᴅᴍɪɴ!</i></b>"
            )
        return

    buttons = []
    for idx, movie in results[:10]:
        size_tag = movie.get("size", "FILE")
        title_short = movie["title"][:35]
        buttons.append([
            InlineKeyboardButton(
                f"📁 [{size_tag}] • {title_short}",
                url=f"https://t.me/{client.me.username}?start=get_{idx}"
            )
        ])

    reply_msg = await message.reply_text(
        f"<b>🎬 ʜᴇʀᴇ ɪꜱ ᴡʜᴀᴛ ɪ ꜰᴏᴜɴᴅ ꜰᴏʀ: <code>{query}</code>\n"
        f"📊 ᴛᴏᴛᴀʟ ʀᴇꜱᴜʟᴛꜱ: <code>{len(results)}</code></b>",
        reply_markup=InlineKeyboardMarkup(buttons)
    )
    if Config.AUTO_DELETE_SECONDS > 0:
        asyncio.create_task(auto_delete_task([reply_msg], Config.AUTO_DELETE_SECONDS))

print("🚀 MovieFilterPro Bot Started Successfully!")
app.run()
