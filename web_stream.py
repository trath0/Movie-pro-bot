import hmac
import hashlib
import html
import re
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

def find_quality_variants(current_file: dict):
    base_title = re.sub(r"\b(480p|720p|1080p|2160p|4k|hdrip|web-dl|bluray|hevc|x264|x265|esub|dual|audio|hindi|english|mp4|mkv)\b.*", "", current_file["name"], flags=re.I).strip()
    if len(base_title) < 3:
        base_title = current_file["name"][:18]
    variants = []
    for f in db.data.get("files", []):
        if base_title.lower() in f["name"].lower():
            q_match = re.search(r"\b(360p|480p|720p|1080p|2160p|4K)\b", f["name"], re.I)
            label = q_match.group(1).upper() if q_match else "HD"
            variants.append({"msg_id": f["msg_id"], "label": label, "name": f["name"]})
    return variants[:6]

async def start_web_server(pyro_client):
    routes = web.RouteTableDef()

    @routes.get("/")
    async def home(request):
        return web.Response(text="MovieFilterPro v3.0 Cinema Stream Server Online!", content_type="text/plain")

    @routes.get("/watch/{msg_id}")
    async def watch_page(request):
        msg_id = int(request.match_info["msg_id"])
        token = request.query.get("token", "")
        if not verify_stream_token(msg_id, token):
            return web.Response(text="Invalid or Expired Stream Token", status=403)
        file_info = db.get_file(msg_id)
        raw_title = file_info["name"] if file_info else f"Video #{msg_id}"
        title = html.escape(raw_title)
        dl_url = f"/dl/{msg_id}?token={token}"

        variants = find_quality_variants(file_info) if file_info else []
        q_options = ""
        for v in variants:
            v_tok = make_stream_token(v["msg_id"])
            sel = "selected" if v["msg_id"] == msg_id else ""
            q_options += f'<option value="/watch/{v["msg_id"]}?token={v_tok}" {sel}>{v["label"]} ({html.escape(v["name"][:22])})</option>'
        if not q_options:
            q_options = f'<option value="" selected>Auto HD (Original)</option>'

        page_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>{title} — MovieFilterPro Cinema</title>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    background: radial-gradient(circle at top, #18122B 0%, #090A0F 70%);
    color: #F8FAFC;
    font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
    min-height: 100vh;
    padding: 14px;
    display: flex;
    flex-direction: column;
    align-items: center;
  }}
  .wrap {{ width: 100%; max-width: 920px; }}
  .topbar {{
    display: flex; align-items: center; justify-content: space-between;
    background: linear-gradient(90deg, #FF007F, #7928CA, #00DFD8);
    padding: 10px 16px; border-radius: 14px; margin-bottom: 14px;
    box-shadow: 0 6px 24px rgba(121, 40, 202, 0.45);
  }}
  .brand {{ font-weight: 800; font-size: 16px; letter-spacing: 0.4px; color: #fff; text-shadow: 0 1px 4px rgba(0,0,0,0.4); }}
  .badge-live {{ background: #111827; color: #38BDF8; padding: 4px 10px; border-radius: 20px; font-size: 12px; font-weight: 700; }}
  .title-box {{
    background: rgba(255,255,255,0.05); border: 1px solid rgba(255,255,255,0.12);
    border-radius: 12px; padding: 12px 14px; margin-bottom: 12px;
  }}
  .title-box h1 {{ font-size: 16px; color: #FDE047; line-height: 1.4; word-break: break-word; }}
  .player-shell {{
    position: relative; width: 100%; background: #000; border-radius: 16px; overflow: hidden;
    border: 2px solid #7C3AED; box-shadow: 0 10px 35px rgba(0,0,0,0.75);
  }}
  video {{ width: 100%; max-height: 70vh; display: block; background: #000; }}
  .tap-zone {{
    position: absolute; top: 0; bottom: 52px; width: 35%; z-index: 5;
    display: flex; align-items: center; justify-content: center;
    pointer-events: auto; user-select: none;
  }}
  .tap-left {{ left: 0; }}
  .tap-right {{ right: 0; }}
  .tap-badge {{
    background: rgba(0, 0, 0, 0.72); color: #38BDF8; border: 1px solid #38BDF8;
    padding: 8px 14px; border-radius: 999px; font-weight: 700; font-size: 14px;
    opacity: 0; transform: scale(0.85); transition: all 0.2s ease;
  }}
  .tap-badge.show {{ opacity: 1; transform: scale(1.05); }}
  .controls-bar {{
    display: flex; flex-wrap: wrap; gap: 8px; align-items: center; justify-content: space-between;
    background: #111827; padding: 12px; border-radius: 14px; margin-top: 12px;
    border: 1px solid rgba(255,255,255,0.1);
  }}
  .ctrl-group {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}
  button, select {{
    background: #1F2937; color: #F9FAFB; border: 1px solid #374151;
    padding: 8px 12px; border-radius: 10px; font-size: 13px; font-weight: 600; cursor: pointer;
  }}
  button:active {{ transform: scale(0.96); }}
  .btn-skip {{ background: linear-gradient(135deg, #2563EB, #06B6D4); border: none; color: #fff; }}
  .btn-rot {{ background: linear-gradient(135deg, #EC4899, #8B5CF6); border: none; color: #fff; }}
  .btn-dl {{
    display: block; text-align: center; width: 100%; margin-top: 12px; padding: 13px;
    background: linear-gradient(90deg, #10B981, #059669); color: #fff;
    text-decoration: none; border-radius: 12px; font-weight: 800; font-size: 15px;
    box-shadow: 0 6px 20px rgba(16, 185, 129, 0.35);
  }}
  input[type="range"] {{ width: 85px; accent-color: #F43F5E; }}
  .info-grid {{
    display: grid; grid-template-columns: 1fr; gap: 12px; margin-top: 16px;
  }}
  .card {{
    border-radius: 14px; padding: 14px 16px; line-height: 1.55; font-size: 13.5px;
  }}
  .card-creator {{
    background: linear-gradient(135deg, rgba(139,92,246,0.22), rgba(236,72,153,0.18));
    border: 1px solid #A855F7;
  }}
  .card-creator h3 {{ color: #F472B6; margin-bottom: 6px; font-size: 15px; }}
  .card-copyright {{
    background: linear-gradient(135deg, rgba(14,165,233,0.18), rgba(16,185,129,0.16));
    border: 1px solid #0EA5E9;
  }}
  .card-copyright h3 {{ color: #38BDF8; margin-bottom: 6px; font-size: 15px; }}
  .card-disclaimer {{
    background: linear-gradient(135deg, rgba(245,158,11,0.18), rgba(239,68,68,0.16));
    border: 1px solid #F59E0B;
  }}
  .card-disclaimer h3 {{ color: #FBBF24; margin-bottom: 6px; font-size: 15px; }}
  .pill {{
    display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 700; margin: 3px 4px 0 0;
  }}
  .p-pink {{ background: #BE185D; color: #fff; }}
  .p-cyan {{ background: #0369A1; color: #fff; }}
  .p-amber {{ background: #B45309; color: #fff; }}
  .footer {{ text-align: center; color: #94A3B8; font-size: 12px; margin: 18px 0 8px; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="topbar">
    <div class="brand">🎬 MovieFilterPro v3.0 • Cinema Stream</div>
    <div class="badge-live">⚡ HD STREAM</div>
  </div>

  <div class="title-box">
    <h1>🎥 {title}</h1>
  </div>

  <div class="player-shell" id="playerBox">
    <div class="tap-zone tap-left" id="zoneLeft"><div class="tap-badge" id="badgeLeft">⏪ -10s</div></div>
    <div class="tap-zone tap-right" id="zoneRight"><div class="tap-badge" id="badgeRight">⏩ +10s</div></div>
    <video id="vid" controls playsinline preload="metadata" src="{dl_url}"></video>
  </div>

  <div class="controls-bar">
    <div class="ctrl-group">
      <button class="btn-skip" onclick="skipBy(-10)">⏪ -10s</button>
      <button class="btn-skip" onclick="skipBy(10)">+10s ⏩</button>
      <button class="btn-rot" onclick="toggleRotate()">🔄 Rotate / Fullscreen</button>
    </div>

    <div class="ctrl-group">
      <button id="muteBtn" onclick="toggleMute()">🔊</button>
      <input type="range" id="volSlider" min="0" max="1" step="0.05" value="1" oninput="setVol(this.value)">
      <select id="speedSel" onchange="setSpeed(this.value)" title="Playback Speed">
        <option value="0.75">0.75x</option>
        <option value="1" selected>1.0x</option>
        <option value="1.25">1.25x</option>
        <option value="1.5">1.5x</option>
        <option value="2">2.0x</option>
      </select>
      <select id="qualSel" onchange="switchQuality(this.value)" title="Quality">
        {q_options}
      </select>
    </div>
  </div>

  <a class="btn-dl" href="{dl_url}">⚡ Direct Fast Download (Original Print)</a>

  <div class="info-grid">
    <div class="card card-creator">
      <h3>👨‍💻 Bot & Website Creator / Developer Info</h3>
      <p>Yeh Telegram Bot (<b>MovieFilterPro v3.0</b>) aur yeh Custom Web Streaming Player <b>Tushar Rathva</b> dwara design aur develop kiya gaya hai.</p>
      <div style="margin-top:6px;">
        <span class="pill p-pink">✨ Developer: Tushar Rathva</span>
        <span class="pill p-cyan">📢 Telegram: @southhindimovie476</span>
        <span class="pill p-amber">🎥 YouTube: Recap Junction Hindi</span>
      </div>
    </div>

    <div class="card card-copyright">
      <h3>©️ Copyright & Ownership Notice</h3>
      <p>© 2026 <b>Tushar Rathva • @southhindimovie476</b>. All UI, streaming engine, and bot automation rights reserved. Stream link sirf personal viewing ke liye hai—unauthorized re-upload ya commercial distribution mana hai.</p>
    </div>

    <div class="card card-disclaimer">
      <h3>⚠️ DMCA & Legal Disclaimer</h3>
      <p><b>Disclaimer:</b> Yeh website aur Telegram bot kisi bhi video file ko apne server par permanently store ya host nahi karta. Sabhi media streams directly Telegram Cloud API ke zariye user request par relay kiye jate hain. Agar kisi content owner ko koi aapatti ho to kripya <b>{html.escape(Config.SUPPORT_USER)}</b> par sampark karein.</p>
    </div>
  </div>

  <div class="footer">Powered by MovieFilterPro v3.0 • Built with ❤️ by Tushar Rathva</div>
</div>

<script>
  const vid = document.getElementById('vid');
  const box = document.getElementById('playerBox');

  function skipBy(sec) {{
    vid.currentTime = Math.max(0, Math.min(vid.duration || 999999, vid.currentTime + sec));
  }}

  function setVol(v) {{
    vid.volume = v;
    vid.muted = (parseFloat(v) === 0);
    document.getElementById('muteBtn').textContent = vid.muted ? '🔇' : '🔊';
  }}

  function toggleMute() {{
    vid.muted = !vid.muted;
    document.getElementById('muteBtn').textContent = vid.muted ? '🔇' : '🔊';
  }}

  function setSpeed(s) {{
    vid.playbackRate = parseFloat(s);
  }}

  function switchQuality(url) {{
    if (url) window.location.href = url;
  }}

  async function toggleRotate() {{
    try {{
      if (!document.fullscreenElement) {{
        if (box.requestFullscreen) await box.requestFullscreen();
        else if (vid.webkitEnterFullscreen) vid.webkitEnterFullscreen();
        if (screen.orientation && screen.orientation.lock) {{
          await screen.orientation.lock('landscape').catch(() => {{}});
        }}
      }} else {{
        await document.exitFullscreen();
      }}
    }} catch (e) {{
      if (vid.webkitEnterFullscreen) vid.webkitEnterFullscreen();
    }}
  }}

  // Double-tap Left / Right Skip
  let lastLeft = 0, lastRight = 0;
  document.getElementById('zoneLeft').addEventListener('touchend', (e) => {{
    const now = Date.now();
    if (now - lastLeft < 320) {{
      e.preventDefault();
      skipBy(-10);
      const b = document.getElementById('badgeLeft');
      b.classList.add('show');
      setTimeout(() => b.classList.remove('show'), 550);
    }}
    lastLeft = now;
  }});

  document.getElementById('zoneRight').addEventListener('touchend', (e) => {{
    const now = Date.now();
    if (now - lastRight < 320) {{
      e.preventDefault();
      skipBy(10);
      const b = document.getElementById('badgeRight');
      b.classList.add('show');
      setTimeout(() => b.classList.remove('show'), 550);
    }}
    lastRight = now;
  }});
</script>
</body>
</html>"""
        return web.Response(text=page_html, content_type="text/html")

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
        media = msg.video or msg.document
        file_size = getattr(media, "file_size", 0) or file_info.get("size", 0)
        fname = urllib.parse.quote(file_info["name"])

        range_header = request.headers.get("Range")
        start = 0
        end = file_size - 1 if file_size else None
        status = 200
        headers = {
            "Content-Type": "video/mp4",
            "Accept-Ranges": "bytes",
            "Content-Disposition": f'inline; filename="{fname}"'
        }

        if range_header and file_size:
            m = re.match(r"bytes=(\d+)-(\d*)", range_header)
            if m:
                start = int(m.group(1))
                if m.group(2):
                    end = int(m.group(2))
                status = 206
                headers["Content-Range"] = f"bytes {start}-{end}/{file_size}"
                headers["Content-Length"] = str(end - start + 1)
        elif file_size:
            headers["Content-Length"] = str(file_size)

        resp = web.StreamResponse(status=status, headers=headers)
        await resp.prepare(request)

        chunk_size = 1024 * 1024  # 1MB chunks
        offset = start // chunk_size
        skip_bytes = start % chunk_size
        sent = 0
        limit = (end - start + 1) if end is not None else None

        try:
            async for chunk in pyro_client.stream_media(msg, offset=offset):
                if skip_bytes:
                    chunk = chunk[skip_bytes:]
                    skip_bytes = 0
                if limit is not None and sent + len(chunk) > limit:
                    chunk = chunk[: limit - sent]
                if not chunk:
                    break
                await resp.write(chunk)
                sent += len(chunk)
                if limit is not None and sent >= limit:
                    break
        except Exception:
            pass
        await resp.write_eof()
        return resp

    @routes.get("/tvplayer")
    async def tv_player(request):
        stream_url = request.query.get("url", "")
        name = html.escape(request.query.get("name", "Live TV"))
        page_html = f"""<!DOCTYPE html>
<html><head><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{name}</title>
<script src="https://cdn.jsdelivr.net/npm/hls.js@latest"></script>
<style>body{{background:#090A0F;color:#fff;font-family:sans-serif;text-align:center;margin:0;padding:14px;}}
video{{width:100%;max-width:900px;margin-top:12px;border-radius:12px;border:2px solid #06B6D4;}}</style>
</head><body>
<h3>📺 {name} • Tushar Rathva Live TV</h3>
<video id="v" controls autoplay playsinline></video>
<script>
var v = document.getElementById('v');
var u = {repr(stream_url)};
if (Hls.isSupported()) {{ var h = new Hls(); h.loadSource(u); h.attachMedia(v); }}
else if (v.canPlayType('application/vnd.apple.mpegurl')) {{ v.src = u; }}
else {{ window.location.href = u; }}
</script></body></html>"""
        return web.Response(text=page_html, content_type="text/html")

    app = web.Application()
    app.add_routes(routes)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", Config.PORT)
    await site.start()
    print(f"🌐 Cinema Web Stream Server running on port {Config.PORT}")
