"""Context codec — canonical screen identifier for POST /api/handoff body.

Encoding (colon format — server-side only, NOT for OpenAppButton.payload):
  menu                          → "menu"
  ticket:{id}                   → "ticket:123"
  list:{role}:{tab}:{page}      → "list:student:mine:0"
                                   "list:teacher:queue:0"

OpenAppButton.payload uses DASH format (Max API forbids colons):
  ticket-{id}                   → "ticket-4"
  list-{tab}                    → "list-mine", "list-queue"
  These are decoded by JS decodeStartParam(), NOT by decode_context().

Used as:
  - POST /api/handoff/to-chat body.context  (mini-app → chat handoff)
"""
from __future__ import annotations


def encode_context(screen: str, **kwargs) -> str:
    if screen == "ticket":
        return f"ticket:{kwargs['id']}"
    if screen == "list":
        role = kwargs["role"]
        tab = kwargs["tab"]
        page = int(kwargs.get("page", 0))
        return f"list:{role}:{tab}:{page}"
    return "menu"


def decode_context(ctx: str) -> dict:
    """Decode context string. Unknown/malformed → {screen: menu}."""
    if not ctx or ctx == "menu":
        return {"screen": "menu"}

    if ctx.startswith("ticket:"):
        rest = ctx[len("ticket:"):]
        try:
            return {"screen": "ticket", "id": int(rest)}
        except ValueError:
            pass

    if ctx.startswith("list:"):
        parts = ctx[len("list:"):].split(":")
        if len(parts) >= 3:
            try:
                return {
                    "screen": "list",
                    "role": parts[0],
                    "tab": parts[1],
                    "page": int(parts[2]),
                }
            except ValueError:
                pass

    return {"screen": "menu"}
