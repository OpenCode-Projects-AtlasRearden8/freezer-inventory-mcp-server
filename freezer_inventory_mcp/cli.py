"""Command-line helper for humans who want to peek at the same inventory."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from .core import DEFAULT_LONG_STORED_DAYS, Inventory, InventoryError, default_path


def _print(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="freezer-inventory",
        description="Local-first freezer inventory helper.",
    )
    parser.add_argument(
        "--path",
        default=None,
        help=f"Inventory JSON path (default: {default_path()}).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("add", help="Add an item.")
    add.add_argument("name")
    add.add_argument("--quantity", type=float, default=1)
    add.add_argument("--unit", default="")
    add.add_argument("--freeze-date", default="", help="YYYY-MM-DD; defaults to today.")
    add.add_argument("--notes", default="")

    remove = sub.add_parser("remove", help="Remove an item, oldest packages first.")
    remove.add_argument("name")
    remove.add_argument("--quantity", type=float, default=1)

    sub.add_parser("list", help="List every item, oldest freeze date first.")

    eat = sub.add_parser("eat-first", help="Show the oldest items to use first.")
    eat.add_argument("--limit", type=int, default=10)

    old = sub.add_parser("long-stored", help="Flag items stored a long time.")
    old.add_argument("--days", type=int, default=DEFAULT_LONG_STORED_DAYS)

    export = sub.add_parser("export", help="Export the inventory as JSON.")
    export.add_argument("--output", default="", help="Optional file path to write.")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    inventory = Inventory(args.path)
    try:
        if args.command == "add":
            _print(
                inventory.add_item(
                    name=args.name,
                    quantity=args.quantity,
                    unit=args.unit,
                    freeze_date=args.freeze_date or None,
                    notes=args.notes,
                )
            )
        elif args.command == "remove":
            _print(inventory.remove_item(args.name, quantity=args.quantity))
        elif args.command == "list":
            _print(inventory.list_items())
        elif args.command == "eat-first":
            _print(inventory.eat_first(limit=args.limit))
        elif args.command == "long-stored":
            _print(inventory.flag_long_stored(days=args.days))
        elif args.command == "export":
            _print(inventory.export_json(output_path=args.output or None))
        else:  # pragma: no cover - argparse enforces the choices
            raise InventoryError(f"Unknown command {args.command!r}.")
    except InventoryError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
