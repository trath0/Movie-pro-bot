import json
import os
import re
import time
import difflib
from datetime import datetime, timezone, timedelta
from config import Config

DB_FILE = "database.json"
IST = timezone(timedelta(hours=5, minutes=30))

def ist_now():
    return datetime.now(IST)

def format_ist(ts: int) -> str:
    return datetime.fromtimestamp(ts, IST).strftime("%d %B %Y | %I:%M %p IST")

TAG_CLEAN_RE = re.compile(r"(@\w+|https?://\S+|www\.\S+|\[.*?\]|\b(mkvcinemas|vegamovies|bollyflix|hdhub4u|filmyzilla|mp4moviez)\b)", re.I)

def clean_filename(raw_name: str) -> str:
    cleaned = TAG_CLEAN_RE.sub("", raw_name or "")
    cleaned = re.sub(r"[._]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or raw_name or "Untitled_Media"

class Database:
    def __init__(self):
        self.data = {
            "files": [],
            "users": {},
            "banned": [],
            "vip": {},
            "verified": {},
            "trial_used": [],
            "referrals": {},
            "redeem_keys": {},
            "watchlist": {},
            "reminders": {},
            "ratings": {},
            "search_counts": {},
            "daily_stats": {"date": ist_now().strftime("%Y-%m-%d"), "searches": 0, "new_users": 0, "verifies": 0},
            "upcoming": [],
            "live_tv": [
                {"category": "News", "name": "DD News Live", "url": "https://www.youtube.com/watch?v=9Auq9mYxFEE"},
                {"category": "News", "name": "Aaj Tak Live", "url": "https://www.youtube.com/@aajtak/live"}
            ],
            "recap_links": {},
            "db_channels": [Config.DB_CHANNEL_ID],
            "fsub_channels": [Config.FORCE_CHANNEL] if Config.FORCE_CHANNEL else [],
            "allowed_chats": [Config.DB_CHANNEL_ID, Config.LOG_CHANNEL_ID] if Config.LOG_CHANNEL_ID else [Config.DB_CHANNEL_ID],
            "shorteners": [{"domain": Config.SHORTENER_DOMAIN, "api": Config.SHORTENER_API}] if Config.SHORTENER_API else [],
            "settings": {
                "imdb": True,
                "result_mode": "dm",          # dm | group | channel | hybrid
                "result_channel": Config.FORCE_CHANNEL,
                "maintenance": False,
                "protect_content": False,
                "startup_user_notify": True,
                "first_file_free": True,
                "auto_post_channel": False,
                "web_stream": True,
                "ref_target": 5,
                "ref_reward_days": 3,
                "prices": {"7": 49, "30": 119, "90": 299},
                "watermark": Config.WATERMARK_TEXT,
                "guide_file_id": "",
                "fonts": {
                    "welcome": "normal",
                    "vip": "normal",
                    "upcoming": "normal",
                    "search": "normal",
                    "help": "normal"
                }
            }
        }
        self.load()

    def load(self):
        if os.path.exists(DB_FILE):
            try:
                with open(DB_FILE, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                    for k in self.data:
                        if k in loaded:
                            if isinstance(self.data[k], dict) and isinstance(loaded[k], dict):
                                self.data[k].update(loaded[k])
                            else:
                                self.data[k] = loaded[k]
            except Exception as e:
                print(f"DB Load Error: {e}")

    def save(self):
        try:
            with open(DB_FILE, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
        except Exception as e:
            print(f"DB Save Error: {e}")

    def bump_stat(self, key: str):
        today = ist_now().strftime("%Y-%m-%d")
        if self.data["daily_stats"].get("date") != today:
            self.data["daily_stats"] = {"date": today, "searches": 0, "new_users": 0, "verifies": 0}
        self.data["daily_stats"][key] = self.data["daily_stats"].get(key, 0) + 1

    def add_user(self, user_id: int) -> bool:
        uid = str(user_id)
        if uid not in self.data["users"]:
            self.data["users"][uid] = int(time.time())
            self.bump_stat("new_users")
            self.save()
            return True
        return False

    def add_file(self, msg_id: int, file_name: str, file_size: int, caption: str = "", chat_id: int = None) -> bool:
        cid = chat_id or Config.DB_CHANNEL_ID
        for item in self.data["files"]:
            if item["msg_id"] == msg_id and item.get("chat_id", Config.DB_CHANNEL_ID) == cid:
                return False
        raw = file_name or (caption.split("\n")[0] if caption else f"Media_{msg_id}")
        clean_name = clean_filename(raw)
        self.data["files"].append({
            "msg_id": msg_id,
            "chat_id": cid,
            "name": clean_name,
            "size": file_size or 0,
            "caption": clean_filename(caption),
            "added_at": int(time.time())
        })
        self.save()
        return True

    def search_files(self, query: str):
        q = query.lower().strip()
        self.bump_stat("searches")
        self.data["search_counts"][q] = self.data["search_counts"].get(q, 0) + 1
        words = [w for w in re.split(r"\W+", q) if len(w) > 1] or [q]
        results = []
        for item in self.data["files"]:
            haystack = f"{item['name']} {item.get('caption', '')}".lower()
            if all(w in haystack for w in words):
                results.append(item)
        return results

    def fuzzy_suggestions(self, query: str, limit: int = 4):
        q = query.lower().strip()
        names = list({item["name"] for item in self.data["files"]})
        matches = difflib.get_close_matches(q, [n.lower() for n in names], n=limit, cutoff=0.45)
        out = []
        for m in matches:
            for n in names:
                if n.lower() == m and n not in out:
                    out.append(n)
        return out

    def get_file(self, msg_id: int):
        for item in self.data["files"]:
            if item["msg_id"] == msg_id:
                return item
        return None

    def clean_duplicates(self) -> int:
        seen = set()
        unique = []
        removed = 0
        for item in self.data["files"]:
            key = (item["name"].lower(), item["size"])
            if key in seen:
                removed += 1
            else:
                seen.add(key)
                unique.append(item)
        self.data["files"] = unique
        self.save()
        return removed

    def is_vip(self, user_id: int) -> bool:
        uid = str(user_id)
        info = self.data["vip"].get(uid)
        if not info:
            return False
        exp = info["expiry"] if isinstance(info, dict) else info
        if exp > time.time():
            return True
        del self.data["vip"][uid]
        self.save()
        return False

    def add_vip(self, user_id: int, days: int, source: str = "Admin"):
        uid = str(user_id)
        now = int(time.time())
        old = self.data["vip"].get(uid)
        old_exp = (old["expiry"] if isinstance(old, dict) else old) or now
        base = old_exp if old_exp > now else now
        new_exp = base + (days * 86400)
        self.data["vip"][uid] = {
            "start": now,
            "days": days,
            "expiry": new_exp,
            "source": source,
            "reminded": False
        }
        self.save()
        return self.data["vip"][uid]

    def remove_vip(self, user_id: int):
        uid = str(user_id)
        if uid in self.data["vip"]:
            del self.data["vip"][uid]
            self.save()

    def is_verified(self, user_id: int) -> bool:
        if user_id == Config.ADMIN_ID or self.is_vip(user_id):
            return True
        uid = str(user_id)
        return self.data["verified"].get(uid, 0) > time.time()

    def set_verified(self, user_id: int):
        uid = str(user_id)
        self.data["verified"][uid] = int(time.time() + Config.VERIFY_HOURS * 3600)
        self.bump_stat("verifies")
        self.save()

db = Database()
