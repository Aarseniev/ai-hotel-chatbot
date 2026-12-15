/*
 * Embeddable chat widget.
 *   <script src="https://YOUR-BOT-HOST/widget.js" data-api="https://YOUR-BOT-HOST" defer></script>
 * Add the website's origin to CORS_ORIGINS on the server.
 */
(function () {
  "use strict";
  const script = document.currentScript;
  const API = ((script && script.dataset.api) || "").replace(/\/$/, "");
  const ACCENT = (script && script.dataset.accent) || "#9a6b3f";
  const KEY = "aurora-chat-session";

  const css = `
  .hc-btn{position:fixed;right:20px;bottom:20px;width:60px;height:60px;border-radius:50%;border:0;
    background:${ACCENT};color:#fff;font-size:26px;cursor:pointer;box-shadow:0 6px 20px rgba(0,0,0,.25);z-index:2147483000}
  .hc-panel{position:fixed;right:20px;bottom:92px;width:370px;max-width:calc(100vw - 24px);height:560px;
    max-height:calc(100vh - 120px);background:#fff;border-radius:16px;box-shadow:0 12px 40px rgba(0,0,0,.25);
    display:none;flex-direction:column;overflow:hidden;z-index:2147483000;font:14px/1.45 system-ui,sans-serif;color:#222}
  .hc-panel.open{display:flex}
  .hc-head{background:${ACCENT};color:#fff;padding:14px 16px}
  .hc-head b{display:block;font-size:15px}.hc-head small{opacity:.85}
  .hc-log{flex:1;overflow-y:auto;padding:14px;background:#faf7f3;display:flex;flex-direction:column;gap:8px}
  .hc-msg{max-width:82%;padding:8px 12px;border-radius:14px;white-space:pre-wrap;word-wrap:break-word}
  .hc-bot{background:#fff;border:1px solid #eee;align-self:flex-start;border-bottom-left-radius:4px}
  .hc-me{background:${ACCENT};color:#fff;align-self:flex-end;border-bottom-right-radius:4px}
  .hc-note{align-self:center;font-size:12px;color:#888}
  .hc-typing{align-self:flex-start;color:#999;font-size:12px}
  .hc-chips{display:flex;flex-wrap:wrap;gap:6px;padding:0 14px 10px;background:#faf7f3}
  .hc-chips button{border:1px solid ${ACCENT};color:${ACCENT};background:#fff;border-radius:14px;padding:4px 10px;cursor:pointer;font-size:12px}
  .hc-form{display:flex;border-top:1px solid #eee}
  .hc-form input{flex:1;border:0;padding:14px;font:inherit;outline:none}
  .hc-form button{border:0;background:none;color:${ACCENT};font-weight:600;padding:0 16px;cursor:pointer}
  .hc-book{padding:12px 14px;border-top:1px solid #eee;display:none;gap:6px;flex-wrap:wrap;background:#fff}
  .hc-book.open{display:flex}
  .hc-book input,.hc-book select{flex:1 1 45%;min-width:0;padding:7px;border:1px solid #ddd;border-radius:8px;font:inherit}
  .hc-book .hc-hp{display:none}
  .hc-book button{flex:1 1 100%;padding:9px;border:0;border-radius:8px;background:${ACCENT};color:#fff;font-weight:600;cursor:pointer}
  `;
  const style = document.createElement("style");
  style.textContent = css;
  document.head.appendChild(style);

  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };

  const btn = el("button", "hc-btn", "💬");
  btn.setAttribute("aria-label", "Chat with the hotel");
  const panel = el("div", "hc-panel");
  panel.setAttribute("role", "dialog");
  const head = el("div", "hc-head");
  const title = el("b", null, "Concierge");
  head.append(title, el("small", null, "Usually replies instantly · 24/7"));
  const log = el("div", "hc-log");
  log.setAttribute("aria-live", "polite");
  const chips = el("div", "hc-chips");
  const book = el("form", "hc-book");
  const form = el("form", "hc-form");
  const input = el("input");
  input.placeholder = "Ask about rooms, breakfast, parking…";
  input.maxLength = 2000;
  form.append(input, el("button", null, "Send"));
  panel.append(head, log, chips, book, form);
  document.body.append(btn, panel);

  let session = localStorage.getItem(KEY);
  let busy = false;

  function add(text, who) {
    const m = el("div", "hc-msg " + (who === "me" ? "hc-me" : "hc-bot"), text);
    log.appendChild(m);
    log.scrollTop = log.scrollHeight;
  }
  function note(text) {
    log.appendChild(el("div", "hc-note", text));
    log.scrollTop = log.scrollHeight;
  }

  async function send(text) {
    if (!text || busy) return;
    busy = true;
    add(text, "me");
    const typing = el("div", "hc-typing", "typing…");
    log.appendChild(typing);
    log.scrollTop = log.scrollHeight;
    try {
      const r = await fetch(API + "/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: session, message: text }),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data.detail || "Something went wrong");
      session = data.session_id;
      localStorage.setItem(KEY, session);
      add(data.reply, "bot");
      if (data.handoff) note("Reception has been notified");
    } catch (e) {
      add(String(e.message || e), "bot");
    } finally {
      typing.remove();
      busy = false;
    }
  }

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const text = input.value.trim();
    input.value = "";
    send(text);
  });

  [["Rooms & prices", "What rooms do you have and how much are they?"],
   ["Breakfast", "Is breakfast included?"],
   ["Parking", "Do you have parking?"],
   ["Book a room", null]].forEach(([label, q]) => {
    const b = el("button", null, label);
    b.type = "button";
    b.onclick = () => (q ? send(q) : book.classList.toggle("open"));
    chips.appendChild(b);
  });

  // booking form: works even without the AI part
  function field(name, type, placeholder) {
    const i = el("input");
    i.name = name; i.type = type; i.placeholder = placeholder; i.required = true;
    if (type === "date") i.title = placeholder;
    return i;
  }
  const room = el("select");
  room.name = "room_id";
  const today = new Date().toISOString().slice(0, 10);
  const inDate = field("check_in", "date", "Arrival"); inDate.min = today;
  const outDate = field("check_out", "date", "Departure"); outDate.min = today;
  const guests = field("guests", "number", "Guests"); guests.min = 1; guests.max = 6; guests.value = 2;
  const hp = field("website", "text", ""); hp.className = "hc-hp"; hp.required = false;
  hp.tabIndex = -1; hp.autocomplete = "off";
  book.append(room, guests, inDate, outDate, field("name", "text", "Full name"),
              field("contact", "text", "Phone or email"), hp, el("button", null, "Request booking"));

  book.addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(book));
    f.guests = Number(f.guests);
    f.session_id = session;
    try {
      const r = await fetch(API + "/api/booking-requests", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(f),
      });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Please check the form.");
      book.classList.remove("open");
      book.reset();
      add(`Thank you! Request #${data.booking_request_id}: ${data.room}, ${data.nights} night(s), ` +
          `${data.total} ${data.currency}. ${data.next_step}`, "bot");
    } catch (err) {
      note(String(err.message || err));
    }
  });

  fetch(API + "/api/hotel").then((r) => r.json()).then((h) => {
    title.textContent = h.name + " concierge";
    h.rooms.forEach((r) => {
      const o = el("option", null, `${r.name} · ${r.price} ${h.currency}`);
      o.value = r.id;
      room.appendChild(o);
    });
  }).catch(() => {});

  btn.addEventListener("click", () => {
    const open = panel.classList.toggle("open");
    btn.textContent = open ? "✕" : "💬";
    if (open && !log.children.length) {
      add("Hello! I'm the hotel's virtual concierge. Ask me anything about your stay, " +
          "in English, Ukrainian, German, French, Spanish or Polish.", "bot");
    }
    if (open) input.focus();
  });
})();
