import csv
import os
import re
import smtplib
from datetime import datetime, timezone, timedelta
from email.message import EmailMessage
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
    gold_res = requests.get("https://gold-api.com", headers=HEADERS, timeout=15)
    gold_res.raise_for_status()
    spot_oz_usd = float(gold_res.json()["price"])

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


def get_previous_record():
    """Reads the last recorded row from gold_history.csv for day-over-day comparison."""
    if not os.path.isfile(CSV_FILE):
        return None
    with open(CSV_FILE, mode="r", encoding="utf-8") as f:
        rows = list(csv.reader(f))
        if len(rows) > 1:
            return rows[-1]
    return None


def format_diff(current, previous_str, prefix="", decimals=2):
    """Formats the +/- difference against the previous day's value."""
    if current is None or not previous_str:
        return ""
    try:
        diff = current - float(previous_str)
        sign = "+" if diff >= 0 else "-"
        return f" ({sign}{prefix}{abs(diff):,.{decimals}f} vs prior)"
    except ValueError:
        return ""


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


def send_gmail_alert(subject, body):
    """Sends an email via Gmail SMTP using an App Password."""
    sender = os.getenv("GMAIL_ADDRESS")
    app_password = os.getenv("GMAIL_APP_PASSWORD")
    recipient = os.getenv("RECIPIENT_EMAIL") or sender

    if not sender or not app_password:
        print("Gmail secrets not configured; skipping email alert.")
        return

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = recipient
    msg.set_content(body)

    with smtplib.SMTP_SSL("https://gmail.com", 465) as smtp:
        smtp.login(sender, app_password)
        smtp.send_message(msg)
    print(f"Gmail alert sent to {recipient}.")


def main():
    now_npt = datetime.now(NPT)
    date_str = now_npt.strftime("%Y-%m-%d")
    timestamp_str = now_npt.strftime("%Y-%m-%d %H:%M")

    prev = get_previous_record()
    spot_oz_usd, spot_tola_usd, usd_to_npr, spot_tola_npr = get_us_spot_and_fx()
    nepal_tola_npr = get_fenegosida_rate()

    oz_diff = format_diff(spot_oz_usd, prev[1] if prev else "", "$", 2)
    tola_usd_diff = format_diff(spot_tola_usd, prev[2] if prev else "", "$", 2)
    nepal_diff = format_diff(nepal_tola_npr, prev[5] if prev else "", "NPR ", 0)

    nepal_display = (
        f"NPR {nepal_tola_npr:,.0f}{nepal_diff}" if nepal_tola_npr else "Unavailable"
    )

    subject = (
        f"Gold Rate ({date_str}): "
        f"{f'NPR {nepal_tola_npr:,.0f}/tola' if nepal_tola_npr else f'${spot_oz_usd:,.2f}/oz'}"
    )

    body = (
        f"Daily Gold Price Update — {timestamp_str} NPT\n"
        f"{'-' * 45}\n"
        f"• US Spot (oz):          ${spot_oz_usd:,.2f}{oz_diff}\n"
        f"• US Spot (tola):        ${spot_tola_usd:,.2f}{tola_usd_diff}\n"
        f"• USD/NPR Exchange Rate: {usd_to_npr:.2f}\n"
        f"• Raw US Spot (NPR):     NPR {spot_tola_npr:,.0f} / tola\n"
        f"• Nepal Official (24K):  {nepal_display} / tola\n"
    )

    print(body)
    append_to_csv([timestamp_str, spot_oz_usd, spot_tola_usd, usd_to_npr, spot_tola_npr, nepal_tola_npr or ""])
    send_gmail_alert(subject, body)


if __name__ == "__main__":
    main()
