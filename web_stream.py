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
        return web.Response(text="MovieFilterPro v3.0 Ultra Cinema Studio Online!", content_type="text/plain")

    @routes.get("/watch/{msg_id}")
    async def watch_page(request):
        msg_id = int(request.match_info["msg_id"])
        token = request.query.get("token", "")
        if not verify_stream_token(msg_id, token):
            return web.Response(text="Invalid or Expired Stream Token", status=403)
        file_info = db.get_file(msg_id)
        raw_title = file_info["name"] if file_info else f"Video #{msg_id}"
        title = html.escape(raw_title)
        size_mb = round((file_info.get("size", 0) / (1024 * 1024)), 1) if file_info else 0
        dl_path = f"/dl/{msg_id}?token={token}"
        full_dl_url = f"{Config.BASE_URL.rstrip('/')}{dl_path}"

        variants = find_quality_variants(file_info) if file_info else []
        q_options = ""
        for v in variants:
            v_tok = make_stream_token(v["msg_id"])
            sel = "selected" if v["msg_id"] == msg_id else ""
            q_options += f'<option value="/watch/{v["msg_id"]}?token={v_tok}" {sel}>{v["label"]} • {html.escape(v["name"][:20])}</option>'
        if not q_options:
            q_options = '<option value="" selected>🎬 Original HD Print</option>'

        page_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>{title} — Tushar Cinema Studio</title>
