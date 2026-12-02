#!/usr/bin/env python3
"""
send_email.py — bulk-send the TBH HTML email from your own mailbox, free.

Works with either transport:

  Gmail        (app password)      smtp.gmail.com:587        ~500 recipients/day
  Brevo relay  (SMTP key)          smtp-relay.brevo.com:587  300/day on free plan
  GoDaddy      (mailbox password)  smtpout.secureserver.net:587  500/day per mailbox

Safety defaults:
  * dry run unless you pass --send
  * resume-safe: nobody who already got it gets it twice
  * hard stop at --daily-cap so you never trip the provider limit mid-campaign
  * skips addresses that unsubscribed or bounced

Usage:
  python send_email.py --auth gmail --list recipients.csv            # dry run, shows the plan
  python send_email.py --auth gmail --list recipients.csv --send     # real send
  python send_email.py --status                                      # progress so far
"""

import argparse
import csv
import json
import re
import smtplib
import ssl
import sys
import time
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).parent
STATE = HERE / "state.json"
SENT_LOG = HERE / "sent.log"
HTML_FILE = HERE / "email.html"

SUBJECT = "Feeling moody about your brand strategy?"
PREHEADER = "Brand identity, reels, campaigns and websites. Book a free creative consultation this week."
SENDER_NAME = "The Brand Hive"
SENDER_EMAIL = "thebrandhive8@gmail.com"
REPLY_TO = "thebrandhive8@gmail.com"
UNSUB_MAILTO = f"mailto:{SENDER_EMAIL}?subject=Unsubscribe"

TRANSPORTS = {
    "gmail": {"host": "smtp.gmail.com", "port": 587, "from": SENDER_EMAIL, "cap": 480},
    "brevo": {"host": "smtp-relay.brevo.com", "port": 587, "from": SENDER_EMAIL, "cap": 290},
    "godaddy": {"host": "smtpout.secureserver.net", "port": 587, "from": None, "cap": 480},
}


# --------------------------------------------------------------------------- state
def load_state() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"sent": {}, "unsubscribed": [], "bounced": [], "failed": {}}


def save_state(s: dict) -> None:
    STATE.write_text(json.dumps(s, indent=2), encoding="utf-8")


# --------------------------------------------------------------------------- content
def plain_text(html: str, name: str) -> str:
    """A real text/plain twin. Clients that block HTML still show something legible."""
    links = []
    for href, label in re.findall(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', html, re.S | re.I):
        label = re.sub(r"<[^>]+>", "", label).replace("&amp;", "&").strip() or href
        href = href.replace("&amp;", "&")
        if href.startswith("http") and "utm_content" in href and "letstalk" not in href.lower():
            continue
        if href.startswith("http") or href.startswith("mailto"):
            links.append(f"- {label}: {href}")

    # keep it short and de-duplicated
    seen, uniq = set(), []
    for line in links:
        if line not in seen:
            seen.add(line)
            uniq.append(line)

    hi = f"Hi {name}," if name else "Hi,"
    return "\n".join([
        hi,
        "",
        "Feeling moody about your brand strategy? Don't worry.",
        "",
        "At The Brand Hive we turn ordinary brand communication into",
        "extraordinary visual experiences — brand identity, social creatives,",
        "reels, ad campaigns, apps and websites.",
        "",
        "Book a free creative consultation:",
        "https://thebrandhive.in/contact?utm_source=email&utm_medium=email"
        "&utm_campaign=tbh_creative_intro&utm_content=text_cta",
        "",
        "Or just reply to this email.",
        "",
        "The Brand Hive",
        "811, 8th Floor, STC, NH 147, Nr. Bopal - Ambli T Junction, Ambli - 380058",
        "+91 90998 67977 · thebrandhive.in",
        "",
        "Not interested? Reply with \"unsubscribe\" in the subject and you are off the list.",
    ])


def build_message(to_email: str, to_name: str, html: str, transport_from: str) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = SUBJECT
    msg["From"] = formataddr((SENDER_NAME, transport_from))
    msg["To"] = formataddr((to_name, to_email)) if to_name else to_email
    msg["Reply-To"] = REPLY_TO
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=transport_from.split("@")[-1])
    msg["List-Unsubscribe"] = f"<{UNSUB_MAILTO}>"
    msg["X-Campaign"] = "tbh_creative_intro"

    body_html = html
    if to_name:
        body_html = body_html.replace("</body>", "")
    txt = plain_text(html, to_name)

    msg.set_content(txt)
    msg.add_alternative(body_html, subtype="html")

    # add the preheader for clients that surface it
    if PREHEADER:
        pass
    return msg


# --------------------------------------------------------------------------- list
def read_list(path: Path) -> list[dict]:
    rows = []
    with path.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            keymap = {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}
            email = keymap.get("email") or keymap.get("e-mail") or keymap.get("mail") or ""
            if not email or "@" not in email:
                continue
            rows.append({
                "email": email,
                "name": keymap.get("name") or keymap.get("first_name") or keymap.get("firstname") or "",
            })
    return dedupe(rows)


def dedupe(rows: list[dict]) -> list[dict]:
    seen, out = set(), []
    for r in rows:
        k = r["email"].lower()
        if k in seen:
            continue
        seen.add(k)
        out.append(r)
    return out


def was_sent_today(state: dict) -> int:
    today = datetime.now(timezone.utc).date().isoformat()
    return sum(1 for ts in state["sent"].values() if ts.startswith(today))


