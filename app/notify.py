"""Staff alerts in Telegram (new booking requests, guests asking for a person)."""

import logging
import threading

import httpx

log = logging.getLogger(__name__)


def telegram_notifier(token: str, chat_id: str):
    """Returns notify(text) that posts in the background, or None when not configured."""
    if not token or not chat_id:
        return None
    url = f"https://api.telegram.org/bot{token}/sendMessage"

    def _send(text: str) -> None:
        try:
            r = httpx.post(url, json={"chat_id": chat_id, "text": text[:4000]}, timeout=10)
            if r.status_code >= 400:
                log.warning("Telegram alert failed: %s", r.status_code)
        except httpx.HTTPError as e:
            log.warning("Telegram alert failed: %s", type(e).__name__)

    def notify(text: str) -> None:
        threading.Thread(target=_send, args=(text,), daemon=True).start()

    return notify