<style>
  @keyframes rgbFlow {{
    0% {{ background-position: 0% 50%; }}
    50% {{ background-position: 100% 50%; }}
    100% {{ background-position: 0% 50%; }}
  }}
  @keyframes pulseGlow {{
    0%, 100% {{ box-shadow: 0 0 22px rgba(236, 72, 153, 0.55), 0 0 42px rgba(6, 182, 212, 0.35); }}
    50% {{ box-shadow: 0 0 32px rgba(139, 92, 246, 0.8), 0 0 55px rgba(16, 185, 129, 0.45); }}
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    background: radial-gradient(circle at 15% 15%, #240B36 0%, #0F0C29 45%, #05050A 100%);
    color: #F8FAFC;
    font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
    min-height: 100vh;
    padding: 12px;
    display: flex;
    flex-direction: column;
    align-items: center;
  }}
  .wrap {{ width: 100%; max-width: 960px; }}

  /* Rainbow Top Navbar */
  .topbar {{
    display: flex; align-items: center; justify-content: space-between;
    background: linear-gradient(270deg, #FF007F, #FF8C00, #00DFD8, #7928CA, #FF007F);
    background-size: 300% 300%;
    animation: rgbFlow 7s ease infinite;
    padding: 12px 16px; border-radius: 16px; margin-bottom: 12px;
  }}
  .brand {{ font-weight: 900; font-size: 16px; color: #fff; text-shadow: 0 2px 6px rgba(0,0,0,0.5); }}
  .badge-live {{
    background: rgba(9, 10, 15, 0.85); color: #38BDF8; border: 1px solid #38BDF8;
    padding: 4px 11px; border-radius: 999px; font-size: 11.5px; font-weight: 800;
  }}

  /* Movie Title & Stats Strip */
  .title-box {{
    background: linear-gradient(135deg, rgba(255,255,255,0.08), rgba(139,92,246,0.12));
    backdrop-filter: blur(12px);
    border: 1px solid rgba(255,255,255,0.16);
    border-radius: 14px; padding: 12px 15px; margin-bottom: 12px;
  }}
  .title-box h1 {{ font-size: 15.5px; color: #FDE047; line-height: 1.4; word-break: break-word; }}
  .meta-tags {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }}
  .mtag {{
    font-size: 11px; font-weight: 700; padding: 3px 9px; border-radius: 8px;
    background: rgba(0,0,0,0.45); border: 1px solid rgba(255,255,255,0.15);
  }}

  /* RGB Neon Frame Player */
  .rgb-border {{
    padding: 3px; border-radius: 18px;
    background: linear-gradient(270deg, #00F5A0, #00D9F5, #FF007F, #FACC15, #8B5CF6);
    background-size: 300% 300%;
    animation: rgbFlow 6s ease infinite, pulseGlow 4s ease-in-out infinite;
  }}
  .player-shell {{
    position: relative; width: 100%; background: #000; border-radius: 15px; overflow: hidden;
  }}
  video {{
    width: 100%; max-height: 68vh; display: block; background: #000;
    object-fit: contain; transition: filter 0.25s ease;
  }}
  .tap-zone {{
    position: absolute; top: 0; bottom: 54px; width: 34%; z-index: 5;
    display: flex; align-items: center; justify-content: center; user-select: none;
  }}
  .tap-left {{ left: 0; }}
  .tap-right {{ right: 0; }}
  .tap-badge {{
    background: linear-gradient(135deg, #EC4899, #8B5CF6); color: #fff;
    padding: 9px 16px; border-radius: 999px; font-weight: 800; font-size: 14px;
    box-shadow: 0 4px 18px rgba(236,72,153,0.6);
    opacity: 0; transform: scale(0.8); transition: all 0.2s ease;
  }}
  .tap-badge.show {{ opacity: 1; transform: scale(1.08); }}

  /* Glass Control Panels */
  .panel {{
    background: rgba(17, 24, 39, 0.85); backdrop-filter: blur(12px);
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 15px; padding: 12px; margin-top: 12px;
  }}
  .panel-title {{
    font-size: 12px; font-weight: 800; text-transform: uppercase; letter-spacing: 0.8px;
    color: #38BDF8; margin-bottom: 9px; display: flex; align-items: center; gap: 6px;
  }}
  .row {{ display: flex; flex-wrap: wrap; gap: 7px; align-items: center; }}
  button, select {{
    background: #1E293B; color: #F8FAFC; border: 1px solid #334155;
    padding: 8px 11px; border-radius: 10px; font-size: 12.5px; font-weight: 700; cursor: pointer;
    transition: transform 0.12s ease, box-shadow 0.2s ease;
  }}
  button:active {{ transform: scale(0.95); }}
  .b-cyan {{ background: linear-gradient(135deg, #0284C7, #06B6D4); border: none; color: #fff; }}
  .b-pink {{ background: linear-gradient(135deg, #DB2777, #9333EA); border: none; color: #fff; }}
  .b-amber {{ background: linear-gradient(135deg, #D97706, #F59E0B); border: none; color: #fff; }}
  .b-emerald {{ background: linear-gradient(135deg, #059669, #10B981); border: none; color: #fff; }}
  .b-violet {{ background: linear-gradient(135deg, #4F46E5, #7C3AED); border: none; color: #fff; }}

  /* Color Grading Chips */
  .filter-chip {{
    padding: 6px 11px; border-radius: 999px; font-size: 12px; font-weight: 700;
    border: 1px solid rgba(255,255,255,0.2); background: rgba(255,255,255,0.06);
  }}
  .filter-chip.active {{
    background: linear-gradient(90deg, #FF007F, #7928CA); border-color: #F472B6; color: #fff;
    box-shadow: 0 0 12px rgba(236, 72, 153, 0.6);
  }}
  .sliders {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; margin-top: 10px; }}
  .slider-item {{
    background: rgba(0,0,0,0.35); padding: 8px 10px; border-radius: 10px; font-size: 12px;
  }}
  .slider-item input {{ width: 100%; margin-top: 4px; accent-color: #06B6D4; }}

  /* Download & External Players */
  .action-grid {{ display: grid; grid-template-columns: 1fr; gap: 9px; margin-top: 12px; }}
  .btn-main-dl {{
    display: block; text-align: center; padding: 13px; border-radius: 13px;
    background: linear-gradient(90deg, #00C853, #00E676, #00B0FF);
    color: #04130B; text-decoration: none; font-weight: 900; font-size: 15px;
    box-shadow: 0 6px 22px rgba(0, 230, 118, 0.35);
  }}
  .ext-row {{ display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }}
  .btn-ext {{
    display: block; text-align: center; padding: 10px; border-radius: 11px;
    text-decoration: none; font-weight: 800; font-size: 13px; color: #fff;
  }}
  .mx {{ background: linear-gradient(135deg, #2563EB, #1D4ED8); }}
  .vlc {{ background: linear-gradient(135deg, #EA580C, #F97316); }}

  /* Colorful Creator, Copyright & Disclaimer Cards */
  .info-grid {{ display: grid; grid-template-columns: 1fr; gap: 11px; margin-top: 14px; }}
  .card {{ border-radius: 15px; padding: 14px 16px; line-height: 1.55; font-size: 13px; }}
  .c-dev {{
    background: linear-gradient(135deg, rgba(236,72,153,0.22), rgba(124,58,237,0.24));
    border: 1.5px solid #EC4899;
  }}
  .c-dev h3 {{ color: #F472B6; margin-bottom: 6px; font-size: 15px; }}
  .c-copy {{
    background: linear-gradient(135deg, rgba(6,182,212,0.20), rgba(16,185,129,0.20));
    border: 1.5px solid #06B6D4;
  }}
  .c-copy h3 {{ color: #22D3EE; margin-bottom: 6px; font-size: 15px; }}
  .c-disc {{
    background: linear-gradient(135deg, rgba(245,158,11,0.20), rgba(239,68,68,0.20));
    border: 1.5px solid #F59E0B;
  }}
  .c-disc h3 {{ color: #FBBF24; margin-bottom: 6px; font-size: 15px; }}
  .pill {{
    display: inline-block; padding: 4px 10px; border-radius: 999px;
    font-size: 11.5px; font-weight: 800; margin: 4px 4px 0 0; color: #fff;
  }}
  .p1 {{ background: linear-gradient(90deg, #EC4899, #8B5CF6); }}
  .p2 {{ background: linear-gradient(90deg, #0284C7, #06B6D4); }}
  .p3 {{ background: linear-gradient(90deg, #DC2626, #F97316); }}
  .footer {{ text-align: center; color: #94A3B8; font-size: 12px; margin: 16px 0 8px; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="topbar">
    <div class="brand">🎬 MovieFilterPro v3.0 • Ultra Cinema</div>
    <div class="badge-live">✨ COLOR STUDIO</div>
  </div>

  <div class="title-box">
    <h1>🎥 {title}</h1>
    <div class="meta-tags">
      <span class="mtag" style="color:#38BDF8;">📦 Size: {size_mb} MB</span>
      <span class="mtag" style="color:#4ADE80;">⚡ Direct Cloud Relay</span>
      <span class="mtag" style="color:#F472B6;">🎨 Live Color Grading</span>
    </div>
  </div>

  <div class="rgb-border">
    <div class="player-shell" id="playerBox">
      <div class="tap-zone tap-left" id="zoneLeft"><div class="tap-badge" id="badgeLeft">⏪ -10s</div></div>
      <div class="tap-zone tap-right" id="zoneRight"><div class="tap-badge" id="badgeRight">⏩ +10s</div></div>
      <video id="vid" controls playsinline crossorigin="anonymous" preload="metadata" src="{dl_path}"></video>
    </div>
  </div>

  <!-- Pro Playback & Navigation Controls -->
  <div class="panel">
    <div class="panel-title">🎮 Smart Player Controls</div>
    <div class="row">
      <button class="b-cyan" onclick="skipBy(-10)">⏪ -10s</button>
      <button class="b-cyan" onclick="skipBy(10)">+10s ⏩</button>
      <button class="b-violet" onclick="skipBy(30)">+30s 🚀</button>
      <button class="b-pink" onclick="toggleRotate()">🔄 Rotate / Full</button>
      <button class="b-amber" onclick="toggleZoom()" id="zoomBtn">📐 Fit: Contain</button>
      <button class="b-emerald" onclick="togglePiP()">🖼️ Mini PiP</button>
      <button class="b-violet" onclick="takeSnapshot()">📸 Screenshot</button>
    </div>
    <div class="row" style="margin-top:9px;">
      <button id="muteBtn" onclick="toggleMute()">🔊</button>
      <input type="range" id="volSlider" min="0" max="1" step="0.05" value="1" oninput="setVol(this.value)" style="width:90px;accent-color:#EC4899;">
      <select id="speedSel" onchange="setSpeed(this.value)">
        <option value="0.5">0.5x</option>
        <option value="0.75">0.75x</option>
        <option value="1" selected>⚡ 1.0x</option>
        <option value="1.25">1.25x</option>
        <option value="1.5">1.5x</option>
        <option value="2">2.0x</option>
        <option value="2.5">2.5x</option>
      </select>
      <select id="qualSel" onchange="switchQuality(this.value)">
        {q_options}
      </select>
    </div>
  </div>

  <!-- Live Color Grading Studio -->
  <div class="panel">
    <div class="panel-title">🎨 Live Color Grading & Cinema Filters</div>
    <div class="row" id="filterChips">
      <button class="filter-chip active" onclick="applyPreset('none', this)">✨ Normal</button>
      <button class="filter-chip" onclick="applyPreset('hdr', this)">🌈 Vibrant HDR</button>
      <button class="filter-chip" onclick="applyPreset('cinema', this)">🎞️ Teal & Orange</button>
      <button class="filter-chip" onclick="applyPreset('cyber', this)">💜 Cyber Neon</button>
      <button class="filter-chip" onclick="applyPreset('warm', this)">🔥 Golden Warm</button>
      <button class="filter-chip" onclick="applyPreset('noir', this)">🖤 B&W Noir</button>
    </div>
    <div class="sliders">
      <div class="slider-item">
        ☀️ Brightness: <span id="bVal">100%</span>
        <input type="range" id="brightRange" min="60" max="160" value="100" oninput="updateCustomFilter()">
      </div>
      <div class="slider-item">
        🌗 Contrast: <span id="cVal">100%</span>
        <input type="range" id="contRange" min="70" max="160" value="100" oninput="updateCustomFilter()">
      </div>
    </div>
  </div>

  <!-- Download & External App Launchers -->
  <div class="action-grid">
    <a class="btn-main-dl" href="{dl_path}">⚡ Direct Fast Download (Original Quality)</a>
    <div class="ext-row">
      <a class="btn-ext mx" href="intent:{full_dl_url}#Intent;package=com.mxtech.videoplayer.ad;S.title={urllib.parse.quote(raw_title)};end">▶️ Open in MX Player</a>
      <a class="btn-ext vlc" href="vlc://{full_dl_url}">🔶 Open in VLC Player</a>
    </div>
  </div>

  <!-- Colorful Branding, Copyright & Disclaimer -->
  <div class="info-grid">
    <div class="card c-dev">
      <h3>👨‍💻 Bot & Website Developer / Creator Information</h3>
      <p>Yeh Advanced Telegram Bot (<b>MovieFilterPro v3.0</b>) aur yeh Futuristic Color-Grading Web Streaming Studio <b>Tushar Rathva</b> dwara design aur develop kiya gaya hai.</p>
      <div style="margin-top:6px;">
        <span class="pill p1">👑 Developer: Tushar Rathva</span>
        <span class="pill p2">📢 Channel: @southhindimovie476</span>
        <span class="pill p3">🎬 YouTube: Recap Junction Hindi</span>
      </div>
    </div>

    <div class="card c-copy">
      <h3>©️ Copyright & Intellectual Property Notice</h3>
      <p>© 2026 <b>Tushar Rathva • @southhindimovie476</b>. All UI themes, color-grading studio engine, and bot automation scripts are protected. Yeh streaming link sirf personal entertainment ke liye hai—unauthorized re-uploading, mirroring, ya commercial use sakht mana hai.</p>
    </div>

    <div class="card c-disc">
      <h3>⚠️ DMCA & Legal Disclaimer</h3>
      <p><b>Disclaimer:</b> Yeh website aur Telegram bot kisi bhi movie ya video file ko apne server par permanently store ya host nahi karta. Sabhi files directly Telegram Cloud API ke zariye user ki request par real-time stream ki jati hain. Kisi bhi copyright inquiry ke liye <b>{html.escape(Config.SUPPORT_USER)}</b> par sampark karein.</p>
    </div>
  </div>

  <div class="footer">Designed & Engineered with ❤️ by Tushar Rathva • MovieFilterPro v3.0</div>
</div>

<script>
  const vid = document.getElementById('vid');
  const box = document.getElementById('playerBox');
  let baseFilter = '';
  let zoomModes = ['contain', 'cover', 'fill'];
  let zoomLabels = ['📐 Fit: Contain', '🔍 Zoom: Fill', '🖥️ Stretch: 16:9'];
  let zoomIdx = 0;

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

  function setSpeed(s) {{ vid.playbackRate = parseFloat(s); }}
  function switchQuality(url) {{ if (url) window.location.href = url; }}

  function toggleZoom() {{
    zoomIdx = (zoomIdx + 1) % zoomModes.length;
    vid.style.objectFit = zoomModes[zoomIdx];
    document.getElementById('zoomBtn').textContent = zoomLabels[zoomIdx];
  }}

  async function togglePiP() {{
    try {{
      if (document.pictureInPictureElement) await document.exitPictureInPicture();
      else if (vid.requestPictureInPicture) await vid.requestPictureInPicture();
    }} catch (e) {{ alert('Mini PiP is not supported in this browser.'); }}
  }}

  function takeSnapshot() {{
    try {{
      const canvas = document.createElement('canvas');
      canvas.width = vid.videoWidth || 1280;
      canvas.height = vid.videoHeight || 720;
      const ctx = canvas.getContext('2d');
      ctx.filter = vid.style.filter || 'none';
      ctx.drawImage(vid, 0, 0, canvas.width, canvas.height);
      const a = document.createElement('a');
      a.download = 'TusharCinema_Snapshot.png';
      a.href = canvas.toDataURL('image/png');
      a.click();
    }} catch (e) {{ alert('Play video first to capture snapshot!'); }}
  }}

  function applyPreset(type, btn) {{
    document.querySelectorAll('.filter-chip').forEach(c => c.classList.remove('active'));
    btn.classList.add('active');
    if (type === 'none') baseFilter = '';
    else if (type === 'hdr') baseFilter = 'saturate(1.45) contrast(1.12)';
    else if (type === 'cinema') baseFilter = 'sepia(0.22) saturate(1.35) hue-rotate(-10deg)';
    else if (type === 'cyber') baseFilter = 'saturate(1.65) hue-rotate(25deg) contrast(1.15)';
    else if (type === 'warm') baseFilter = 'sepia(0.35) saturate(1.4) brightness(1.04)';
    else if (type === 'noir') baseFilter = 'grayscale(1) contrast(1.35)';
    updateCustomFilter();
  }}

  function updateCustomFilter() {{
    const b = document.getElementById('brightRange').value;
    const c = document.getElementById('contRange').value;
    document.getElementById('bVal').textContent = b + '%';
    document.getElementById('cVal').textContent = c + '%';
    vid.style.filter = `brightness(${{b}}%) contrast(${{c}}%) ${{baseFilter}}`.trim();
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

  let lastLeft = 0, lastRight = 0;
  document.getElementById('zoneLeft').addEventListener('touchend', (e) => {{
    const now = Date.now();
    if (now - lastLeft < 320) {{
      e.preventDefault(); skipBy(-10);
      const b = document.getElementById('badgeLeft');
      b.classList.add('show'); setTimeout(() => b.classList.remove('show'), 550);
    }}
    lastLeft = now;
  }});

  document.getElementById('zoneRight').addEventListener('touchend', (e) => {{
    const now = Date.now();
    if (now - lastRight < 320) {{
      e.preventDefault(); skipBy(10);
      const b = document.getElementById('badgeRight');
      b.classList.add('show'); setTimeout(() => b.classList.remove('show'), 550);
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

        chunk_size = 1024 * 1024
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
    print(f"🌐 Ultra Cinema Color Studio running on port {Config.PORT}")
