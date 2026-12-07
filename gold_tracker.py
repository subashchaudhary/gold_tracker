import csv
import os
import re
from datetime import datetime, timezone, timedelta
import requests
from bs4 import BeautifulSoup

NPT = timezone(timedelta(hours=5, minutes=45))
TOLA_IN_GRAMS = 11.6638
TROY_OZ_IN_GRAMS = 31.1034768
CSV_FILE = "gold_history.csv"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    )
}


def get_us_spot_and_fx():
    """Fetches global spot gold (USD/oz) and USD/NPR exchange rate."""
    # Free public gold price feed (USD per troy ounce)
    gold_res = requests.get("https://gold-api.com", headers=HEADERS, timeout=15)
    gold_res.raise_for_status()
    spot_oz_usd = float(gold_res.json()["price"])

    # Free public USD -> NPR exchange rate feed
    fx_res = requests.get("https://er-api.com", headers=HEADERS, timeout=15)
    fx_res.raise_for_status()
    usd_to_npr = float(fx_res.json()["rates"]["NPR"])

    spot_tola_usd = (spot_oz_usd / TROY_OZ_IN_GRAMS) * TOLA_IN_GRAMS
    spot_tola_npr = spot_tola_usd * usd_to_npr

    return round(spot_oz_usd, 2), round(spot_tola_usd, 2), round(usd_to_npr, 2), round(spot_tola_npr, 2)


def get_fenegosida_rate():
    """Scrapes Nepal's official Fine Gold (24K) rate per tola from FENEGOSIDA."""
    try:
        res = requests.get("https://fenegosida.org", headers=HEADERS, timeout=20)
        res.raise_for_status()
        soup = BeautifulSoup(res.text, "html.parser")
        text = soup.get_text(" ", strip=True)

        # Matches "FINE GOLD (9999) ... per 1 tola Nrs 254500" (handles commas/decimals)
        match = re.search(
            r"FINE GOLD\s*\(9999\).*?per 1 tola\s*Nrs\.?\s*([\d,]+(?:\.\d+)?)",
            text,
            re.IGNORECASE,
        )
        if match:
            return float(match.group(1).replace(",", ""))
    except Exception as exc:
        print(f"Warning: Could not parse FENEGOSIDA rate: {exc}")
    return None


def append_to_csv(row):
    """Appends today's record to gold_history.csv."""
    file_exists = os.path.isfile(CSV_FILE)
    with open(CSV_FILE, mode="a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow([
                "Date (NPT)",
                "US Spot (USD/oz)",
                "US Spot (USD/tola)",
                "USD/NPR Rate",
                "Raw US Spot (NPR/tola)",
                "FENEGOSIDA 24K (NPR/tola)",
            ])
        writer.writerow(row)


def send_telegram_alert(message):
    """Sends a Telegram message if TELEGRAM_TOKEN and TELEGRAM_CHAT_ID are set."""
    token = os.getenv("TELEGRAM_TOKEN")
    chat_id = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print("Telegram secrets not configured; skipping notification.")
        return

    url = f"https://telegram.org{token}/sendMessage"
    payload = {"chat_id": chat_id, "text": message, "parse_mode": "Markdown"}
    res = requests.post(url, json=payload, timeout=15)
    res.raise_for_status()
    print("Telegram notification sent.")


def main():
    now_npt = datetime.now(NPT).strftime("%Y-%m-%d %H:%M")
    spot_oz_usd, spot_tola_usd, usd_to_npr, spot_tola_npr = get_us_spot_and_fx()
    nepal_tola_npr = get_fenegosida_rate()

    nepal_display = f"NPR {nepal_tola_npr:,.0f}" if nepal_tola_npr else "Unavailable"

    summary = (
        f"*Daily Gold Rate Update ({now_npt} NPT)*\n\n"
        f"• *US Spot (oz):* ${spot_oz_usd:,.2f}\n"
        f"• *US Spot (tola):* ${spot_tola_usd:,.2f}\n"
        f"• *USD/NPR Rate:* {usd_to_npr:.2f}\n"
        f"• *Raw Spot (NPR/tola):* NPR {spot_tola_npr:,.0f}\n"
        f"• *Nepal Official (24K/tola):* {nepal_display}"
    )

    print(summary)
    append_to_csv([now_npt, spot_oz_usd, spot_tola_usd, usd_to_npr, spot_tola_npr, nepal_tola_npr or ""])
    send_telegram_alert(summary)


if __name__ == "__main__":
    main()
