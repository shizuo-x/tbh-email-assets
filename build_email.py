#!/usr/bin/env python3
"""
Build the TBH creative-intro HTML email into three variants:

  email.html          -> images from ASSET_BASE (this is the one you paste into an ESP)
  email.local.html    -> images from ./images/ (local preview only)
  email.noimages.html -> images stripped, alt text only (shows the blocked-image view)

Run:  python build_email.py
"""

import re
import pathlib
import sys

HERE = pathlib.Path(__file__).parent
SRC = HERE / "email.source.html"

# ----------------------------------------------------------------------------
# EDIT THESE
# ----------------------------------------------------------------------------
ASSET_BASE = "https://shizuo-x.github.io/tbh-email-assets/images"

SUBJECT = "Feeling moody about your brand strategy?"
PREHEADER = "Brand identity, reels, campaigns and websites. Book a free creative consultation this week."

SENDER_EMAIL = "thebrandhive8@gmail.com"
UNSUB_MAILTO = f"mailto:{SENDER_EMAIL}?subject=Unsubscribe%20from%20The%20Brand%20Hive%20emails"
# ----------------------------------------------------------------------------

CAMPAIGN = "tbh_creative_intro"


def load() -> str:
    html = SRC.read_text(encoding="utf-8")
    # normalise: the source has one stray absolute asset path mixed in with relative ones
    html = re.sub(r'https://thebrandhive\.in/email-assets/', "images/", html)
    return html


def with_remote_assets(html: str) -> str:
    return html.replace("images/", ASSET_BASE.rstrip("/") + "/")


def with_local_assets(html: str) -> str:
    return html


def strip_images(html: str) -> str:
    """Replace every decorative <img> with its alt text so the blocked-image view is honest."""
    def repl(m):
        tag = m.group(0)
        alt = re.search(r'alt="([^"]*)"', tag)
        alt = (alt.group(1) if alt else "").strip()
        if alt in ("", "&rarr;", "→"):
            return ""
        return f'<span style="font-size:14px;font-weight:700;color:#000;">[{alt}]</span>'

    html = re.sub(r"<img\b[^>]*>", repl, html)
    # drop CSS background images too
    html = re.sub(r"background:#000000 url\([^)]*\) no-repeat left top;background-size:600px 400px;",
                  "background:#000000;", html)
    html = re.sub(r'background="[^"]*"', "", html)
    return html


MOBILE_CSS = """
  @media only screen and (max-width:620px){
    table#card{width:100% !important;max-width:100% !important;}
    table#card > tbody > tr > td{width:100% !important;}
  }
"""


def fix_mobile(html: str) -> str:
    """The layout is a fixed 600px design. Let clients scale it down instead of clipping it."""
    html = html.replace(
        '<meta name="viewport" content="width=device-width, initial-scale=1" />',
        '<meta name="viewport" content="width=600" />',
    )
    html = html.replace("</style>", MOBILE_CSS + "</style>", 1)
    return html


def fix_unsubscribe(html: str) -> str:
    """The Gmail 'subject=Unsubscribe' mailto is a 200s dead-end on a React site; make it a real mailto."""
    html = html.replace(
        f'mailto:{SENDER_EMAIL}?subject=Unsubscribe',
        UNSUB_MAILTO,
    )
    return html


def assert_absolute(html: str, name: str) -> None:
    bad = []
    for attr in re.findall(r'(?:src|href)="([^"]+)"', html):
        a = attr.replace("&amp;", "&")
        if a.startswith(("http://", "https://", "mailto:", "#", "{{", "*|", "$[", "tel:")):
            continue
        bad.append(attr)
    for css in re.findall(r"url\(([^)]+)\)", html):
        css = css.strip("'\"")
        if css.startswith(("http://", "https://", "data:")):
            continue
        bad.append(f"css url({css})")
    if bad:
        print(f"  FAIL {name}: non-absolute references -> {sorted(set(bad))[:6]}")
        sys.exit(1)
    print(f"  ok   {name}: all links absolute")


def main() -> None:
    base = fix_mobile(fix_unsubscribe(load()))

    remote = with_remote_assets(base)
    local = with_local_assets(base)
    blocked = strip_images(with_remote_assets(base))

    (HERE / "email.html").write_text(remote, encoding="utf-8")
    (HERE / "email.local.html").write_text(local, encoding="utf-8")
    (HERE / "email.noimages.html").write_text(blocked, encoding="utf-8")

    print("Built:")
    assert_absolute(remote, "email.html")
    assert_absolute(blocked, "email.noimages.html")

    n_links = len(set(re.findall(r'href="(https://[^"]+)"', remote)))
    print(f"  {n_links} unique campaign links")
    print(f"  ASSET_BASE = {ASSET_BASE}")


if __name__ == "__main__":
    main()
