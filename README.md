# AI Hotel Concierge: website chat + WhatsApp bot

**Live demo and overview:** https://aarseniev.github.io/ai-hotel-chatbot/ (try the chat right in the browser)

A virtual receptionist for a hotel (or any small business that takes bookings).
Guests ask questions on the website or on WhatsApp, in their own language; the assistant
answers from the hotel's own facts, checks room availability, quotes prices, collects
booking requests and hands the conversation to a person when it should.

It runs on Claude (Anthropic API) with tools, and keeps working without AI: if no API key
is set or the API is unreachable, rule-based replies answer the FAQ and the booking form
still collects requests.

## What it does

| | |
|---|---|
| **Answers from the hotel's data** | rooms, prices, breakfast, parking, transfer, pets, cancellation, shelter; all in one editable file, `config/hotel.toml` |
| **Any language** | replies in the guest's language (tested with English, Ukrainian, German) |
| **Live availability** | `check_availability` counts rooms held by pending/confirmed requests for the exact dates and returns the total price |
| **Booking requests** | collects dates, room, guests, name and contact, reads them back, saves the request only after the guest confirms; never asks for card details |
| **Human handoff** | complaints, existing reservations, groups, "let me talk to a person": reception is alerted in Telegram and the bot goes quiet for that guest until released |
| **Website widget** | one `<script>` tag, quick-reply chips, booking form, remembers the session, mobile friendly, no framework |
| **WhatsApp** | Meta WhatsApp Cloud API webhook: verification, `X-Hub-Signature-256` check, de-duplication of Meta's retries, read receipts, replies sent in the background |
| **Reception API** | list and confirm/cancel booking requests, list handoffs, hand a guest back to the bot |
| **Safe by default** | tool inputs validated like any request (past dates, capacity, overbooking), rate limiting, honeypot on the form, guest text never changes the rules |
| **Tests** | 15 tests, Claude replaced by a scripted fake: tool loop, tool errors, handoff, API outage fallback, refusals, webhook signature, admin API |

## How the AI part works

```
guest message ─► FastAPI ─► Assistant ─► Claude (Messages API, tools)
                                │            │  check_availability / create_booking_request / handoff_to_human
                                │            ◄─ tool results from SQLite
                                └─ rules.py when no API key / API error
```

- The system prompt holds the rules and the hotel fact sheet (prompt-cached); today's date
  and the channel go in a second block so the cached part never changes.
- Tools use strict JSON schemas; each tool still validates its input and returns errors to
  the model, which then asks the guest to correct the dates or details.
- Conversation history is stored per guest (`web:<session>` / `wa:<phone>`), bounded in length.
- Model and effort are settings (`CLAUDE_MODEL`, `CLAUDE_EFFORT`); default `claude-opus-5-5`
  at `low` effort, which keeps replies fast for chat. If Claude declines a request, the API's
  server-side fallback retries it on another model.

## Run it

Python 3.11+.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # add ANTHROPIC_API_KEY for AI replies (optional)
uvicorn app.main:serve --factory --reload
```

Open http://localhost:8000: a demo hotel page with the chat button in the corner.
API docs: http://localhost:8000/docs

### Put the widget on a website

```html
<script src="https://bot.example-hotel.com/widget.js"
        data-api="https://bot.example-hotel.com" data-accent="#9a6b3f" defer></script>
```

and add the site's origin to `CORS_ORIGINS`.

### Connect WhatsApp

1. Create an app at developers.facebook.com, add the WhatsApp product, get a phone number ID
   and a permanent access token.
2. Fill the `WHATSAPP_*` variables in `.env`.
3. Webhook URL: `https://bot.example-hotel.com/webhook/whatsapp`, verify token = `WHATSAPP_VERIFY_TOKEN`,
   subscribe to `messages`.

### Reception API

```bash
curl -H "Authorization: Bearer $ADMIN_TOKEN" https://bot.example-hotel.com/admin/bookings?status=pending
curl -X POST -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" \
     -d '{"status":"confirmed"}' https://bot.example-hotel.com/admin/bookings/12/status
curl -X POST -H "Authorization: Bearer $ADMIN_TOKEN" https://bot.example-hotel.com/admin/conversations/wa:4915112345678/release
```

## Adapting it for another business

Edit `config/hotel.toml` (name, contacts, rooms or services, FAQ). A clinic, salon or
apartment rental fits by renaming rooms to services; the tools and channels stay the same.

## Tests

```bash
python -m unittest discover -s tests -t .
```

## Deploy (Linux, systemd)

```bash
sudo useradd --system --home-dir /opt/hotel-chatbot --shell /sbin/nologin hotelbot
# copy the project to /opt/hotel-chatbot, create .venv and .env, then:
sudo cp deploy/hotel-chatbot.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now hotel-chatbot
```

WhatsApp requires HTTPS: put nginx or Caddy in front.

## Tech

Python, FastAPI, Anthropic Python SDK (Claude tool use, prompt caching), SQLite, httpx,
WhatsApp Cloud API, vanilla JS widget.
