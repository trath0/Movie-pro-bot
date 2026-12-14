import os
import re
import json
import time
from config import Config

DB_FILE = "database.json"

def clean_text(text: str) -> str:
    # Dots, underscores, hyphens hata kar clean words banata hai
    cleaned = re.sub(r"[._\-]+", " ", text.lower())
    return re.sub(r"\s+", " ", cleaned).strip()

def load_db():
    if not os.path.exists(DB_FILE):
        return {"movies": [], "users": {}, "vip": []}
    try:
        with open(DB_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"movies": [], "users": {}, "vip": []}

def save_db(data):
    with open(DB_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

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
    db["movies"].append(entry)
    save_db(db)
    return True

def search_movies_db(query: str):
    db = load_db()
    q_words = clean_text(query).split()
    if not q_words:
        return []
    results = []
    for idx, movie in enumerate(db["movies"]):
        title_clean = clean_text(movie["title"])
        if all(word in title_clean for word in q_words):
            results.append((idx, movie))
    return results
