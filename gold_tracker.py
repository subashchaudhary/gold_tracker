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
    """Fetches global spot gold (24K & 22K) and USD/NPR exchange rate."""
    gold_res = requests.get("https://gold-api.com", headers=HEADERS, timeout=15)
    gold_res.raise_for_status()
    spot_oz_usd = float(gold_res.json()["price"])

    fx_res = requests.get("https://er-api.com", headers=HEADERS, timeout=15)
    fx_res.raise_for_status()
    usd_to_npr = float(fx_res.json()["rates"]["NPR"])

    spot_tola_24k_usd = (spot_oz_usd / TROY_OZ_IN_GRAMS) * TOLA_IN_GRAMS
    spot_tola_22k_usd = spot_tola_24k_usd * (22 / 24)
    spot_tola_24k_npr = spot_tola_24k_usd * usd_to_npr

    return (
        round(spot_oz_usd, 2),
        round(spot_tola_24k_usd, 2),
        round(spot_tola_22k_usd, 2),
        round(usd_to_npr, 2),
        round(spot_tola_24k_npr, 2),
    )


def get_fenegosida_rates():
    """Scrapes Nepal's official 24K (Fine), 22K (Tejabi), and Silver rates per tola."""
    rates = {"24k": None, "22k": None, "silver": None}
    try:
        res = requests.get("https://fenegosida.org", headers=HEADERS, timeout=20)
        res.raise_for_status()
        soup = BeautifulSoup(res.text, "html.parser")
        text = soup.get_text(" ", strip=True)

        patterns = {
            "24k": r"FINE GOLD\s*\(9999\).*?per 1 tola\s*Nrs\.?\s*([\d,]+(?:\.\d+)?)",
            "22k": r"TEJABI GOLD.*?per 1 tola\s*Nrs\.?\s*([\d,]+(?:\.\d+)?)",
            "silver": r"SILVER.*?per 1 tola\s*Nrs\.?\s*([\d,]+(?:\.\d+)?)",
        }

        for key, pattern in patterns.items():
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                rates[key] = float(match.group(1).replace(",", ""))
    except Exception as exc:
        print(f"Warning: Could not parse FENEGOSIDA rates: {exc}")
    return rates


def get_previous_record():
    """Reads the last recorded row from gold_history.csv."""
    if not os.path.isfile(CSV_FILE):
        return None
    with open(CSV_FILE, mode="r", encoding="utf-8") as f:
        rows = list(csv.reader(f))
        if len(rows) > 1:
            return rows[-1]
    return None


def format_diff_html(current, previous_str, prefix="", decimals=2):
    """Returns color-coded HTML span and plain text for day-over-day change."""
    if current is None or not previous_str:
        return '<span style="color:#666;">—</span>', ""
    try:
        diff = current - float(previous_str)
        if abs(diff) < 1e-6:
            return '<span style="color:#666;">0</span>', " (0)"
        sign = "+" if diff > 0 else "-"
        color = "#188038" if diff > 0 else "#d93025"
        formatted = f"{sign}{prefix}{abs(diff):,.{decimals}f}"
        return f'<span style="color:{color}; font-weight:600;">{formatted}</span>', f" ({formatted})"
    except ValueError:
        return '<span style="color:#666;">—</span>', ""


def append_to_csv(row):
    """Appends today's record to gold_history.csv."""
    file_exists = os.path.isfile(CSV_FILE)
    with open(CSV_FILE, mode="a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow([
                "Date (NPT)",
                "US Spot 24K (USD/oz)",
                "US Spot 24K (USD/tola)",
                "US Spot 22K (USD/tola)",
                "USD/NPR Rate",
                "Raw US Spot 24K (NPR/tola)",
                "Nepal 24K Fine (NPR/tola)",
                "Nepal 22K Tejabi (NPR/tola)",
                "Nepal Silver (NPR/tola)",
            ])
        writer.writerow(row)


def build_html_email(timestamp_str, rows_data):
    """Builds a clean, mobile-friendly HTML table email."""
    table_rows = ""
    for label, value_str, diff_html, highlight in rows_data:
        bg = "#fafafa" if highlight else "#ffffff"
        weight = "700" if highlight else "400"
        table_rows += f"""
        <tr style="background-color:{bg}; border-bottom:1px solid #e0e0e0;">
          <td style="padding:10px 12px; font-weight:{weight}; color:#202124;">{label}</td>
          <td style="padding:10px 12px; font-weight:{weight}; color:#202124;">{value_str}</td>
          <td style="padding:10px 12px;">{diff_html}</td>
        </tr>
        """

    return f"""
    <html>
      <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif; color:#202124; margin:0; padding:16px;">
        <div style="max-width:600px; margin:auto; border:1px solid #dadce0; border-radius:8px; overflow:hidden;">
          <div style="background-color:#1a73e8; color:#ffffff; padding:16px 20px;">
            <h2 style="margin:0; font-size:18px;">Daily Gold &amp; Silver Rate Update</h2>
            <p style="margin:4px 0 0; font-size:13px; opacity:0.9;">{timestamp_str} NPT</p>
          </div>
          <table style="width:100%; border-collapse:collapse; font-size:14px; text-align:left;">
            <thead>
              <tr style="background-color:#f1f3f4; border-bottom:2px solid #dadce0;">
                <th style="padding:10px 12px; color:#5f6368;">Category</th>
                <th style="padding:10px 12px; color:#5f6368;">Today's Rate</th>
                <th style="padding:10px 12px; color:#5f6368;">Vs Prior</th>
              </tr>
            </thead>
            <tbody>
              {table_rows}
            </tbody>
          </table>
          <div style="padding:12px 20px; background-color:#f8f9fa; font-size:12px; color:#5f6368;">
            Automated update via GitHub Actions &bull; Logged to <code>gold_history.csv</code>
          </div>
        </div>
      </body>
    </html>
    """


