"""WhatsApp Cloud API: webhook verification, payload parsing and sending replies."""

import hashlib
import hmac
import logging
from dataclasses import dataclass

import httpx

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class IncomingMessage:
    id: str
    sender: str          # guest's phone number (wa_id)
    name: str
    text: str            # empty for media we don't handle
    kind: str


def valid_signature(app_secret: str, body: bytes, header: str | None) -> bool:
    """Checks X-Hub-Signature-256 so only Meta can post to the webhook."""
    if not app_secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), header.removeprefix("sha256=").encode())


def parse_messages(payload: dict) -> list[IncomingMessage]:
    """Extracts guest messages; status updates (sent/delivered/read) are ignored."""
    out = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            names = {c.get("wa_id"): (c.get("profile") or {}).get("name", "")
                     for c in value.get("contacts") or []}
            for m in value.get("messages") or []:
                kind = m.get("type", "")
                if kind == "text":
                    text = (m.get("text") or {}).get("body", "")
                elif kind == "button":
                    text = (m.get("button") or {}).get("text", "")
                elif kind == "interactive":
                    inter = m.get("interactive") or {}
                    text = ((inter.get("button_reply") or inter.get("list_reply") or {})
                            .get("title", ""))
                else:
                    text = ""
                if m.get("id") and m.get("from"):
                    out.append(IncomingMessage(m["id"], m["from"], names.get(m["from"], ""),
                                               text, kind))
    return out


class WhatsAppClient:
    def __init__(self, token: str, phone_number_id: str, api_version: str = "v23.0",
                 http: httpx.Client | None = None):
        self.url = f"https://graph.facebook.com/{api_version}/{phone_number_id}/messages"
        self.token = token
        self.http = http or httpx.Client(timeout=15)

    def send_text(self, to: str, text: str) -> bool:
        payload = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to,
                   "type": "text", "text": {"preview_url": False, "body": text[:4096]}}
        try:
            r = self.http.post(self.url, json=payload,
                               headers={"Authorization": f"Bearer {self.token}"})
        except httpx.HTTPError as e:
            log.error("WhatsApp send failed: %s", e)
            return False
        if r.status_code >= 400:
            log.error("WhatsApp send failed: %s %s", r.status_code, r.text[:300])
            return False
        return True

    def mark_read(self, message_id: str) -> None:
        try:
            self.http.post(self.url, json={"messaging_product": "whatsapp", "status": "read",
                                           "message_id": message_id},
                           headers={"Authorization": f"Bearer {self.token}"})
        except httpx.HTTPError:
            pass
