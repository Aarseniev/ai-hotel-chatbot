"""Hotel facts loaded from config/hotel.toml."""

import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Room:
    id: str
    name: str
    price: int
    capacity: int
    count: int
    description: str


@dataclass(frozen=True)
class Faq:
    topic: str
    keywords: tuple[str, ...]
    answer: str


@dataclass(frozen=True)
class Hotel:
    name: str
    city: str
    address: str
    phone: str
    email: str
    currency: str
    check_in: str
    check_out: str
    timezone: str
    languages: tuple[str, ...]
    rooms: tuple[Room, ...]
    faq: tuple[Faq, ...]

    def room(self, room_id: str) -> Room | None:
        return next((r for r in self.rooms if r.id == room_id), None)

    def as_text(self) -> str:
        """Compact fact sheet placed in the system prompt."""
        lines = [
            f"Hotel: {self.name}, {self.city}. Address: {self.address}.",
            f"Phone: {self.phone}. Email: {self.email}.",
            f"Check-in from {self.check_in}, check-out until {self.check_out}.",
            f"Prices are per room per night in {self.currency}, breakfast included.",
            "Rooms:",
        ]
        for r in self.rooms:
            lines.append(f"- {r.name} (id {r.id}): {r.price} {self.currency}, "
                         f"up to {r.capacity} guests. {r.description}")
        lines.append("Policies and FAQ:")
        lines.extend(f"- {f.topic}: {f.answer}" for f in self.faq)
        return "\n".join(lines)


def load_hotel(path: str | Path) -> Hotel:
    data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    h = data["hotel"]
    rooms = tuple(Room(**r) for r in data.get("rooms", []))
    faq = tuple(Faq(topic=f["topic"], keywords=tuple(k.lower() for k in f["keywords"]),
                    answer=f["answer"]) for f in data.get("faq", []))
    if not rooms:
        raise ValueError("config must define at least one [[rooms]] entry")
    return Hotel(
        name=h["name"], city=h["city"], address=h["address"], phone=h["phone"],
        email=h["email"], currency=h.get("currency", "EUR"),
        check_in=h.get("check_in", "14:00"), check_out=h.get("check_out", "12:00"),
        timezone=h.get("timezone", "UTC"), languages=tuple(h.get("languages", ["English"])),
        rooms=rooms, faq=faq,
    )
