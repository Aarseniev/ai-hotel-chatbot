import hashlib
import hmac
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from datetime import date, timedelta
from pathlib import Path

from anthropic.types.beta import BetaMessage
from fastapi.testclient import TestClient

from app import rules
from app.agent import Assistant
from app.config import ROOT, Settings
from app.knowledge import load_hotel
from app.main import create_app
from app.store import Store
from app.tools import ToolContext, ToolError, check_availability, create_booking_request
from app.whatsapp import parse_messages, valid_signature

HOTEL = load_hotel(ROOT / "config" / "hotel.toml")
SOON = date.today() + timedelta(days=30)
D_IN, D_OUT = SOON.isoformat(), (SOON + timedelta(days=2)).isoformat()


def message(content, stop="end_turn"):
    return BetaMessage.model_validate({
        "id": "msg_test", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
        "content": content, "stop_reason": stop, "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 10}})


def text(t):
    return {"type": "text", "text": t}


def tool_use(name, args, id_="toolu_1"):
    return {"type": "tool_use", "id": id_, "name": name, "input": args}


class FakeClaude:
    """Stands in for anthropic.Anthropic(): returns scripted responses, records requests."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []
        self.beta = self
        self.messages = self

    def create(self, **kwargs):
        self.requests.append(json.loads(json.dumps(kwargs, default=str)))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class Base(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.ctx = ToolContext(HOTEL, self.store, "web:test", "web")


class TestRules(Base):
    def test_faq_in_several_languages(self):
        self.assertIn("parking", rules.reply(HOTEL, "Чи є паркінг біля готелю?")[0])
        self.assertIn("pets", rules.reply(HOTEL, "Kann ich meinen Hund mitbringen?")[0])
        self.assertIn("Breakfast", rules.reply(HOTEL, "Is breakfast included?")[0])

    def test_prices_and_handoff(self):
        answer, human = rules.reply(HOTEL, "How much is a room?")
        self.assertIn("Family Suite: 175 EUR", answer)
        self.assertFalse(human)
        self.assertTrue(rules.reply(HOTEL, "Can I talk to a manager please")[1])

    def test_booking_on_whatsapp_goes_to_reception(self):
        self.assertTrue(rules.reply(HOTEL, "I want to book a room", "whatsapp")[1])
        self.assertFalse(rules.reply(HOTEL, "I want to book a room", "web")[1])


class TestTools(Base):
    def test_availability_drops_after_request(self):
        before = check_availability(self.ctx, D_IN, D_OUT, 2, "loft")
        self.assertEqual(before["options"][0]["free_rooms"], 1)
        self.assertEqual(before["options"][0]["total"], 420)
        res = create_booking_request(self.ctx, "loft", D_IN, D_OUT, 2, "Anna Koval",
                                     "+380501112233")
        self.assertEqual(res["status"], "pending")
        after = check_availability(self.ctx, D_IN, D_OUT, 2, "loft")
        self.assertEqual(after["options"][0]["free_rooms"], 0)
        with self.assertRaisesRegex(ToolError, "no longer free"):
            create_booking_request(self.ctx, "loft", D_IN, D_OUT, 1, "Max Weber", "max@example.de")
        # a stay that starts on the departure day does not overlap
        later = check_availability(self.ctx, D_OUT, (SOON + timedelta(days=4)).isoformat(), 2, "loft")
        self.assertEqual(later["options"][0]["free_rooms"], 1)

    def test_validation(self):
        past = (date.today() - timedelta(days=1)).isoformat()
        with self.assertRaisesRegex(ToolError, "past"):
            check_availability(self.ctx, past, D_OUT, 2, "any")
        with self.assertRaisesRegex(ToolError, "YYYY-MM-DD"):
            check_availability(self.ctx, "next friday", D_OUT, 2, "any")
        with self.assertRaisesRegex(ToolError, "sleeps up to 2"):
            create_booking_request(self.ctx, "standard", D_IN, D_OUT, 3, "Anna", "+380501112233")
        with self.assertRaisesRegex(ToolError, "phone number or email"):
            create_booking_request(self.ctx, "standard", D_IN, D_OUT, 2, "Anna", "call me")


class TestAssistant(Base):
    def test_tool_loop_and_history(self):
        fake = FakeClaude(
            message([text("Let me check."),
                     tool_use("check_availability",
                              {"check_in": D_IN, "check_out": D_OUT, "guests": 2,
                               "room_id": "any"})], "tool_use"),
            message([text("Yes, the Superior King is free: 240 EUR for 2 nights.")]),
        )
        bot = Assistant(HOTEL, self.store, fake)
        reply = bot.answer("web:1", "web", "Room for two, " + D_IN + " to " + D_OUT + "?")
        self.assertEqual(reply.source, "ai")
        self.assertIn("Superior King", reply.text)
        first = fake.requests[0]
        self.assertEqual(first["model"], "claude-opus-5-5")
        self.assertEqual(first["fallbacks"], "default")
        self.assertEqual(first["system"][0]["cache_control"], {"type": "ephemeral"})
        self.assertNotIn("tool_choice", first)
        # second request carries the tool result for the matching id
        result = fake.requests[1]["messages"][-1]["content"][0]
        self.assertEqual(result["tool_use_id"], "toolu_1")
        self.assertFalse(result["is_error"])
        self.assertEqual(json.loads(result["content"])["nights"], 2)
        history = self.store.history("web:1")
        self.assertEqual([m["role"] for m in history], ["user", "assistant", "user", "assistant"])

    def test_tool_error_is_returned_to_model(self):
        fake = FakeClaude(
            message([tool_use("check_availability",
                              {"check_in": "2020-01-01", "check_out": "2020-01-03",
                               "guests": 2, "room_id": "any"})], "tool_use"),
            message([text("Those dates are in the past, which dates did you mean?")]),
        )
        Assistant(HOTEL, self.store, fake).answer("web:2", "web", "Room on Jan 1?")
        result = fake.requests[1]["messages"][-1]["content"][0]
        self.assertTrue(result["is_error"])
        self.assertIn("past", result["content"])

    def test_handoff_then_bot_stays_quiet(self):
        fake = FakeClaude(
            message([tool_use("handoff_to_human", {"reason": "Complaint about noise"})], "tool_use"),
            message([text("I've passed this to reception.")]),
        )
        bot = Assistant(HOTEL, self.store, fake)
        self.assertTrue(bot.answer("wa:1", "whatsapp", "The room is too noisy!").handoff)
        again = bot.answer("wa:1", "whatsapp", "Hello?")
        self.assertEqual(again.source, "human")
        self.assertEqual(len(fake.requests), 2)          # no API call while a person handles it
        self.store.release_handoff("wa:1")
        self.assertFalse(self.store.is_handed_off("wa:1"))

    def test_api_failure_falls_back_to_rules(self):
        bot = Assistant(HOTEL, self.store, FakeClaude(RuntimeError("overloaded")))
        reply = bot.answer("web:3", "web", "Is breakfast included?")
        self.assertEqual(reply.source, "rules")
        self.assertIn("Breakfast", reply.text)

    def test_refusal_not_saved(self):
        bot = Assistant(HOTEL, self.store, FakeClaude(message([], "refusal")))
        reply = bot.answer("web:4", "web", "something odd")
        self.assertIn("reception", reply.text)
        self.assertEqual(self.store.history("web:4"), [])

    def test_long_history_restarts_from_text(self):
        bot = Assistant(HOTEL, self.store, None, max_history_messages=4)
        history = []
        for i in range(6):
            history += [{"role": "user", "content": f"q{i}"},
                        {"role": "assistant", "content": [
                            {"type": "thinking", "thinking": "", "signature": "x"},
                            text(f"a{i}")]}]
        compact = bot._compact(history)
        self.assertEqual(compact[0], {"role": "user", "content": "q1"})
        self.assertTrue(all(isinstance(m["content"], str) for m in compact))


class FakeWhatsApp:
    def __init__(self):
        self.sent, self.read = [], []

    def send_text(self, to, text):
        self.sent.append((to, text))
        return True

    def mark_read(self, message_id):
        self.read.append(message_id)


class TestHttp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.settings = Settings(database=str(Path(self.tmp) / "t.db"), ai_enabled=False,
                                 admin_token="admin-secret", chat_rate_per_minute=5,
                                 whatsapp_verify_token="verify-me", whatsapp_app_secret="s3cret")
        self.wa = FakeWhatsApp()
        self.app = create_app(self.settings, whatsapp_client=self.wa)
        self.addCleanup(self.app.state.store.close)
        self.client = TestClient(self.app)

    def test_widget_chat_and_rate_limit(self):
        r = self.client.post("/api/chat", json={"message": "Do you have parking?"})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertIn("parking", body["reply"])
        self.assertEqual(body["source"], "rules")
        sid = body["session_id"]
        r = self.client.post("/api/chat", json={"session_id": sid, "message": "hi"})
        self.assertEqual(r.json()["session_id"], sid)
        codes = [self.client.post("/api/chat", json={"message": "hi"}).status_code
                 for _ in range(5)]
        self.assertIn(429, codes)
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertIn("hc-panel", self.client.get("/widget.js").text)

    def test_booking_form_and_admin(self):
        form = {"room_id": "family", "check_in": D_IN, "check_out": D_OUT, "guests": 3,
                "name": "Olena Shevchenko", "contact": "olena@example.com"}
        r = self.client.post("/api/booking-requests", json=form)
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(r.json()["total"], 350)
        bad = dict(form, guests=6)
        self.assertEqual(self.client.post("/api/booking-requests", json=bad).status_code, 422)
        bot = dict(form, website="http://spam")
        self.assertEqual(self.client.post("/api/booking-requests", json=bot).json(), {"ok": True})
        self.assertEqual(self.client.get("/admin/bookings").status_code, 401)
        auth = {"Authorization": "Bearer admin-secret"}
        rows = self.client.get("/admin/bookings", headers=auth).json()
        self.assertEqual(len(rows), 1)
        r = self.client.post(f"/admin/bookings/{rows[0]['id']}/status", headers=auth,
                             json={"status": "confirmed"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.get("/admin/bookings?status=confirmed",
                                         headers=auth).json()[0]["name"], "Olena Shevchenko")

    def _post_wa(self, payload, secret="s3cret"):
        raw = json.dumps(payload).encode()
        sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
        return self.client.post("/webhook/whatsapp", content=raw,
                                headers={"Content-Type": "application/json",
                                         "X-Hub-Signature-256": sig})

    def test_whatsapp_webhook(self):
        q = {"hub.mode": "subscribe", "hub.verify_token": "verify-me", "hub.challenge": "42"}
        self.assertEqual(self.client.get("/webhook/whatsapp", params=q).text, "42")
        q["hub.verify_token"] = "wrong"
        self.assertEqual(self.client.get("/webhook/whatsapp", params=q).status_code, 403)

        payload = {"object": "whatsapp_business_account", "entry": [{"changes": [{"value": {
            "contacts": [{"wa_id": "4915112345678", "profile": {"name": "Jonas"}}],
            "messages": [{"id": "wamid.1", "from": "4915112345678", "type": "text",
                          "text": {"body": "Gibt es Frühstück?"}}]}}]}]}
        self.assertEqual(self._post_wa(payload, secret="forged").status_code, 401)
        self.assertEqual(self._post_wa(payload).status_code, 200)
        self.assertEqual(len(self.wa.sent), 1)
        to, reply = self.wa.sent[0]
        self.assertEqual(to, "4915112345678")
        self.assertIn("Breakfast", reply)
        self._post_wa(payload)                                   # Meta retry: same id
        self.assertEqual(len(self.wa.sent), 1)

    def test_status_updates_ignored(self):
        payload = {"entry": [{"changes": [{"value": {"statuses": [{"id": "wamid.9",
                                                                   "status": "read"}]}}]}]}
        self.assertEqual(parse_messages(payload), [])
        self.assertFalse(valid_signature("s", b"{}", None))


class SlowClaude:
    """Takes a moment to answer, like the real API."""

    def __init__(self):
        self.beta = self.messages = self

    def create(self, **kwargs):
        time.sleep(0.3)
        return message([text("Noted.")])


class RobustnessTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.db = os.path.join(self.tmp, "robust.db")

    def test_two_quick_messages_are_both_remembered(self):
        store = Store(self.db)
        assistant = Assistant(HOTEL, store, SlowClaude())
        threads = [threading.Thread(target=assistant.answer, args=("wa:1", "whatsapp", m))
                   for m in ("My name is Anna", "Arriving on Friday")]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        history = json.dumps(store.history("wa:1"))
        self.assertIn("My name is Anna", history)
        self.assertIn("Arriving on Friday", history)
        self.assertEqual(assistant._locks, {})          # nothing left behind

    def test_non_ascii_token_and_signature_are_refused(self):
        app = create_app(Settings(database=self.db, ai_enabled=False, whatsapp_verify_token="abc"))
        r = TestClient(app).get("/webhook/whatsapp", params={
            "hub.mode": "subscribe", "hub.verify_token": "é", "hub.challenge": "1"})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(valid_signature("secret", b"{}", "sha256=é"))


if __name__ == "__main__":
    unittest.main()
