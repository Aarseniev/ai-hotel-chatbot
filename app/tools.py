"""Tools the assistant can call, and the code that runs them.

Every tool validates its own input: the model's arguments are treated like any other
untrusted request data.
"""

import json
import logging
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from .knowledge import Hotel
from .store import Store

log = logging.getLogger(__name__)

MAX_NIGHTS = 30


def _schema(properties: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": properties, "required": required,
            "additionalProperties": False}


TOOLS = [
    {
        "name": "check_availability",
        "description": (
            "Check which room types are free for a stay and what the stay costs. "
            "Use it before quoting availability or a total price. "
            "Dates are ISO format YYYY-MM-DD; check_out is the departure day."),
        "strict": True,
        "input_schema": _schema({
            "check_in": {"type": "string", "description": "Arrival date, YYYY-MM-DD"},
            "check_out": {"type": "string", "description": "Departure date, YYYY-MM-DD"},
            "guests": {"type": "integer", "description": "Number of guests"},
            "room_id": {"type": "string",
                        "description": "A room id from the fact sheet, or 'any' for all types"},
        }, ["check_in", "check_out", "guests", "room_id"]),
    },
    {
        "name": "create_booking_request",
        "description": (
            "Save a booking request for the reception team, who confirm it with the guest. "
            "Call it only after the guest has given their name and a phone number or email "
            "and has explicitly confirmed the dates, room type and number of guests. "
            "It does not take payment."),
        "strict": True,
        "input_schema": _schema({
            "room_id": {"type": "string"},
            "check_in": {"type": "string", "description": "YYYY-MM-DD"},
            "check_out": {"type": "string", "description": "YYYY-MM-DD"},
            "guests": {"type": "integer"},
            "name": {"type": "string", "description": "Guest's full name"},
            "contact": {"type": "string", "description": "Phone number or email"},
            "notes": {"type": "string",
                      "description": "Special requests (parking, pet, late arrival), or empty"},
        }, ["room_id", "check_in", "check_out", "guests", "name", "contact", "notes"]),
    },
    {
        "name": "handoff_to_human",
        "description": (
            "Pass the conversation to the reception team. Use it when the guest asks for a "
            "person, has a complaint, asks about an existing reservation, group or event "
            "bookings, or anything the fact sheet does not answer."),
        "strict": True,
        "input_schema": _schema({
            "reason": {"type": "string", "description": "One sentence for the receptionist"},
        }, ["reason"]),
    },
]


class ToolError(ValueError):
    """Bad input: returned to the model as an error result so it can correct itself."""


@dataclass
class ToolContext:
    hotel: Hotel
    store: Store
    conversation_id: str
    channel: str
    notify: callable = None          # notify(text) -> None, best effort

    def today(self) -> date:
        return datetime.now(ZoneInfo(self.hotel.timezone)).date()


def _dates(ctx: ToolContext, check_in: str, check_out: str) -> tuple[date, date]:
    try:
        d_in, d_out = date.fromisoformat(check_in), date.fromisoformat(check_out)
    except (TypeError, ValueError):
        raise ToolError("Dates must be in YYYY-MM-DD format.") from None
    if d_in < ctx.today():
        raise ToolError(f"Arrival date {d_in} is in the past (today is {ctx.today()}).")
    nights = (d_out - d_in).days
    if nights < 1:
        raise ToolError("Departure must be at least one day after arrival.")
    if nights > MAX_NIGHTS:
        raise ToolError(f"Stays longer than {MAX_NIGHTS} nights are handled by reception.")
    return d_in, d_out


def _guests(value) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 20:
        raise ToolError("guests must be a whole number between 1 and 20.")
    return value


