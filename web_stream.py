import hmac
import hashlib
import urllib.parse
from aiohttp import web
from config import Config
from database import db

def make_stream_token(msg_id: int) -> str:
    raw = f"{msg_id}:{Config.BOT_TOKEN[:12]}".encode()
    return hmac.new(Config.API_HASH.encode(), raw, hashlib.sha256).hexdigest()[:16]

def verify_stream_token(msg_id: int, token: str) -> bool:
    return hmac.compare_digest(make_stream_token(msg_id), token or "")

def build_links(msg_id: int):
    if not Config.BASE_URL:
        return None, None
    base = Config.BASE_URL.rstrip("/")
    tok = make_stream_token(msg_id)
    dl_url = f"{base}/dl/{msg_id}?token={tok}"
    watch_url = f"{base}/watch/{msg_id}?token={tok}"
    return dl_url, watch_url

async def start_web_server(pyro_client):
    routes = web.RouteTableDef()

    @routes.get("/")
    async def home(request):
        return web.Response(text="MovieFilterPro v3.0 Media & Live TV Server Online!", content_type="text/plain")

    @routes.get("/watch/{msg_id}")
    async def watch_page(request):
        msg_id = int(request.match_info["msg_id"])
        token = request.query.get("token", "")
        if not verify_stream_token(msg_id, token):
            return web.Response(text="Invalid or Expired Stream Token", status=403)
        file_info = db.get_file(msg_id)
        title = file_info["name"] if file_info else f"Video #{msg_id}"
        dl_url = f"/dl/{msg_id}?token={token}"
        html = f"""<!DOCTYPE html>
<html><head><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>body{{background:#0d1117;color:#fff;font-family:sans-serif;text-align:center;padding:16px;}}
video{{width:100%;max-width:850px;border-radius:12px;background:#000;}}
a.btn{{display:inline-block;margin-top:16px;padding:12px 24px;background:#238636;color:#fff;text-decoration:none;border-radius:8px;font-weight:bold;}}</style>
</head><body>
<h3>🎬 {title}</h3>
<video controls playsinline preload="metadata" src="{dl_url}"></video><br>
<a class="btn" href="{dl_url}">⚡ Direct Fast Download</a>
</body></html>"""
        return web.Response(text=html, content_type="text/html")

    @routes.get("/dl/{msg_id}")
    async def download_stream(request):
        msg_id = int(request.match_info["msg_id"])
        token = request.query.get("token", "")
        if not verify_stream_token(msg_id, token):
            return web.Response(text="Unauthorized Link", status=403)
        file_info = db.get_file(msg_id)
        if not file_info:
            return web.Response(text="File Not Found", status=404)
        chat_id = file_info.get("chat_id", Config.DB_CHANNEL_ID)
        msg = await pyro_client.get_messages(chat_id, msg_id)
        if not msg or not (msg.video or msg.document):
            return web.Response(text="Telegram Media Missing", status=404)
        fname = urllib.parse.quote(file_info["name"])
        resp = web.StreamResponse(
            status=200,
            headers={
                "Content-Type": "application/octet-stream",
                "Content-Disposition": f'attachment; filename="{fname}"'
            }
        )
        await resp.prepare(request)
        async for chunk in pyro_client.stream_media(msg):
            await resp.write(chunk)
        await resp.write_eof()
        return resp

    @routes.get("/tvplayer")
    async def tv_player(request):
        stream_url = request.query.get("url", "")
        name = request.query.get("name", "Live TV")
        html = f"""<!DOCTYPE html>
<html><head><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{name}</title>
<script src="https://cdn.jsdelivr.net/npm/hls.js@latest"></script>
<style>body{{background:#000;color:#fff;font-family:sans-serif;text-align:center;margin:0;padding:12px;}}
video{{width:100%;max-width:900px;margin-top:12px;border-radius:10px;}}</style>
</head><body>
<h3>📺 {name}</h3>
<video id="v" controls autoplay playsinline></video>
<script>
var v = document.getElementById('v');
var u = {repr(stream_url)};
if (Hls.isSupported()) {{ var h = new Hls(); h.loadSource(u); h.attachMedia(v); }}
else if (v.canPlayType('application/vnd.apple.mpegurl')) {{ v.src = u; }}
else {{ window.location.href = u; }}
</script></body></html>"""
        return web.Response(text=html, content_type="text/html")

    app = web.Application()
    app.add_routes(routes)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", Config.PORT)
    await site.start()
    print(f"🌐 Web Stream Server running on port {Config.PORT}")
