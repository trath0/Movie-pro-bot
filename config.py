import os

class Config:
    API_ID = int(os.environ.get("API_ID", "25935455"))
    API_HASH = os.environ.get("API_HASH", "47cb45d81d6e23bfc68671ea78cc6f9c")
    BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
    SESSION_STRING = os.environ.get("SESSION_STRING", "")
    ADMIN_ID = int(os.environ.get("ADMIN_ID", "1278626587"))

    # Channels
    FORCE_CHANNEL = os.environ.get("FORCE_CHANNEL", "southhindimovie476")
    FORCE_LINK = os.environ.get("FORCE_LINK", "https://t.me/southhindimovie476")
    DB_CHANNEL_ID = int(os.environ.get("DB_CHANNEL_ID", "0"))

    # Monetization & Shortener
    SHORTENER_API = os.environ.get("SHORTENER_API", "")
    SHORTENER_DOMAIN = os.environ.get("SHORTENER_DOMAIN", "arolinks.com")
    VERIFY_HOURS = int(os.environ.get("VERIFY_HOURS", "12"))

    # Auto-Delete & UPI Payment
    AUTO_DELETE_SECONDS = int(os.environ.get("AUTO_DELETE_SECONDS", "600"))
    UPI_ID = os.environ.get("UPI_ID", "tusharrathva2-14@okicici")
    UPI_NAME = os.environ.get("UPI_NAME", "Tushar Rathva")
    SUPPORT_USER = os.environ.get("SUPPORT_USER", "")

    # Custom Watermark & Result Mode
    WATERMARK_TEXT = os.environ.get("WATERMARK_TEXT", "📢 @southhindimovie476 • Join For More Movies")
    IMDB_ENABLED = os.environ.get("IMDB_ENABLED", "True").lower() == "true"
    RESULT_MODE = os.environ.get("RESULT_MODE", "button") # "button" or "text"
