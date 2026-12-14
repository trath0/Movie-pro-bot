import os

class Config:
    API_ID = int(os.environ.get("API_ID", "25935455"))
    API_HASH = os.environ.get("API_HASH", "47cb45d81d6e23bfc68671ea78cc6f9c")
    BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
    ADMIN_ID = int(os.environ.get("ADMIN_ID", "1278626587"))

    # Channels
    FORCE_CHANNEL = os.environ.get("FORCE_CHANNEL", "") # Without @
    DB_CHANNEL_ID = int(os.environ.get("DB_CHANNEL_ID", "0"))

    # Monetization & Shortener
    SHORTENER_API = os.environ.get("SHORTENER_API", "")
    SHORTENER_DOMAIN = os.environ.get("SHORTENER_DOMAIN", "arolinks.com")
    VERIFY_HOURS = int(os.environ.get("VERIFY_HOURS", "12"))

    # Auto-Delete & Payment
    AUTO_DELETE_SECONDS = int(os.environ.get("AUTO_DELETE_SECONDS", "600"))
    UPI_ID = os.environ.get("UPI_ID", "yourupi@oksbi")
    SUPPORT_USER = os.environ.get("SUPPORT_USER", "tushueditzx")