def send_gmail_alert(subject, plain_body, html_body):
    """Sends a multipart (plain text + HTML) email via Gmail SMTP."""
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
    msg.set_content(plain_body)
    msg.add_alternative(html_body, subtype="html")

    with smtplib.SMTP_SSL("https://gmail.com", 465) as smtp:
        smtp.login(sender, app_password)
        smtp.send_message(msg)
    print(f"HTML Gmail alert sent to {recipient}.")


def main():
    now_npt = datetime.now(NPT)
    date_str = now_npt.strftime("%Y-%m-%d")
    timestamp_str = now_npt.strftime("%Y-%m-%d %H:%M")

    prev = get_previous_record()
    spot_oz_usd, spot_24k_usd, spot_22k_usd, usd_to_npr, spot_24k_npr = get_us_spot_and_fx()
    nepal = get_fenegosida_rates()

    def prev_col(idx):
        return prev[idx] if prev and len(prev) > idx else ""

    oz_html, oz_txt = format_diff_html(spot_oz_usd, prev_col(1), "$", 2)
    t24_html, t24_txt = format_diff_html(spot_24k_usd, prev_col(2), "$", 2)
    t22_html, t22_txt = format_diff_html(spot_22k_usd, prev_col(3), "$", 2)
    fx_html, fx_txt = format_diff_html(usd_to_npr, prev_col(4), "", 2)
    raw_html, raw_txt = format_diff_html(spot_24k_npr, prev_col(5), "NPR ", 0)
    n24_html, n24_txt = format_diff_html(nepal["24k"], prev_col(6), "NPR ", 0)
    n22_html, n22_txt = format_diff_html(nepal["22k"], prev_col(7), "NPR ", 0)
    sil_html, sil_txt = format_diff_html(nepal["silver"], prev_col(8), "NPR ", 0)

    n24_str = f"NPR {nepal['24k']:,.0f}" if nepal["24k"] else "Unavailable"
    n22_str = f"NPR {nepal['22k']:,.0f}" if nepal["22k"] else "Unavailable"
    sil_str = f"NPR {nepal['silver']:,.0f}" if nepal["silver"] else "Unavailable"

    rows_data = [
        ("U.S. Spot Gold (24K / oz)", f"${spot_oz_usd:,.2f}", oz_html, False),
        ("U.S. Spot Gold (24K / tola)", f"${spot_24k_usd:,.2f}", t24_html, False),
        ("U.S. Spot Gold (22K / tola)", f"${spot_22k_usd:,.2f}", t22_html, False),
        ("USD / NPR Exchange Rate", f"{usd_to_npr:.2f}", fx_html, False),
        ("Raw U.S. Spot (24K / tola)", f"NPR {spot_24k_npr:,.0f}", raw_html, False),
        ("Nepal Official 24K (Fine / tola)", n24_str, n24_html, True),
        ("Nepal Official 22K (Tejabi / tola)", n22_str, n22_html, True),
        ("Nepal Official Silver (per tola)", sil_str, sil_html, True),
    ]

    subject = (
        f"Gold Rate ({date_str}): "
        f"24K {n24_str} | 22K {n22_str}"
        if nepal["24k"]
        else f"Gold Rate ({date_str}): ${spot_oz_usd:,.2f}/oz"
    )

    plain_body = (
        f"Daily Gold & Silver Update — {timestamp_str} NPT\n"
        f"• U.S. Spot (24K/oz):     ${spot_oz_usd:,.2f}{oz_txt}\n"
        f"• U.S. Spot (24K/tola):   ${spot_24k_usd:,.2f}{t24_txt}\n"
        f"• U.S. Spot (22K/tola):   ${spot_22k_usd:,.2f}{t22_txt}\n"
        f"• USD/NPR Rate:           {usd_to_npr:.2f}{fx_txt}\n"
        f"• Raw U.S. Spot (NPR):    NPR {spot_24k_npr:,.0f}{raw_txt}\n"
        f"• Nepal 24K (Fine):       {n24_str}{n24_txt}\n"
        f"• Nepal 22K (Tejabi):     {n22_str}{n22_txt}\n"
        f"• Nepal Silver:           {sil_str}{sil_txt}\n"
    )

    html_body = build_html_email(timestamp_str, rows_data)

    print(plain_body)
    append_to_csv([
        timestamp_str,
        spot_oz_usd,
        spot_24k_usd,
        spot_22k_usd,
        usd_to_npr,
        spot_24k_npr,
        nepal["24k"] or "",
        nepal["22k"] or "",
        nepal["silver"] or "",
    ])
    send_gmail_alert(subject, plain_body, html_body)
