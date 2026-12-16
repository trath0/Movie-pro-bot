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
        return web.Response(text="MovieFilterPro v3.0 — 3D Holographic Cinema Studio Online!", content_type="text/plain")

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
            q_options = '<option value="" selected>🎬 Original 3D HD Print</option>'

        page_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>{title} — Tushar 3D Cinema Studio</title>
<style>
  @keyframes holoShift {{
    0% {{ background-position: 0% 50%; }}
    50% {{ background-position: 100% 50%; }}
    100% {{ background-position: 0% 50%; }}
  }}
  @keyframes float3D {{
    0%, 100% {{ transform: translateY(0px) rotateX(0deg); }}
    50% {{ transform: translateY(-4px) rotateX(1.2deg); }}
  }}
  @keyframes neonPulse {{
    0%, 100% {{ box-shadow: 0 18px 45px rgba(236,72,153,0.45), 0 0 28px rgba(0,245,212,0.4), inset 0 0 15px rgba(255,255,255,0.12); }}
    50% {{ box-shadow: 0 24px 60px rgba(124,58,237,0.65), 0 0 38px rgba(56,189,248,0.6), inset 0 0 20px rgba(255,255,255,0.2); }}
  }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    background:
      radial-gradient(circle at 12% 10%, rgba(255, 0, 128, 0.25) 0%, transparent 40%),
      radial-gradient(circle at 88% 20%, rgba(0, 223, 216, 0.22) 0%, transparent 45%),
      radial-gradient(circle at 50% 90%, rgba(121, 40, 202, 0.3) 0%, transparent 50%),
      #05040D;
    color: #F8FAFC;
    font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
    min-height: 100vh;
    padding: 12px;
    display: flex;
    flex-direction: column;
    align-items: center;
    perspective: 1200px;
    transition: background 0.4s ease;
  }}
  body.lights-off {{
    background: #000000 !important;
  }}
  body.lights-off .hide-in-dark {{
    opacity: 0.14;
    pointer-events: none;
    transition: opacity 0.35s ease;
  }}
  .wrap {{
    width: 100%;
    max-width: 980px;
    transform-style: preserve-3d;
  }}

  /* 3D Holographic Header */
  .topbar {{
    display: flex; align-items: center; justify-content: space-between;
    background: linear-gradient(270deg, #FF007F, #7928CA, #00DFD8, #FF8C00, #FF007F);
    background-size: 350% 350%;
    animation: holoShift 8s ease infinite, float3D 5s ease-in-out infinite;
    padding: 13px 16px; border-radius: 18px; margin-bottom: 13px;
    box-shadow: 0 12px 30px rgba(121, 40, 202, 0.5), inset 0 1px 1px rgba(255,255,255,0.45);
    border: 1px solid rgba(255,255,255,0.3);
  }}
  .brand {{
    font-weight: 900; font-size: 15.5px; color: #fff;
    text-shadow: 0 2px 8px rgba(0,0,0,0.6);
    letter-spacing: 0.3px;
  }}
  .badge-3d {{
    background: rgba(5, 4, 13, 0.85); color: #00F5D4;
    border: 1.5px solid #00F5D4;
    padding: 4px 11px; border-radius: 999px; font-size: 11px; font-weight: 900;
    box-shadow: 0 0 12px rgba(0,245,212,0.5);
  }}

  /* 3D Glass Title Card */
  .title-box {{
    background: linear-gradient(145deg, rgba(30, 27, 75, 0.65), rgba(15, 23, 42, 0.85));
    backdrop-filter: blur(16px);
    border: 1px solid rgba(255,255,255,0.18);
    border-top: 1px solid rgba(255,255,255,0.35);
    border-radius: 16px; padding: 13px 15px; margin-bottom: 13px;
    box-shadow: 0 14px 32px rgba(0,0,0,0.55);
  }}
  .title-box h1 {{
    font-size: 15.5px;
    background: linear-gradient(90deg, #FDE047, #38BDF8, #F472B6);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    line-height: 1.4; word-break: break-word;
  }}
  .meta-tags {{ display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }}
  .mtag {{
    font-size: 11px; font-weight: 800; padding: 4px 10px; border-radius: 999px;
    background: rgba(0,0,0,0.5); border: 1px solid rgba(255,255,255,0.16);
    box-shadow: 0 4px 10px rgba(0,0,0,0.35);
  }}

  /* 3D Interactive Stage & Video Frame */
  .stage-3d {{
    perspective: 1100px;
    margin-bottom: 4px;
  }}
  .rgb-frame {{
    padding: 3.5px;
    border-radius: 20px;
    background: linear-gradient(270deg, #00F5D4, #00BBF9, #FF007F, #FEE440, #9B5DE5);
    background-size: 350% 350%;
    animation: holoShift 6s ease infinite, neonPulse 4s ease-in-out infinite;
    transform-style: preserve-3d;
    transition: transform 0.15s ease-out;
  }}
  .player-shell {{
    position: relative; width: 100%; background: #000; border-radius: 17px; overflow: hidden;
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
    background: linear-gradient(135deg, #FF007F, #7928CA); color: #fff;
    padding: 10px 18px; border-radius: 999px; font-weight: 900; font-size: 14px;
    box-shadow: 0 8px 25px rgba(255,0,127,0.7);
    opacity: 0; transform: scale(0.75) translateZ(30px); transition: all 0.2s ease;
  }}
  .tap-badge.show {{ opacity: 1; transform: scale(1.08) translateZ(30px); }}

  /* 3D Elevated Glass Control Panels */
  .panel {{
    background: linear-gradient(145deg, rgba(24, 24, 48, 0.85), rgba(10, 12, 24, 0.92));
    backdrop-filter: blur(14px);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-top: 1px solid rgba(255, 255, 255, 0.28);
    border-radius: 18px; padding: 13px; margin-top: 13px;
    box-shadow: 0 14px 30px rgba(0,0,0,0.6), inset 0 1px 0 rgba(255,255,255,0.12);
    transition: transform 0.2s ease, opacity 0.35s ease;
  }}
  .panel-title {{
    font-size: 11.5px; font-weight: 900; text-transform: uppercase; letter-spacing: 0.9px;
    color: #00F5D4; margin-bottom: 10px; display: flex; align-items: center; justify-content: space-between;
  }}
  .row {{ display: flex; flex-wrap: wrap; gap: 7px; align-items: center; }}

  /* 3D Tactile Buttons */
  button, select {{
    background: linear-gradient(180deg, #273449, #161E2E);
    color: #F8FAFC;
    border: 1px solid rgba(255,255,255,0.18);
    border-bottom: 3px solid rgba(0,0,0,0.65);
    padding: 8px 11px; border-radius: 11px; font-size: 12px; font-weight: 800; cursor: pointer;
    box-shadow: 0 5px 12px rgba(0,0,0,0.4);
    transition: transform 0.1s ease, filter 0.15s ease;
  }}
  button:active {{
    transform: translateY(2px) scale(0.97);
    border-bottom-width: 1px;
  }}
  .b-cyan {{ background: linear-gradient(135deg, #0284C7, #00D9F5); border-color: #38BDF8; color: #031525; }}
  .b-pink {{ background: linear-gradient(135deg, #EC4899, #8B5CF6); border-color: #F472B6; color: #fff; }}
  .b-amber {{ background: linear-gradient(135deg, #F59E0B, #EA580C); border-color: #FCD34D; color: #fff; }}
  .b-emerald {{ background: linear-gradient(135deg, #10B981, #059669); border-color: #6EE7B7; color: #fff; }}
  .b-violet {{ background: linear-gradient(135deg, #6366F1, #A855F7); border-color: #C084FC; color: #fff; }}
  .b-dark {{ background: linear-gradient(135deg, #111827, #374151); border-color: #9CA3AF; color: #FDE047; }}

  /* Filter Chips */
  .filter-chip {{
    padding: 6px 12px; border-radius: 999px; font-size: 12px; font-weight: 800;
    background: rgba(255,255,255,0.07);
  }}
  .filter-chip.active {{
    background: linear-gradient(90deg, #FF007F, #7928CA, #00DFD8);
    border-color: #fff; color: #fff;
    box-shadow: 0 0 16px rgba(236, 72, 153, 0.75);
  }}
  .sliders {{ display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 8px; margin-top: 10px; }}
  @media (max-width: 520px) {{ .sliders {{ grid-template-columns: 1fr; }} }}
  .slider-item {{
    background: rgba(0,0,0,0.45); padding: 8px 10px; border-radius: 12px;
    font-size: 11.5px; font-weight: 700; border: 1px solid rgba(255,255,255,0.08);
  }}
  .slider-item input {{ width: 100%; margin-top: 5px; accent-color: #00F5D4; }}

  /* 3D Download & External Players */
  .action-grid {{ display: grid; grid-template-columns: 1fr; gap: 10px; margin-top: 14px; }}
  .btn-main-dl {{
    display: block; text-align: center; padding: 14px; border-radius: 15px;
    background: linear-gradient(90deg, #00F5A0, #00D9F5, #00F5A0);
    background-size: 200% 200%;
    animation: holoShift 4s ease infinite;
    color: #04130B; text-decoration: none; font-weight: 900; font-size: 15px;
    border-bottom: 4px solid #047857;
    box-shadow: 0 10px 26px rgba(0, 245, 160, 0.4);
  }}
  .ext-row {{ display: grid; grid-template-columns: 1fr 1fr; gap: 9px; }}
  .btn-ext {{
    display: block; text-align: center; padding: 11px; border-radius: 13px;
    text-decoration: none; font-weight: 800; font-size: 13px; color: #fff;
    border-bottom: 3px solid rgba(0,0,0,0.5);
    box-shadow: 0 6px 16px rgba(0,0,0,0.45);
  }}
  .mx {{ background: linear-gradient(135deg, #2563EB, #38BDF8); }}
  .vlc {{ background: linear-gradient(135deg, #EA580C, #FACC15); color: #111; }}

  /* 3D Floating Info Cards */
  .info-grid {{ display: grid; grid-template-columns: 1fr; gap: 12px; margin-top: 15px; }}
  .card {{
    border-radius: 17px; padding: 15px 16px; line-height: 1.55; font-size: 13px;
    box-shadow: 0 14px 30px rgba(0,0,0,0.55), inset 0 1px 1px rgba(255,255,255,0.22);
    transform: translateZ(10px);
  }}
  .c-dev {{
    background: linear-gradient(135deg, rgba(236,72,153,0.25), rgba(124,58,237,0.28));
    border: 1.5px solid #F472B6;
  }}
  .c-dev h3 {{ color: #F9A8D4; margin-bottom: 6px; font-size: 15px; }}
  .c-copy {{
    background: linear-gradient(135deg, rgba(6,182,212,0.22), rgba(16,185,129,0.22));
    border: 1.5px solid #22D3EE;
  }}
  .c-copy h3 {{ color: #67E8F9; margin-bottom: 6px; font-size: 15px; }}
  .c-disc {{
    background: linear-gradient(135deg, rgba(245,158,11,0.22), rgba(239,68,68,0.22));
    border: 1.5px solid #FBBF24;
  }}
  .c-disc h3 {{ color: #FDE047; margin-bottom: 6px; font-size: 15px; }}
  .pill {{
    display: inline-block; padding: 4px 11px; border-radius: 999px;
    font-size: 11.5px; font-weight: 800; margin: 5px 5px 0 0; color: #fff;
    box-shadow: 0 4px 12px rgba(0,0,0,0.35);
  }}
  .p1 {{ background: linear-gradient(90deg, #EC4899, #8B5CF6); }}
  .p2 {{ background: linear-gradient(90deg, #0284C7, #06B6D4); }}
  .p3 {{ background: linear-gradient(90deg, #DC2626, #F97316); }}
  .footer {{ text-align: center; color: #94A3B8; font-size: 12px; margin: 18px 0 10px; }}
</style>
</head>
<body>
<div class="wrap">
  <div class="topbar hide-in-dark">
    <div class="brand">🎬 MovieFilterPro v3.0 • 3D IMAX</div>
    <div class="badge-3d">🧊 3D STUDIO</div>
  </div>

  <div class="title-box hide-in-dark">
    <h1>🎥 {title}</h1>
    <div class="meta-tags">
      <span class="mtag" style="color:#38BDF8;">📦 {size_mb} MB</span>
      <span class="mtag" style="color:#00F5D4;">🧊 3D Holo UI</span>
      <span class="mtag" style="color:#F472B6;">🔊 200% Audio Boost</span>
      <span class="mtag" style="color:#FDE047;">🎨 Color Grading</span>
    </div>
  </div>

  <!-- 3D Tilt Stage -->
  <div class="stage-3d" id="stage3d">
    <div class="rgb-frame" id="rgbFrame">
      <div class="player-shell" id="playerBox">
        <div class="tap-zone tap-left" id="zoneLeft"><div class="tap-badge" id="badgeLeft">⏪ -10s</div></div>
        <div class="tap-zone tap-right" id="zoneRight"><div class="tap-badge" id="badgeRight">⏩ +10s</div></div>
        <video id="vid" controls playsinline crossorigin="anonymous" preload="metadata" src="{dl_path}"></video>
      </div>
    </div>
  </div>

  <!-- Pro Playback & 3D Theater Controls -->
  <div class="panel">
    <div class="panel-title">
      <span>🎮 3D Cinema & Playback Controls</span>
      <span id="statusBadge" style="color:#FDE047;font-size:11px;"></span>
    </div>
    <div class="row">
      <button class="b-cyan" onclick="skipBy(-30)">⏪ -30s</button>
      <button class="b-cyan" onclick="skipBy(-10)">⏪ -10s</button>
      <button class="b-cyan" onclick="skipBy(10)">+10s ⏩</button>
      <button class="b-violet" onclick="skipBy(30)">+30s 🚀</button>
      <button class="b-pink" onclick="toggleRotate()">🔄 Rotate / Full</button>
      <button class="b-dark" onclick="toggleLights()" id="lightBtn">💡 Lights Off</button>
      <button class="b-amber" onclick="toggleZoom()" id="zoomBtn">📐 Fit: Contain</button>
      <button class="b-emerald" onclick="togglePiP()">🖼️ Mini PiP</button>
      <button class="b-violet" onclick="takeSnapshot()">📸 Snapshot</button>
      <button class="b-pink" onclick="toggle3DTilt()" id="tiltBtn">🧊 3D Tilt: ON</button>
    </div>

    <div class="row" style="margin-top:10px;">
      <button id="muteBtn" onclick="toggleMute()">🔊</button>
      <button class="b-amber" onclick="toggleBass()" id="bassBtn">🎵 Bass Boost: OFF</button>
      <button class="b-cyan" onclick="toggleLoopAB()" id="loopBtn">🔁 A-B Loop: OFF</button>
      <select id="sleepSel" onchange="setSleepTimer(this.value)">
        <option value="0">⏲️ Sleep Timer: OFF</option>
        <option value="15">⏲️ 15 Mins</option>
        <option value="30">⏲️ 30 Mins</option>
        <option value="60">⏲️ 60 Mins</option>
      </select>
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

    <div style="margin-top:9px;background:rgba(0,0,0,0.4);padding:8px 11px;border-radius:11px;font-size:12px;font-weight:700;">
      🔊 Super Volume Booster: <span id="volVal" style="color:#00F5D4;">100%</span>
      <input type="range" id="volSlider" min="0" max="2" step="0.05" value="1" oninput="setBoostVol(this.value)" style="width:100%;margin-top:4px;accent-color:#FF007F;">
    </div>
  </div>

  <!-- Live Color Grading Studio -->
  <div class="panel hide-in-dark">
    <div class="panel-title"><span>🎨 Live 3D Color Grading Studio</span></div>
    <div class="row" id="filterChips">
      <button class="filter-chip active" onclick="applyPreset('none', this)">✨ Normal</button>
      <button class="filter-chip" onclick="applyPreset('imax', this)">🧊 IMAX 3D Pop</button>
      <button class="filter-chip" onclick="applyPreset('cinema', this)">🎞️ Teal & Orange</button>
      <button class="filter-chip" onclick="applyPreset('cyber', this)">💜 Cyberpunk 3D</button>
      <button class="filter-chip" onclick="applyPreset('warm', this)">🔥 Golden Warm</button>
      <button class="filter-chip" onclick="applyPreset('noir', this)">🖤 B&W Noir</button>
    </div>
    <div class="sliders">
      <div class="slider-item">
        ☀️ Brightness: <span id="bVal">100%</span>
        <input type="range" id="brightRange" min="60" max="165" value="100" oninput="updateCustomFilter()">
      </div>
      <div class="slider-item">
        🌗 Contrast: <span id="cVal">100%</span>
        <input type="range" id="contRange" min="70" max="165" value="100" oninput="updateCustomFilter()">
      </div>
      <div class="slider-item">
        🌈 Saturation: <span id="sVal">100%</span>
        <input type="range" id="satRange" min="0" max="200" value="100" oninput="updateCustomFilter()">
      </div>
    </div>
  </div>

  <!-- Download & External App Launchers -->
  <div class="action-grid hide-in-dark">
    <a class="btn-main-dl" href="{dl_path}">⚡ Direct High-Speed Download (Original Print)</a>
    <div class="ext-row">
      <a class="btn-ext mx" href="intent:{full_dl_url}#Intent;package=com.mxtech.videoplayer.ad;S.title={urllib.parse.quote(raw_title)};end">▶️ Open in MX Player</a>
      <a class="btn-ext vlc" href="vlc://{full_dl_url}">🔶 Open in VLC Player</a>
    </div>
  </div>

  <!-- 3D Developer, Copyright & Disclaimer Cards -->
  <div class="info-grid hide-in-dark">
    <div class="card c-dev">
      <h3>👨‍💻 Bot & 3D Website Creator / Developer</h3>
      <p>Yeh Advanced Telegram Bot (<b>MovieFilterPro v3.0</b>) aur yeh 3D Holographic Color-Grading Web Cinema Studio <b>Tushar Rathva</b> dwara design aur develop kiya gaya hai.</p>
      <div style="margin-top:6px;">
        <span class="pill p1">👑 Developer: Tushar Rathva</span>
        <span class="pill p2">📢 Telegram: @southhindimovie476</span>
        <span class="pill p3">🎬 YouTube: Recap Junction Hindi</span>
      </div>
    </div>

    <div class="card c-copy">
      <h3>©️ Copyright & Ownership Notice</h3>
      <p>© 2026 <b>Tushar Rathva • @southhindimovie476</b>. All 3D UI themes, live color-grading engine, and bot automation scripts are reserved. Yeh link sirf personal viewing ke liye hai—unauthorized re-upload ya commercial use mana hai.</p>
    </div>

    <div class="card c-disc">
      <h3>⚠️ DMCA & Legal Disclaimer</h3>
      <p><b>Disclaimer:</b> Yeh website aur Telegram bot kisi bhi video file ko apne server par store ya host nahi karta. Sabhi media streams directly Telegram Cloud API ke zariye user request par relay kiye jate hain. Kisi bhi copyright inquiry ke liye <b>{html.escape(Config.SUPPORT_USER)}</b> par sampark karein.</p>
    </div>
  </div>

  <div class="footer hide-in-dark">Engineered in 3D with ❤️ by Tushar Rathva • MovieFilterPro v3.0</div>
</div>

<script>
  const vid = document.getElementById('vid');
  const box = document.getElementById('playerBox');
  const frame = document.getElementById('rgbFrame');
  let baseFilter = '';
  let zoomModes = ['contain', 'cover', 'fill'];
  let zoomLabels = ['📐 Fit: Contain', '🔍 Zoom: Fill', '🖥️ Stretch: 16:9'];
  let zoomIdx = 0;
  let tiltEnabled = true;

  // Web Audio API Super Volume & Bass Booster
  let audioCtx, gainNode, bassFilter, bassOn = false;
  function initAudioBoost() {{
    if (audioCtx) return;
    try {{
      const AudioContext = window.AudioContext || window.webkitAudioContext;
      audioCtx = new AudioContext();
      const src = audioCtx.createMediaElementSource(vid);
      gainNode = audioCtx.createGain();
      bassFilter = audioCtx.createBiquadFilter();
      bassFilter.type = 'lowshelf';
      bassFilter.frequency.value = 180;
      bassFilter.gain.value = 0;
      src.connect(bassFilter);
      bassFilter.connect(gainNode);
      gainNode.connect(audioCtx.destination);
    }} catch (e) {{}}
  }}

  function setBoostVol(v) {{
    const val = parseFloat(v);
    document.getElementById('volVal').textContent = Math.round(val * 100) + '%';
    if (val <= 1) {{
      vid.volume = val;
      if (gainNode) gainNode.gain.value = 1;
    }} else {{
      initAudioBoost();
      vid.volume = 1;
      if (gainNode) gainNode.gain.value = val;
    }}
    vid.muted = (val === 0);
    document.getElementById('muteBtn').textContent = vid.muted ? '🔇' : '🔊';
  }}

  function toggleBass() {{
    initAudioBoost();
    bassOn = !bassOn;
    if (bassFilter) bassFilter.gain.value = bassOn ? 10 : 0;
    const btn = document.getElementById('bassBtn');
    btn.textContent = bassOn ? '🎵 Bass Boost: ON' : '🎵 Bass Boost: OFF';
  }}

  function toggleMute() {{
    vid.muted = !vid.muted;
    document.getElementById('muteBtn').textContent = vid.muted ? '🔇' : '🔊';
  }}

  function skipBy(sec) {{
    vid.currentTime = Math.max(0, Math.min(vid.duration || 999999, vid.currentTime + sec));
  }}

  function setSpeed(s) {{ vid.playbackRate = parseFloat(s); }}
  function switchQuality(url) {{ if (url) window.location.href = url; }}

  function toggleZoom() {{
    zoomIdx = (zoomIdx + 1) % zoomModes.length;
    vid.style.objectFit = zoomModes[zoomIdx];
    document.getElementById('zoomBtn').textContent = zoomLabels[zoomIdx];
  }}

  function toggleLights() {{
    document.body.classList.toggle('lights-off');
    const isOff = document.body.classList.contains('lights-off');
    document.getElementById('lightBtn').textContent = isOff ? '☀️ Lights On' : '💡 Lights Off';
  }}

  // A-B Scene Loop
  let loopState = 0, pointA = 0, pointB = 0;
  function toggleLoopAB() {{
    const btn = document.getElementById('loopBtn');
    if (loopState === 0) {{
      pointA = vid.currentTime;
      loopState = 1;
      btn.textContent = `🔁 A (${{Math.floor(pointA)}}s) -> Set B`;
    }} else if (loopState === 1) {{
      pointB = Math.max(pointA + 2, vid.currentTime);
      loopState = 2;
      btn.textContent = `🔁 Loop ON (${{Math.floor(pointA)}}s-${{Math.floor(pointB)}}s)`;
    }} else {{
      loopState = 0;
      btn.textContent = '🔁 A-B Loop: OFF';
    }}
  }}
  vid.addEventListener('timeupdate', () => {{
    if (loopState === 2 && vid.currentTime >= pointB) {{
      vid.currentTime = pointA;
    }}
  }});

  // Sleep Timer
  let sleepTimerId = null;
  function setSleepTimer(mins) {{
    if (sleepTimerId) clearTimeout(sleepTimerId);
    const m = parseInt(mins);
    const badge = document.getElementById('statusBadge');
    if (m > 0) {{
      badge.textContent = `⏲️ Sleep in ${{m}}m`;
      sleepTimerId = setTimeout(() => {{
        vid.pause();
        badge.textContent = '😴 Paused by Sleep Timer';
      }}, m * 60000);
    }} else {{
      badge.textContent = '';
    }}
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
      a.download = 'Tushar3DCinema_Snapshot.png';
      a.href = canvas.toDataURL('image/png');
      a.click();
    }} catch (e) {{ alert('Play video first to capture snapshot!'); }}
  }}

  function applyPreset(type, btn) {{
    document.querySelectorAll('.filter-chip').forEach(c => c.classList.remove('active'));
    btn.classList.add('active');
    if (type === 'none') baseFilter = '';
    else if (type === 'imax') baseFilter = 'contrast(1.16) saturate(1.38)';
    else if (type === 'cinema') baseFilter = 'sepia(0.22) saturate(1.35) hue-rotate(-10deg)';
    else if (type === 'cyber') baseFilter = 'saturate(1.7) hue-rotate(25deg) contrast(1.18)';
    else if (type === 'warm') baseFilter = 'sepia(0.35) saturate(1.4) brightness(1.04)';
    else if (type === 'noir') baseFilter = 'grayscale(1) contrast(1.35)';
    updateCustomFilter();
  }}

  function updateCustomFilter() {{
    const b = document.getElementById('brightRange').value;
    const c = document.getElementById('contRange').value;
    const s = document.getElementById('satRange').value;
    document.getElementById('bVal').textContent = b + '%';
    document.getElementById('cVal').textContent = c + '%';
    document.getElementById('sVal').textContent = s + '%';
    vid.style.filter = `brightness(${{b}}%) contrast(${{c}}%) saturate(${{s}}%) ${{baseFilter}}`.trim();
  }}

  // 3D Tilt Interactive Effect
  function toggle3DTilt() {{
    tiltEnabled = !tiltEnabled;
    document.getElementById('tiltBtn').textContent = tiltEnabled ? '🧊 3D Tilt: ON' : '🧊 3D Tilt: OFF';
    if (!tiltEnabled) frame.style.transform = 'rotateX(0deg) rotateY(0deg)';
  }}

  document.getElementById('stage3d').addEventListener('touchmove', (e) => {{
    if (!tiltEnabled || !e.touches[0]) return;
    const rect = frame.getBoundingClientRect();
    const x = (e.touches[0].clientX - rect.left) / rect.width - 0.5;
    const y = (e.touches[0].clientY - rect.top) / rect.height - 0.5;
    frame.style.transform = `rotateY(${{x * 8}}deg) rotateX(${{-y * 8}}deg)`;
  }});
  document.getElementById('stage3d').addEventListener('touchend', () => {{
    frame.style.transform = 'rotateX(0deg) rotateY(0deg)';
  }});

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

  // Double-Tap Left & Right Skip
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
<style>body{{background:#05040D;color:#fff;font-family:sans-serif;text-align:center;margin:0;padding:14px;}}
video{{width:100%;max-width:900px;margin-top:12px;border-radius:14px;border:2px solid #00F5D4;}}</style>
</head><body>
<h3>📺 {name} • Tushar Rathva 3D Live TV</h3>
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
    print(f"🌐 3D Holographic Cinema Studio running on port {Config.PORT}")
