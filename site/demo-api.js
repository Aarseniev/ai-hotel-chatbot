/*
 * Demo mode for GitHub Pages: there is no server here, so this file answers the
 * widget's API calls in the browser with scripted replies built from config/hotel.toml.
 * The real bot sends the same requests to the FastAPI backend, where Claude answers.
 */
(function () {
  "use strict";
  const HOTEL = {
    name: "Hotel Aurora", city: "Lviv, Ukraine", currency: "EUR", phone: "+380 32 000 00 00",
    rooms: [
      { id: "standard", name: "Standard Double", price: 85, capacity: 2 },
      { id: "superior", name: "Superior King", price: 120, capacity: 2 },
      { id: "family", name: "Family Suite", price: 175, capacity: 4 },
      { id: "loft", name: "Attic Loft", price: 210, capacity: 2 },
    ],
  };
  const FAQ = [
    { k: /breakfast|сніданок|frühstück|petit|desayuno|śniadan/i,
      en: "Breakfast buffet is served 07:00–10:30 in the courtyard restaurant and is included in every rate.",
      uk: "Сніданок «шведський стіл» з 07:00 до 10:30 у ресторані у дворику, він входить у вартість.",
      de: "Das Frühstücksbuffet gibt es von 07:00 bis 10:30 im Hofrestaurant, es ist in jedem Preis inbegriffen." },
    { k: /park|car|паркінг|парков|авто|garage|aparcamiento/i,
      en: "Private underground parking is 150 m from the hotel, €15 per night. I can note it in your booking request.",
      uk: "Підземний паркінг за 150 м від готелю, €15 за ніч. Можу додати його до заявки на бронювання.",
      de: "Die Tiefgarage ist 150 m vom Hotel entfernt, 15 € pro Nacht. Ich kann sie in Ihrer Buchungsanfrage vermerken." },
    { k: /pet|dog|cat|hund|katze|тварин|собак|кіш|chien|perro/i,
      en: "Small pets up to 10 kg are welcome for €15 per night. Just mention it when you book.",
      uk: "Невеликі тварини до 10 кг — ласкаво просимо, €15 за ніч. Просто вкажіть це під час бронювання.",
      de: "Kleine Haustiere bis 10 kg sind willkommen, 15 € pro Nacht. Geben Sie es bei der Buchung einfach an." },
    { k: /airport|transfer|taxi|аеропорт|трансфер|flughafen|aéroport|aeropuerto/i,
      en: "The airport is 8 km away (about 20 minutes). A private transfer costs €20 each way.",
      uk: "Аеропорт за 8 км (близько 20 хвилин). Трансфер коштує €20 в один бік.",
      de: "Der Flughafen ist 8 km entfernt (ca. 20 Minuten). Ein Privattransfer kostet 20 € pro Strecke." },
    { k: /cancel|refund|скасув|поверн|storn|annul/i,
      en: "Free cancellation up to 48 hours before arrival; later cancellations are charged one night.",
      uk: "Безкоштовне скасування за 48 годин до заїзду; пізніше — оплата однієї ночі.",
      de: "Kostenlose Stornierung bis 48 Stunden vor Anreise, danach wird eine Nacht berechnet." },
    { k: /wifi|wi-fi|internet|інтернет|wlan/i,
      en: "Free high-speed Wi-Fi everywhere in the hotel.",
      uk: "Безкоштовний швидкісний Wi-Fi у всьому готелі.",
      de: "Kostenloses schnelles WLAN im ganzen Hotel." },
    { k: /shelter|air raid|alarm|укритт|тривог|bunker|luftalarm/i,
      en: "We have our own equipped shelter in the basement with Wi-Fi, water and seating; staff guide guests there during alerts.",
      uk: "У готелі є власне облаштоване укриття в підвалі з Wi-Fi, водою та місцями для сидіння; персонал супроводжує гостей під час тривоги.",
      de: "Wir haben einen eigenen ausgestatteten Schutzraum im Keller mit WLAN, Wasser und Sitzplätzen." },
  ];
  const T = {
    hello: { en: "Hello! How can I help with your stay?", uk: "Вітаю! Чим можу допомогти?", de: "Hallo! Wie kann ich Ihnen helfen?" },
    rooms: { en: "Our rooms (breakfast included):", uk: "Наші номери (сніданок включено):", de: "Unsere Zimmer (inkl. Frühstück):" },
    askDates: { en: "Happy to check! Which dates and how many guests? For example: 2 guests, next Friday to Sunday.",
                uk: "Охоче перевірю! На які дати і скільки гостей? Наприклад: 2 гостей, з наступної п'ятниці до неділі.",
                de: "Gern prüfe ich das! Für welche Daten und wie viele Gäste? Zum Beispiel: 2 Gäste, nächsten Freitag bis Sonntag." },
    free: { en: "Free for {d} ({n} nights, {g} guests):", uk: "Вільні номери на {d} ({n} ночі, {g} гостей):", de: "Frei für {d} ({n} Nächte, {g} Gäste):" },
    pick: { en: "Which one would you like? I'll then need your name and a phone number or email.",
            uk: "Який обираєте? Потім мені знадобиться ваше ім'я і телефон або email.",
            de: "Welches möchten Sie? Dann brauche ich Ihren Namen und eine Telefonnummer oder E-Mail." },
    askContact: { en: "Great choice: {r}, {d}, {t} EUR in total. Please send your full name and a phone number or email.",
                  uk: "Чудовий вибір: {r}, {d}, разом {t} EUR. Надішліть, будь ласка, ім'я та прізвище і телефон або email.",
                  de: "Gute Wahl: {r}, {d}, insgesamt {t} EUR. Bitte senden Sie Ihren vollständigen Namen und Telefon oder E-Mail." },
    confirm: { en: "Please check: {r}, {d}, {g} guests, {t} EUR, {c}. Shall I send the request? (yes/no)",
               uk: "Перевірте: {r}, {d}, {g} гостей, {t} EUR, {c}. Надіслати заявку? (так/ні)",
               de: "Bitte prüfen: {r}, {d}, {g} Gäste, {t} EUR, {c}. Soll ich die Anfrage senden? (ja/nein)" },
    done: { en: "Done! Booking request #{id} is with our reception, they will confirm within an hour. No payment is taken in the chat.",
            uk: "Готово! Заявка №{id} у нашої рецепції, вони підтвердять протягом години. Оплату в чаті не беремо.",
            de: "Erledigt! Buchungsanfrage Nr. {id} ist bei der Rezeption, sie bestätigt innerhalb einer Stunde. Im Chat wird nichts bezahlt." },
    human: { en: "I've passed your conversation to our reception team; a person will reply here shortly. Urgent: +380 32 000 00 00.",
             uk: "Я передав розмову адміністратору, вам скоро відповість людина. Терміново: +380 32 000 00 00.",
             de: "Ich habe Ihr Gespräch an die Rezeption weitergegeben, ein Mitarbeiter meldet sich gleich. Dringend: +380 32 000 00 00." },
    unknown: { en: "Good question! I'll check that with reception. Meanwhile I can help with rooms, prices, breakfast, parking, transfer, pets or a booking.",
               uk: "Гарне питання! Уточню в адміністратора. Поки що можу розповісти про номери, ціни, сніданок, паркінг, трансфер, тварин або оформити бронювання.",
               de: "Gute Frage! Das kläre ich mit der Rezeption. Bis dahin helfe ich gern mit Zimmern, Preisen, Frühstück, Parken, Transfer, Haustieren oder einer Buchung." },
  };

  const state = {};       // per session: { step, stay, room, contact, lang }
  let nextId = 101;

  function lang(text) {
    if (/[іїєґ]/i.test(text) || /[а-я]/i.test(text)) return "uk";
    if (/[äöüß]|\b(ich|und|ist|gibt|zimmer|bitte|haben|für|nächste)\b/i.test(text)) return "de";
    return "en";
  }
  function fill(s, v) { return s.replace(/\{(\w+)\}/g, (_, k) => v[k]); }
  function iso(d) { return d.toISOString().slice(0, 10); }
  function fmt(d) { return d.toLocaleDateString("en-GB", { day: "numeric", month: "short" }); }

  function parseStay(text) {
    const t = text.toLowerCase();
    const today = new Date(); today.setHours(12, 0, 0, 0);
    const isoDates = t.match(/\d{4}-\d{2}-\d{2}/g);
    let a, b;
    if (isoDates && isoDates.length >= 2) { a = new Date(isoDates[0] + "T12:00"); b = new Date(isoDates[1] + "T12:00"); }
    else if (/weekend|вихідн|wochenende/.test(t) || /friday|п'ятниц|пятниц|freitag/.test(t)) {
      a = new Date(today); a.setDate(a.getDate() + ((5 - a.getDay() + 7) % 7 || 7));
      b = new Date(a); b.setDate(b.getDate() + 2);
    } else if (/tomorrow|завтра|morgen/.test(t)) {
      a = new Date(today); a.setDate(a.getDate() + 1); b = new Date(a); b.setDate(b.getDate() + 2);
    }
    if (!a || !(b > a)) return null;
    const g = t.match(/(\d+)\s*(guest|people|person|adult|гост|люд|дорос|gäst|personen|erwachs)/);
    const words = { two: 2, "двох": 2, "двоє": 2, zwei: 2, three: 3, "троє": 3, drei: 3, four: 4, vier: 4 };
    let guests = g ? +g[1] : 0;
    if (!guests) for (const w in words) if (t.includes(w)) guests = words[w];
    return { a, b, nights: Math.round((b - a) / 864e5), guests: guests || 2 };
  }

  function reply(session, text) {
    const s = state[session] = state[session] || { step: "idle", lang: "en" };
    const L = s.lang = lang(text);
    const low = text.toLowerCase();
    if (/\bhuman\b|\b(a|real|live) person\b|\bmanager\b|\breception\b|complain|живою людин|менеджер|адміністратор|скарг|mitarbeiter|beschwerde|rezeption/.test(low)) {
      s.step = "idle"; return { text: T.human[L], handoff: true };
    }
    if (s.step === "contact" && (/@/.test(text) || (text.match(/\d/g) || []).length >= 6)) {
      s.contact = text.trim(); s.step = "confirm";
      const st = s.stay;
      return { text: fill(T.confirm[L], { r: s.room.name, d: fmt(st.a) + "–" + fmt(st.b), g: st.guests,
                                          t: s.room.price * st.nights, c: s.contact }) };
    }
    if (s.step === "confirm" && /^(yes|yep|sure|ok|так|да|ja|oui|sí)\b/i.test(low.trim())) {
      s.step = "idle"; return { text: fill(T.done[L], { id: nextId++ }) };
    }
    if (s.step === "pick" || s.step === "contact") {
      const room = HOTEL.rooms.find((r) => low.includes(r.name.toLowerCase().split(" ")[0]) ||
                                         low.includes(r.id) || (r.id === "family" && /сімей|famil/.test(low)) ||
                                         (r.id === "loft" && /лофт|loft/.test(low)));
      if (room && room.capacity >= s.stay.guests) {
        s.room = room; s.step = "contact";
        return { text: fill(T.askContact[L], { r: room.name, d: fmt(s.stay.a) + "–" + fmt(s.stay.b),
                                                t: room.price * s.stay.nights }) };
      }
    }
    const stay = parseStay(text);
    if (stay) {
      s.stay = stay; s.step = "pick";
      const list = HOTEL.rooms.filter((r) => r.capacity >= stay.guests)
        .map((r) => `• ${r.name}: ${r.price * stay.nights} EUR (${r.price}/night)`).join("\n");
      return { text: fill(T.free[L], { d: fmt(stay.a) + "–" + fmt(stay.b), n: stay.nights, g: stay.guests })
                     + "\n" + list + "\n\n" + T.pick[L] };
    }
    if (/book|reserv|availab|free|room for|заброн|бронюв|вільн|номер на|buchen|frei|zimmer für/.test(low)) {
      s.step = "dates"; return { text: T.askDates[L] };
    }
    const hits = FAQ.filter((f) => f.k.test(text)).map((f) => f[L]);
    if (hits.length) return { text: hits.slice(0, 2).join("\n\n") };
    if (/price|cost|how much|rooms|ціна|вартість|скільки|номери|preis|kostet|zimmer/.test(low)) {
      return { text: T.rooms[L] + "\n" + HOTEL.rooms.map((r) =>
        `• ${r.name}: ${r.price} EUR/night, up to ${r.capacity} guests`).join("\n") };
    }
    if (/^\s*(hi|hello|hey|привіт|добр|hallo|guten)/i.test(text)) return { text: T.hello[L] };
    return { text: T.unknown[L] };
  }

  const json = (body, status = 200) => Promise.resolve(new Response(JSON.stringify(body), {
    status, headers: { "Content-Type": "application/json" } }));
  const delay = (ms) => new Promise((r) => setTimeout(r, ms));
  const realFetch = window.fetch.bind(window);

  window.fetch = async function (url, opts) {
    const u = String(url);
    if (u.endsWith("/api/hotel")) return json(HOTEL);
    if (u.endsWith("/api/chat")) {
      const body = JSON.parse(opts.body);
      const session = body.session_id || "demo-" + Math.random().toString(36).slice(2);
      await delay(700 + Math.random() * 500);
      const r = reply(session, body.message);
      return json({ session_id: session, reply: r.text, source: "demo", handoff: !!r.handoff });
    }
    if (u.endsWith("/api/booking-requests")) {
      const b = JSON.parse(opts.body);
      const room = HOTEL.rooms.find((r) => r.id === b.room_id);
      const nights = Math.round((new Date(b.check_out) - new Date(b.check_in)) / 864e5);
      if (!room || !(nights > 0)) return json({ detail: "Please check the dates." }, 422);
      if (b.guests > room.capacity) return json({ detail: `${room.name} sleeps up to ${room.capacity} guests.` }, 422);
      return json({ ok: true, booking_request_id: nextId++, room: room.name, nights,
                    total: nights * room.price, currency: "EUR",
                    next_step: "Reception confirms by phone or email within 1 hour." }, 201);
    }
    return realFetch(url, opts);
  };
})();
