class Script:
    START_TXT = """👋 **Welcome {mention}!**

Main **MovieFilterPro v3.0** hoon — aapka all-in-one **Movies, Web Series, Live TV & OTT Release** assistant!

✨ **Kya-Kya Kar Sakte Hain:**
• Kisi bhi Movie ya Series ka naam bhejein
• `/upcoming` — Poore 1 Mahine ke OTT & Theatre Releases
• `/tv` — Live TV Channels & Sports Streams
• `/trending` • `/latest` • `/watchlist` • `/refer`

👇 Niche buttons ya seedha movie ka naam likhein:"""

    HELP_TXT = """📖 **Bot Kaise Use Karein?**

1️⃣ **Search:** Bas movie ya series ka naam type karein (e.g., `Pushpa 2`, `Mirzapur S03`).
2️⃣ **Filter:** Web series mein Season (`S01`) aur Quality (`720p/1080p`) buttons chunein, ya **Send All Episodes** dabayein.
3️⃣ **Verification:** Free users ko har {verify_hours} ghante mein 1-step verify karna hoga.
4️⃣ **VIP Membership:** Bina kisi ad/link ke direct files, batch download & Live TV ke liye `/vip` lein!

💬 Support: {support}"""

    ABOUT_TXT = """ℹ️ **About MovieFilterPro v3.0**

• **Official Channel:** {channel}
• **Auto-Delete Timer:** {auto_del} Minutes
• **Support:** {support}
• **Engine:** Pyrogram + Built-in Web Streamer ⚡"""

    MAINTENANCE_TXT = """🛠️ **Bot Maintenance Mode Active**

Abhi bot par naye updates aur database indexing ka kaam chal raha hai.
Kripya thodi der baad dobara try karein!

📢 Updates ke liye channel join karein: {force_link}"""

    FORCE_SUB_TXT = """⚠️ **Channel Join Karna Zaroori Hai!**

File ya feature access karne ke liye pehle niche diye gaye sabhi channels join karein, phir **Try Again** par click karein."""

    VERIFY_TXT = """🔐 **1-Step Verification Required**

Free users ko har **{verify_hours} ghante** mein ek baar verify karna hota hai.
Niche **Verify Now** par click karke chhota step complete karein, phir aapko direct access mil jayega!

💎 *Ads se bachne ke liye VIP Plan lein.*"""

    VIP_PLANS_TXT = """💎 **VIP Membership Plans**

✅ No Shortener Links / Zero Ads
✅ Instant Direct File & Web Stream Links
✅ One-Click "Send All Episodes" Batch Download
✅ Full Live TV & Priority Movie Requests

📌 **Plans:**
• **7 Days VIP:** ₹{p7}
• **30 Days VIP:** ₹{p30}
• **90 Days VIP:** ₹{p90}

👇 Plan select karein (Instant UPI QR Code milega):"""

    QR_PAY_TXT = """📲 **Scan & Pay ₹{amount} ({days} Days VIP)**

• **UPI ID:** `{upi_id}`
• **Name:** {upi_name}

Payment karne ke baad **isi chat mein Payment Screenshot bhejein** (ya {support} par bhejein). Admin verify karte hi aapka VIP activate ho jayega!"""
