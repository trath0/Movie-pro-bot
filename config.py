import os

class Config:
    API_ID = int(os.environ.get("API_ID", "25935455"))
    API_HASH = os.environ.get("API_HASH", "47cb45d81d6e23bfc68671ea78cc6f9c")
    BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
    SESSION_STRING = os.environ.get("SESSION_STRING", "")
    ADMIN_ID = int(os.environ.get("ADMIN_ID", "1278626587"))

    FORCE_CHANNEL = os.environ.get("FORCE_CHANNEL", "southhindimovie476").replace("@", "")
    FORCE_LINK = os.environ.get("FORCE_LINK", "https://t.me/southhindimovie476")
    DB_CHANNEL_ID = int(os.environ.get("DB_CHANNEL_ID", "-1003904656626"))
    _raw_log = os.environ.get("LOG_CHANNEL_ID", "0").strip()
    LOG_CHANNEL_ID = int(_raw_log) if _raw_log.lstrip("-").isdigit() else _raw_log

    SHORTENER_API = os.environ.get("SHORTENER_API", "")
    SHORTENER_DOMAIN = os.environ.get("SHORTENER_DOMAIN", "arolinks.com")
    VERIFY_HOURS = int(os.environ.get("VERIFY_HOURS", "12"))
    AUTO_DELETE_SECONDS = int(os.environ.get("AUTO_DELETE_SECONDS", "600"))

    UPI_ID = os.environ.get("UPI_ID", "tusharrathva2-14@okicici")
    UPI_NAME = os.environ.get("UPI_NAME", "Tushar Rathva")
    SUPPORT_USER = os.environ.get("SUPPORT_USER", "@Pementproof679")
    YT_CHANNEL = os.environ.get("YT_CHANNEL", "https://youtube.com/@RecapJunctionHindi")

    TMDB_API_KEY = os.environ.get("TMDB_API_KEY", "")
    PORT = int(os.environ.get("PORT", "8080"))
    _railway_domain = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "").strip()
    BASE_URL = os.environ.get("BASE_URL", "").strip() or (f"https://{_railway_domain}" if _railway_domain else "")

    WATERMARK_TEXT = os.environ.get("WATERMARK_TEXT", "📢 @southhindimovie476 • Join For More Movies")
