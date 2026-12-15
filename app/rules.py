"""Rule-based replies: used when no Claude API key is configured or the API is down.

Answers the FAQ, lists rooms and prices, and routes everything else to reception,
so the widget and WhatsApp number keep working without the AI part.
"""

import re

from .knowledge import Hotel

GREETING = re.compile(r"^\s*(hi|hello|hey|good (morning|afternoon|evening)|привіт|добр\w+|"
                      r"hallo|bonjour|hola|cześć|dzień dobry)\b", re.I)
PRICE = re.compile(r"price|cost|rate|how much|room|ціна|вартість|номер|preis|zimmer|prix|"
                   r"chambre|precio|habitaci|cena|pokój", re.I)
BOOK = re.compile(r"book|reserv|availab|free room|бронюв|заброн|вільн|buchen|réserv|reserva|"
                  r"rezerw", re.I)
HUMAN = re.compile(r"human|person|manager|operator|reception|людин|менеджер|оператор|"
                   r"mitarbeiter|humain|persona|człowiek", re.I)


def _words(text: str) -> str:
    return " " + re.sub(r"\s+", " ", text.lower()) + " "


def reply(hotel: Hotel, text: str, channel: str = "web") -> tuple[str, bool]:
    """Returns (answer, wants_human)."""
    low = _words(text)
    if HUMAN.search(low):
        return (f"I've let our reception team know. You can also reach them directly at "
                f"{hotel.phone} or {hotel.email}.", True)
    hits = [f.answer for f in hotel.faq if any(k in low for k in f.keywords)]
    if hits:
        return "\n\n".join(hits[:2]), False
    if BOOK.search(low) and channel == "whatsapp":
        return ("I'd be glad to help with a booking. Please send your dates, room type, number "
                "of guests and your name here; our reception team will reply in this chat "
                "within an hour.", True)
    if BOOK.search(low):
        return (f"I'd be glad to help with a booking. Please use the booking form below this chat "
                f"(dates, room, name and phone), or call us at {hotel.phone}. "
                f"Reception confirms every request within an hour.", False)
    if PRICE.search(low):
        rooms = "\n".join(f"• {r.name}: {r.price} {hotel.currency}/night, up to {r.capacity} guests"
                          for r in hotel.rooms)
        return f"Our rooms (breakfast included):\n{rooms}", False
    if GREETING.search(low):
        return (f"Hello and welcome to {hotel.name}! I can tell you about rooms and prices, "
                f"breakfast, parking, airport transfer, pets and our cancellation policy.", False)
    return (f"I'm not sure about that one. Our reception team will gladly help: "
            f"{hotel.phone}, {hotel.email}.", False)
