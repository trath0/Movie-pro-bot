import os
import re
import json
import time
from config import Config

DB_FILE = "database.json"

def clean_text(text: str) -> str:
    cleaned = re.sub(r"[._\-]+", " ", text.lower())
    return re.sub(r"\s+", " ", cleaned).strip()

def parse_media_metadata(title: str) -> dict:
    t = title.lower()
    season_match = re.search(r"\b(?:s|season)\s*0?(\d{1,2})\b", t)
    season = f"S{int(season_match.group(1)):02d}" if season_match else None

    ep_match = re.search(r"\b(?:e|ep|episode)\s*0?(\d{1,3})\b", t)
    episode = f"E{int(ep_match.group(1)):02d}" if ep_match else None

    quality = "HD"
    for q in ["2160p", "4k", "1080p", "720p", "480p", "360p", "hdrip", "bluray", "web-dl"]:
        if q in t:
            quality = q.upper()
            break

    langs = []
    lang_map = {
        "hindi": "Hindi", "english": "English", "tamil": "Tamil",
        "telugu": "Telugu", "malayalam": "Malayalam", "kannada": "Kannada",
        "gujarati": "Gujarati", "dual": "Dual Audio", "multi": "Multi Audio"
    }
    for key, val in lang_map.items():
        if key in t and val not in langs:
            langs.append(val)
    language = ", ".join(langs) if langs else "Hindi/Orig"

    return {
        "is_series": bool(season or episode),
        "season": season,
        "episode": episode,
        "quality": quality,
        "language": language
    }

def load_db():
    default_data = {
        "movies": [],
        "users": {},
        "vip": [],
        "settings": {
            "imdb": Config.IMDB_ENABLED,
            "watermark": Config.WATERMARK_TEXT,
            "result_mode": Config.RESULT_MODE
        }
    }
    if not os.path.exists(DB_FILE):
        return default_data
    try:
        with open(DB_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            if "settings" not in data:
                data["settings"] = default_data["settings"]
            return data
    except Exception:
        return default_data

def save_db(data):
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

def get_settings() -> dict:
    return load_db().get("settings", {})

def update_setting(key: str, value):
    db = load_db()
    db["settings"][key] = value
    save_db(db)

def add_user(user_id: int):
    db = load_db()
    if str(user_id) not in db["users"]:
        db["users"][str(user_id)] = 0
        save_db(db)

def is_verified(user_id: int) -> bool:
    db = load_db()
    if user_id == Config.ADMIN_ID or user_id in db.get("vip", []):
        return True
    expiry = db.get("users", {}).get(str(user_id), 0)
    return time.time() < expiry

def set_verified(user_id: int):
    db = load_db()
    db["users"][str(user_id)] = time.time() + (Config.VERIFY_HOURS * 3600)
    save_db(db)

def add_movie_entry(entry: dict):
    db = load_db()
    if "msg_id" in entry:
        if any(m.get("msg_id") == entry["msg_id"] for m in db["movies"]):
            return False
    meta = parse_media_metadata(entry.get("title", ""))
    entry.update(meta)
    db["movies"].append(entry)
    save_db(db)
    return True

def search_movies_db(query: str, season_filter=None, quality_filter=None, lang_filter=None):
    db = load_db()
    q_words = clean_text(query).split()
    if not q_words:
        return []
    results = []
    for idx, movie in enumerate(db["movies"]):
        title_clean = clean_text(movie["title"])
        if all(word in title_clean for word in q_words):
            if season_filter and movie.get("season") != season_filter:
                continue
            if quality_filter and quality_filter.lower() not in movie.get("quality", "").lower():
                continue
            if lang_filter and lang_filter.lower() not in movie.get("language", "").lower():
                continue
            results.append((idx, movie))
    return results
    
