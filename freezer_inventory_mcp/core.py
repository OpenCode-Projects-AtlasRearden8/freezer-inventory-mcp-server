"""Local-first freezer inventory logic.

The package keeps all data in one plain JSON file. It never talks to the
network and does not require an account or API key.
"""

from __future__ import annotations

import json
import os
import tempfile
import uuid
from datetime import date
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
DEFAULT_LONG_STORED_DAYS = 180
DEFAULT_FILENAME = ".freezer-inventory.json"


class InventoryError(ValueError):
    """Raised when a request or stored file cannot be handled safely."""


def default_path() -> Path:
    """Return the inventory path, honouring FREEZER_INVENTORY_PATH."""
    override = os.environ.get("FREEZER_INVENTORY_PATH", "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / DEFAULT_FILENAME


def _parse_date(value: str, field: str = "freeze_date") -> date:
    try:
        return date.fromisoformat(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise InventoryError(
            f"{field} must be a real date in YYYY-MM-DD form, got {value!r}."
        ) from exc


def _validate_quantity(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InventoryError("quantity must be a number greater than zero.")
    number = float(value)
    if not number > 0:
        raise InventoryError("quantity must be greater than zero.")
    if number != number or number in (float("inf"), float("-inf")):
        raise InventoryError("quantity must be a finite number.")
    return number


def _display_number(value: float) -> int | float:
    return int(value) if float(value).is_integer() else round(value, 3)


def _clean_text(value: Any, field: str, *, required: bool = False) -> str:
    text = "" if value is None else str(value).strip()
    if required and not text:
        raise InventoryError(f"{field} cannot be empty.")
    return text


class Inventory:
    """A small persistent inventory backed by a JSON file."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path).expanduser() if path is not None else default_path()
        self._items: list[dict[str, Any]] = []
        self._loaded = False

    # ------------------------------------------------------------------
    # Storage
    # ------------------------------------------------------------------
    def load(self) -> list[dict[str, Any]]:
        if self._loaded:
            return self._items
        if not self.path.exists():
            self._items = []
            self._loaded = True
            return self._items
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise InventoryError(
                f"Could not read inventory file {self.path}: {exc}. "
                "Fix or move the file before trying again."
            ) from exc
        self._items = self._validate_store(raw)
        self._loaded = True
        return self._items

    def _validate_store(self, raw: Any) -> list[dict[str, Any]]:
        if not isinstance(raw, dict):
            raise InventoryError("Inventory file must contain a JSON object.")
        version = raw.get("version", SCHEMA_VERSION)
        if version != SCHEMA_VERSION:
            raise InventoryError(
                f"Unsupported inventory schema version {version!r}; "
                f"this server understands version {SCHEMA_VERSION}."
            )
        items = raw.get("items")
        if not isinstance(items, list):
            raise InventoryError("Inventory file must contain an 'items' list.")
        cleaned: list[dict[str, Any]] = []
        for index, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                raise InventoryError(f"Item {index} must be a JSON object.")
            name = _clean_text(item.get("name"), "name", required=True)
            quantity = _validate_quantity(item.get("quantity"))
            freeze_date = _parse_date(item.get("freeze_date"), "freeze_date")
            cleaned.append(
                {
                    "id": _clean_text(item.get("id"), "id") or uuid.uuid4().hex,
                    "name": name,
                    "quantity": quantity,
                    "unit": _clean_text(item.get("unit"), "unit"),
                    "freeze_date": freeze_date.isoformat(),
                    "notes": _clean_text(item.get("notes"), "notes"),
                    "added_at": _clean_text(item.get("added_at"), "added_at"),
                }
            )
        return cleaned

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": SCHEMA_VERSION,
            "items": self.load(),
        }
        text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        fd, tmp_name = tempfile.mkstemp(
            prefix=self.path.name + ".",
            suffix=".tmp",
            dir=str(self.path.parent),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(text)
            os.replace(tmp_name, self.path)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    # ------------------------------------------------------------------
    # Item operations
    # ------------------------------------------------------------------
    def add_item(
        self,
        name: str,
        quantity: float = 1,
        unit: str = "",
        freeze_date: str | None = None,
        notes: str = "",
        *,
        today: date | None = None,
    ) -> dict[str, Any]:
        clean_name = _clean_text(name, "name", required=True)
        clean_quantity = _validate_quantity(quantity)
        clean_unit = _clean_text(unit, "unit")
        clean_notes = _clean_text(notes, "notes")
        today = today or date.today()
        frozen_on = today if freeze_date in (None, "") else _parse_date(freeze_date)
        if frozen_on > today:
            raise InventoryError(
                f"freeze_date {frozen_on.isoformat()} is in the future; "
                f"use today ({today.isoformat()}) or an earlier date."
            )
        item = {
            "id": uuid.uuid4().hex,
            "name": clean_name,
            "quantity": clean_quantity,
            "unit": clean_unit,
            "freeze_date": frozen_on.isoformat(),
            "notes": clean_notes,
            "added_at": today.isoformat(),
        }
        self.load()
        self._items.append(item)
        self.save()
        return self._present(item, today)

    def remove_item(
        self,
        name: str,
        quantity: float = 1,
        *,
        today: date | None = None,
    ) -> dict[str, Any]:
        clean_name = _clean_text(name, "name", required=True)
        wanted = _validate_quantity(quantity)
        today = today or date.today()
        self.load()
        matches = sorted(
            (item for item in self._items if item["name"].casefold() == clean_name.casefold()),
            key=lambda item: (item["freeze_date"], item["added_at"], item["id"]),
        )
        if not matches:
            raise InventoryError(f"No inventory item named {clean_name!r} was found.")

        available = sum(item["quantity"] for item in matches)
        remaining = wanted
        removed: list[dict[str, Any]] = []
        for item in matches:
            if remaining <= 0:
                break
            take = min(item["quantity"], remaining)
            item["quantity"] -= take
            remaining -= take
            removed.append(
                {
                    "id": item["id"],
                    "name": item["name"],
                    "quantity": _display_number(take),
                    "unit": item["unit"],
                    "freeze_date": item["freeze_date"],
                }
            )
        self._items = [item for item in self._items if item["quantity"] > 0]
        self.save()
        removed_total = wanted - remaining
        result: dict[str, Any] = {
            "name": matches[0]["name"],
            "requested_quantity": _display_number(wanted),
            "removed_quantity": _display_number(removed_total),
            "remaining_quantity": _display_number(max(available - removed_total, 0)),
            "removed": removed,
        }
        if remaining > 0:
            result["shortfall"] = _display_number(remaining)
            result["message"] = (
                f"Only {_display_number(removed_total)} of "
                f"{_display_number(wanted)} {matches[0]['unit'] or 'units'} "
                f"were available; everything matching that name was removed."
            )
        return result

    def list_items(self, *, today: date | None = None) -> list[dict[str, Any]]:
        today = today or date.today()
        self.load()
        return [
            self._present(item, today)
            for item in sorted(
                self._items,
                key=lambda item: (item["freeze_date"], item["name"].casefold(), item["id"]),
            )
        ]

    def eat_first(
        self,
        limit: int = 10,
        *,
        today: date | None = None,
    ) -> list[dict[str, Any]]:
        if isinstance(limit, bool) or not isinstance(limit, int):
            raise InventoryError("limit must be a whole number of at least 1.")
        if limit < 1:
            raise InventoryError("limit must be a whole number of at least 1.")
        return self.list_items(today=today)[:limit]

    def flag_long_stored(
        self,
        days: int = DEFAULT_LONG_STORED_DAYS,
        *,
        today: date | None = None,
    ) -> dict[str, Any]:
        if isinstance(days, bool) or not isinstance(days, int):
            raise InventoryError("days must be a whole number of 0 or more.")
        if days < 0:
            raise InventoryError("days must be a whole number of 0 or more.")
        today = today or date.today()
        flagged = [item for item in self.list_items(today=today) if item["age_days"] >= days]
        return {
            "threshold_days": days,
            "count": len(flagged),
            "items": flagged,
            "note": (
                "This is a gentle quality reminder based on storage time, "
                "not food-safety advice. Check the item and use your judgement."
            ),
        }

    def export_json(self, output_path: str | None = None) -> dict[str, Any]:
        items = self.load()
        payload = {
            "version": SCHEMA_VERSION,
            "items": items,
        }
        text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        written_to: str | None = None
        if output_path not in (None, ""):
            destination = Path(str(output_path)).expanduser()
            destination.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(
                prefix=destination.name + ".",
                suffix=".tmp",
                dir=str(destination.parent),
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    handle.write(text)
                os.replace(tmp_name, destination)
            except BaseException:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise
            written_to = str(destination)
        return {
            "path": written_to,
            "item_count": len(items),
            "json": text,
        }

    def _present(self, item: dict[str, Any], today: date) -> dict[str, Any]:
        frozen_on = _parse_date(item["freeze_date"])
        age = (today - frozen_on).days
        return {
            "id": item["id"],
            "name": item["name"],
            "quantity": _display_number(item["quantity"]),
            "unit": item["unit"],
            "freeze_date": item["freeze_date"],
            "age_days": age,
            "notes": item["notes"],
            "added_at": item["added_at"],
        }
