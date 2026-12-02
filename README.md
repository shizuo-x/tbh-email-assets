# TBH Email — bulk send, zero cost

This folder sends your HTML email design to your own list from your own mailbox.
No subscription. No per-email fee.

## The 30-second version

```bash
# 1. one-time: app password (see below), then
read -rsp 'App password: ' SMTP_PASSWORD; echo; export SMTP_PASSWORD

# 2. put your list in recipients.csv  (columns: email,name)

# 3. dry run — shows exactly who would get it
python send_email.py --auth gmail --list recipients.csv

# 4. send
python send_email.py --auth gmail --list recipients.csv --send

# 5. tomorrow, repeat step 4 — it resumes, nobody is emailed twice
python send_email.py --status
```

## Files

| File | What it is |
|---|---|
| `email.html` | **The one you send.** Images hosted, all links absolute. |
| `email.local.html` | Same email with local images — for previewing offline. |
| `email.noimages.html` | Images stripped, alt text only — the blocked-image view. |
| `preview-panel.html` | Both previews side by side, desktop + mobile. |
| `build_email.py` | Rebuilds the three variants. Edit links/ASSET_BASE here. |
| `send_email.py` | The sender. Dry-run by default, resume-safe, capped. |
| `email.source.html` | The untouched original design (do not edit). |
| `images/` | 17 images, 330 KB total. Already hosted on GitHub Pages. |

## Image hosting (already done)

Images live in the public repo `shizuo-x/tbh-email-assets`:

- `https://shizuo-x.github.io/tbh-email-assets/images/...` ← what `email.html` uses
- `https://cdn.jsdelivr.net/gh/shizuo-x/tbh-email-assets@main/images/...` ← CDN mirror

To change images: replace the file in `images/`, commit, push. Both URLs pick it up.

## Which sender to use

| Option | Daily limit | Cost | Use when |
|---|---|---|---|
| **Gmail app password** | ~500 recipients | free | list under ~500/day, replies read from Gmail |
| **GoDaddy `smtpout`** | 500/mailbox | free (you already pay) | you want mail from `@thebrandhive.in` |
| **Brevo free** | 300/day | free | list over 500, need a template editor + stats |

```bash
--auth gmail     # smtp.gmail.com:587
--auth godaddy   # smtpout.secureserver.net:587  (add --from you@thebrandhive.in)
--auth brevo     # smtp-relay.brevo.com:587
```

## Gmail app password (2 minutes)

1. Google Account → Security → turn on **2-Step Verification**
2. Security → **App passwords** → create one named "TBH campaign"
3. Paste the 16 characters when prompted. Never paste it in chat.

## What the sender does for you

- **Dry run by default.** Nothing sends until you add `--send`.
- **Resume-safe.** `state.json` tracks who got it. Re-running sends only to the rest.
- **Daily cap.** Stops at 480 (Gmail) or 290 (Brevo) so you never hit the provider wall mid-campaign.
- **Dedupe + validation.** Duplicate and malformed addresses are dropped.
- **Per-recipient `` `To` ``** — nobody sees a BCC list.
- **`List-Unsubscribe` header** + footer link + plain-text opt-out line.
- **Text/plain twin** so non-HTML clients still show something legible.
- **Unique `Message-ID`** per send so Gmail doesn't thread your campaign as one conversation.
- **Bounce handling.** Refused addresses go to `state.json` → `bounced` and are never retried.

## Setup to do once

### 1. Switch the images to Brevo's host (recommended)

GitHub Pages works, but your first send to a cold list lands in spam more often when
images sit on a `github.io` domain. Brevo hosts campaign images for free.

1. Sign up free at brevo.com
2. Upload `images/` to Brevo → Campaigns → image library
3. Set `ASSET_BASE` in `build_email.py` to Brevo's URL
4. `python build_email.py`

### 2. Fix the domain, or don't send from it

Right now, checked live on 2 Dec 2026:

```
SPF    v=spf1 include:secureserver.net -all     ← hard fail for anyone else
DKIM   no record on any selector                ← NOT SIGNED AT ALL
DMARC  v=DMARC1; p=reject                       ← reject unauthenticated mail
```

`p=reject` with no DKIM means mail sent as `@thebrandhive.in` from a tool that
isn't GoDaddy's own server gets **rejected outright** by Gmail and Outlook.

That's why the default sender is `thebrandhive8@gmail.com`. If you want the
branded address, in GoDaddy DNS:

1. Add the DKIM records your provider gives you (`s1._domainkey` / `s2._domainkey` TXT)
2. Add the sender to SPF: `v=spf1 include:secureserver.net include:_spf.google.com ~all`
3. Keep DMARC `p=none` while testing, tighten to `quarantine` once DKIM passes

### 3. Warm the mailbox before a big send

A freshly used mailbox blasting 400 emails on day one gets throttled. Send 30, then 60,
then 120 on consecutive days. The `--limit` flag does this:
`--limit 30`, `--limit 60`, `--limit 120`.

## Rules that keep you out of spam

- **Only email people who gave you their address.** Purchased or scraped lists will
  get the Gmail account suspended and the domain blacklisted. Brevo bans it explicitly too.
- **Keep bounces under 2%.** `--status` shows the count.
- **No open/click tracking.** Gmail and Outlook punish tracking pixels and it wrecks
  deliverability for a first send. Replies are the signal that matters.
- **Test to yourself first** in Gmail, Outlook and on a phone:
  `--test-to you@gmail.com --send`

## Known limits of this design

Two things in the design hurt it as a *bulk* email, worth fixing before a large send:

1. **Two headings are images** — "DON'T WORRY" and "Our Creative Services". With images
   blocked (~40% of first opens), those vanish. The hero headline survives because the
   important words are live text.
2. **The layout is a fixed 600px design** with no mobile reflow — it scales down on phones
   rather than re-flowing into one column. Legible, but a proper mobile version would
   roughly double phone click-through.

Neither blocks sending. Both are fixable in `email.source.html` when you want.

## Changing the copy or links

Edit `email.source.html`, then rebuild:

```bash
python build_email.py
```

The build fails loudly if any `href` or `src` is not absolute — that's the check that
stops a broken image or dead button reaching a real inbox.
