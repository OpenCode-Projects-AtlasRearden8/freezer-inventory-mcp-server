"""stdio MCP server for a household freezer inventory.

Run with:
    python -m freezer_inventory_mcp.server

Data lives in FREEZER_INVENTORY_PATH, or ~/.freezer-inventory.json by
default. No network access, accounts, or API keys are used.
"""

from __future__ import annotations

import functools
import json
from typing import Any

try:  # MCP Python SDK 2.x
    from mcp.server.mcpserver import MCPServer as _MCPServer
except ImportError:  # MCP Python SDK 1.x (FastMCP)
    from mcp.server.fastmcp import FastMCP as _MCPServer  # type: ignore[assignment]

try:  # MCP Python SDK 2.x
    from mcp.server.mcpserver.exceptions import ToolError
except ImportError:  # pragma: no cover - fallback for older SDKs
    class ToolError(Exception):  # type: ignore[no-redef]
        """Fallback tool error for SDK versions without ToolError."""


from .core import DEFAULT_LONG_STORED_DAYS, Inventory, InventoryError

INSTRUCTIONS = (
    "Keep a gentle, local inventory of frozen food. Add items with freeze "
    "dates and quantities, remove items as they are used, ask what to eat "
    "first, flag items stored a long time, and export the inventory as JSON. "
    "Storage-time flags are quality reminders, not food-safety advice."
)

server = _MCPServer(
    "freezer-inventory",
    version="1.0.0",
    instructions=INSTRUCTIONS,
)


def _as_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def _translate_errors(fn):
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except InventoryError as exc:
            raise ToolError(str(exc)) from exc

    return wrapper


@server.tool()
@_translate_errors
def add_item(
    name: str,
    quantity: float = 1,
    unit: str = "",
    freeze_date: str = "",
    notes: str = "",
) -> str:
    """Add frozen food to the inventory.

    Args:
        name: What the item is, such as "Ground beef".
        quantity: How many units are being added. Must be greater than zero.
        unit: Optional unit label, such as "lb", "bag", or "containers".
        freeze_date: Date frozen in YYYY-MM-DD form. Defaults to today.
        notes: Optional note, such as "bought on sale" or "left quarter".
    """
    item = Inventory().add_item(
        name=name,
        quantity=quantity,
        unit=unit,
        freeze_date=freeze_date or None,
        notes=notes,
    )
    return _as_json(item)


@server.tool()
@_translate_errors
def remove_item(name: str, quantity: float = 1) -> str:
    """Remove frozen food from the inventory, oldest packages first.

    Args:
        name: Item name to remove, matched without regard to upper/lower case.
        quantity: How many units were used or discarded. Defaults to 1.
    """
    result = Inventory().remove_item(name=name, quantity=quantity)
    return _as_json(result)


@server.tool()
@_translate_errors
def list_items() -> str:
    """List every item in the freezer, oldest freeze date first."""
    return _as_json(Inventory().list_items())


@server.tool()
@_translate_errors
def eat_first(limit: int = 10) -> str:
    """Show the oldest items to use first, with age in days.

    Args:
        limit: Maximum number of items to return. Defaults to 10.
    """
    return _as_json(Inventory().eat_first(limit=limit))


@server.tool()
@_translate_errors
def flag_long_stored(days: int = DEFAULT_LONG_STORED_DAYS) -> str:
    """Flag items that have been stored at least this many days.

    This is a practical quality reminder, not food-safety advice. Check each
    item and use your own judgement.

    Args:
        days: Storage threshold in days. Defaults to 180.
    """
    return _as_json(Inventory().flag_long_stored(days=days))


@server.tool()
@_translate_errors
def export_json(output_path: str = "") -> str:
    """Export the whole inventory as pretty-printed JSON.

    Args:
        output_path: Optional file path to also write. Leave empty to return
            the JSON without creating a file.
    """
    return _as_json(Inventory().export_json(output_path=output_path or None))


def main() -> None:
    server.run(transport="stdio")


if __name__ == "__main__":
    main()