def check_availability(ctx: ToolContext, check_in: str, check_out: str, guests: int,
                       room_id: str = "any") -> dict:
    d_in, d_out = _dates(ctx, check_in, check_out)
    guests = _guests(guests)
    if room_id and room_id != "any" and ctx.hotel.room(room_id) is None:
        raise ToolError(f"Unknown room_id {room_id!r}. Valid: "
                        + ", ".join(r.id for r in ctx.hotel.rooms))
    nights = (d_out - d_in).days
    options = []
    for room in ctx.hotel.rooms:
        if room_id not in ("", "any") and room.id != room_id:
            continue
        free = room.count - ctx.store.booked_rooms(room.id, d_in, d_out)
        options.append({
            "room_id": room.id, "name": room.name, "free_rooms": max(free, 0),
            "fits_guests": guests <= room.capacity,
            "price_per_night": room.price, "total": room.price * nights,
        })
    return {"check_in": d_in.isoformat(), "check_out": d_out.isoformat(), "nights": nights,
            "guests": guests, "currency": ctx.hotel.currency, "options": options}


def create_booking_request(ctx: ToolContext, room_id: str, check_in: str, check_out: str,
                           guests: int, name: str, contact: str, notes: str = "") -> dict:
    room = ctx.hotel.room(room_id)
    if room is None:
        raise ToolError(f"Unknown room_id {room_id!r}.")
    d_in, d_out = _dates(ctx, check_in, check_out)
    guests = _guests(guests)
    if guests > room.capacity:
        raise ToolError(f"{room.name} sleeps up to {room.capacity} guests.")
    name, contact, notes = (name or "").strip(), (contact or "").strip(), (notes or "").strip()
    if not 2 <= len(name) <= 100:
        raise ToolError("Ask the guest for their full name.")
    looks_reachable = "@" in contact or sum(ch.isdigit() for ch in contact) >= 6
    if not 5 <= len(contact) <= 120 or not looks_reachable:
        raise ToolError("Ask the guest for a phone number or email address.")
    if room.count - ctx.store.booked_rooms(room.id, d_in, d_out) < 1:
        raise ToolError(f"{room.name} is no longer free for these dates. Offer another room type.")
    booking_id = ctx.store.add_booking(
        conversation_id=ctx.conversation_id, room_id=room.id, check_in=d_in, check_out=d_out,
        guests=guests, name=name, contact=contact, notes=notes[:500])
    nights = (d_out - d_in).days
    total = room.price * nights
    if ctx.notify:
        ctx.notify(f"New booking request #{booking_id} ({ctx.channel})\n"
                   f"{room.name}, {d_in} → {d_out} ({nights} nights), {guests} guests\n"
                   f"{name}, {contact}\nTotal {total} {ctx.hotel.currency}"
                   + (f"\nNotes: {notes}" if notes else ""))
    return {"booking_request_id": booking_id, "status": "pending",
            "room": room.name, "nights": nights, "total": total, "currency": ctx.hotel.currency,
            "next_step": "Reception confirms by phone or email within 1 hour (08:00-22:00)."}


def handoff_to_human(ctx: ToolContext, reason: str) -> dict:
    reason = (reason or "").strip()[:300] or "Guest asked for a person"
    ticket = ctx.store.add_handoff(ctx.conversation_id, ctx.channel, reason)
    if ctx.notify:
        ctx.notify(f"Guest needs a person ({ctx.channel}, {ctx.conversation_id}): {reason}")
    return {"handoff_id": ticket, "status": "reception notified",
            "phone": ctx.hotel.phone, "email": ctx.hotel.email}


HANDLERS = {
    "check_availability": check_availability,
    "create_booking_request": create_booking_request,
    "handoff_to_human": handoff_to_human,
}


def run_tool(ctx: ToolContext, name: str, args: dict) -> tuple[str, bool]:
    """Run one tool. Returns (json_text, is_error)."""
    handler = HANDLERS.get(name)
    if handler is None:
        return json.dumps({"error": f"unknown tool {name}"}), True
    if not isinstance(args, dict):
        return json.dumps({"error": "tool input must be an object"}), True
    try:
        return json.dumps(handler(ctx, **args), ensure_ascii=False), False
    except ToolError as e:
        return json.dumps({"error": str(e)}, ensure_ascii=False), True
    except TypeError as e:          # missing or unexpected argument
        return json.dumps({"error": f"bad arguments: {e}"}), True
    except Exception:
        log.exception("tool %s failed", name)
        return json.dumps({"error": "internal error, offer to pass the guest to reception"}), True