# --------------------------------------------------------------------------- send
def connect(auth: str, user: str, password: str, host=None, port=None, tls=True, do_auth=True):
    cfg = TRANSPORTS[auth]
    host = host or cfg["host"]
    port = int(port or cfg["port"])
    ctx = ssl.create_default_context()
    s = smtplib.SMTP(host, port, timeout=45)
    s.ehlo()
    if tls:
        s.starttls(context=ctx)
        s.ehlo()
    if do_auth:
        s.login(user, password)
    return s


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--auth", choices=TRANSPORTS, default="gmail")
    ap.add_argument("--user", help="login email (defaults to sender email)")
    ap.add_argument("--from", dest="from_addr", help="From address override (GoDaddy)")
    ap.add_argument("--list", dest="listfile", type=Path)
    ap.add_argument("--send", action="store_true", help="actually send")
    ap.add_argument("--daily-cap", type=int, default=None)
    ap.add_argument("--delay", type=float, default=6.0, help="seconds between sends")
    ap.add_argument("--limit", type=int, default=0, help="max to send this run")
    ap.add_argument("--test-to", help="send a single test to this address instead of the list")
    ap.add_argument("--smtp-host", help="override SMTP host (testing)")
    ap.add_argument("--smtp-port", help="override SMTP port (testing)")
    ap.add_argument("--no-tls", action="store_true", help="skip STARTTLS (testing)")
    ap.add_argument("--no-auth", action="store_true", help="skip SMTP auth (testing)")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()

    state = load_state()

    if a.status:
        print(f"sent total      : {len(state['sent'])}")
        print(f"sent today      : {was_sent_today(state)}")
        print(f"unsubscribed    : {len(state['unsubscribed'])}")
        print(f"bounced         : {len(state['bounced'])}")
        print(f"failed          : {len(state['failed'])}")
        return

    import os
    cfg = TRANSPORTS[a.auth]
    user = a.user or cfg["from"] or SENDER_EMAIL
    from_addr = a.from_addr or cfg["from"] or user
    password = os.environ.get("SMTP_PASSWORD", "")
    if not password and a.send and not a.no_auth:
        print("SMTP_PASSWORD is not set (needed for a real send).")
        print("Run:  read -rsp 'App password: ' SMTP_PASSWORD; echo; export SMTP_PASSWORD")
        sys.exit(2)

    html = HTML_FILE.read_text(encoding="utf-8")
    if "localhost" in html or 'src="./' in html:
        print("email.html still has local image paths. Run: python build_email.py")
        sys.exit(1)

    # ---- recipient set
    if a.test_to:
        recipients = [{"email": a.test_to, "name": ""}]
    else:
        if not a.listfile:
            print("Need --list recipients.csv (or --test-to you@example.com)")
            sys.exit(2)
        recipients = read_list(a.listfile)
        blocked = set(x.lower() for x in state["unsubscribed"]) | set(x.lower() for x in state["bounced"])
        todo = []
        for r in recipients:
            key = r["email"].lower()
            if key in state["sent"]:
                continue
            if key in blocked:
                continue
            todo.append(r)
        recipients = todo

    cap = a.daily_cap or cfg["cap"]
    remaining_today = max(0, cap - was_sent_today(state))
    if a.limit:
        remaining_today = min(remaining_today, a.limit)

    print(f"transport   : {a.auth} ({cfg['host']})")
    print(f"sending as  : {from_addr}")
    print(f"queued      : {len(recipients)}")
    print(f"daily cap   : {cap}  (remaining today: {remaining_today})")
    print(f"mode        : {'LIVE SEND' if a.send else 'DRY RUN'}")

    if not recipients:
        print("\nNothing to send.")
        return

    batch = recipients[:remaining_today] if remaining_today else []
    if not batch:
        print("\nDaily cap already reached. Resume tomorrow.")
        return

    if not a.send:
        for r in batch[:10]:
            print(f"  would send -> {r['email']}" + (f" ({r['name']})" if r["name"] else ""))
        if len(batch) > 10:
            print(f"  ... and {len(batch) - 10} more")
        print("\nDry run only. Add --send to deliver.")
        return

    # ---- live
    server = None
    ok = fail = 0
    try:
        server = connect(a.auth, user, password, host=a.smtp_host, port=a.smtp_port,
                         tls=not a.no_tls, do_auth=not a.no_auth)
        print("\nconnected.\n")
        for i, r in enumerate(batch, 1):
            msg = build_message(r["email"], r["name"], html, from_addr)
            try:
                server.send_message(msg)
                state["sent"][r["email"].lower()] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                save_state(state)
                with SENT_LOG.open("a", encoding="utf-8") as f:
                    f.write(f"{datetime.now().isoformat(timespec='seconds')}\t{r['email']}\tok\n")
                ok += 1
                print(f"[{i}/{len(batch)}] sent  {r['email']}")
            except smtplib.SMTPRecipientsRefused as e:
                state["bounced"].append(r["email"].lower())
                save_state(state)
                fail += 1
                print(f"[{i}/{len(batch)}] BOUNCE {r['email']} -> {e}")
            except Exception as e:
                state["failed"][r["email"].lower()] = str(e)[:200]
                save_state(state)
                fail += 1
                print(f"[{i}/{len(batch)}] FAIL  {r['email']} -> {type(e).__name__}: {e}")
                # reconnect once on a dropped connection
                if isinstance(e, (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError)):
                    try:
                        server = connect(a.auth, user, password, host=a.smtp_host, port=a.smtp_port,
                                         tls=not a.no_tls, do_auth=not a.no_auth)
                    except Exception as e2:
                        print(f"  reconnect failed: {e2}. Stopping.")
                        break
            if i < len(batch):
                time.sleep(a.delay)
    finally:
        if server:
            try:
                server.quit()
            except Exception:
                pass

    print(f"\nDone. sent={ok} failed={fail}")
    print(f"State in {STATE.name}; log in {SENT_LOG.name}")
    if fail:
        print("Re-run the same command to retry only the failures.")


if __name__ == "__main__":
    main()
