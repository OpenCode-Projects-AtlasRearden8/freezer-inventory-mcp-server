from __future__ import annotations

import json
from datetime import date, timedelta

import pytest

from freezer_inventory_mcp.core import (
    DEFAULT_LONG_STORED_DAYS,
    Inventory,
    InventoryError,
    default_path,
)

TODAY = date(2026, 12, 11)


def make_inventory(tmp_path):
    return Inventory(tmp_path / "inventory.json")


def test_add_item_persists_and_reloads(tmp_path):
    inventory = make_inventory(tmp_path)
    item = inventory.add_item(
        "Ground beef",
        quantity=2,
        unit="lb",
        freeze_date="2026-10-01",
        notes="bought on sale",
        today=TODAY,
    )

    assert item["name"] == "Ground beef"
    assert item["quantity"] == 2
    assert item["unit"] == "lb"
    assert item["freeze_date"] == "2026-10-01"
    assert item["age_days"] == 71
    assert item["notes"] == "bought on sale"
    assert item["id"]

    reloaded = Inventory(tmp_path / "inventory.json").list_items(today=TODAY)
    assert reloaded == [item]

    stored = json.loads((tmp_path / "inventory.json").read_text())
    assert stored["version"] == 1
    assert stored["items"][0]["quantity"] == 2.0


def test_add_item_defaults_freeze_date_to_today(tmp_path):
    inventory = make_inventory(tmp_path)
    item = inventory.add_item("Peas", today=TODAY)
    assert item["freeze_date"] == TODAY.isoformat()
    assert item["age_days"] == 0
    assert item["quantity"] == 1
    assert item["unit"] == ""


def test_remove_item_uses_oldest_packages_first(tmp_path):
    inventory = make_inventory(tmp_path)
    inventory.add_item("Chili", quantity=1, unit="container", freeze_date="2026-01-01", today=TODAY)
    inventory.add_item("Chili", quantity=2, unit="container", freeze_date="2026-06-01", today=TODAY)

    result = inventory.remove_item("chili", quantity=2, today=TODAY)

    assert result["removed_quantity"] == 2
    assert result["remaining_quantity"] == 1
    assert [entry["freeze_date"] for entry in result["removed"]] == ["2026-01-01", "2026-06-01"]

    remaining = inventory.list_items(today=TODAY)
    assert len(remaining) == 1
    assert remaining[0]["freeze_date"] == "2026-06-01"
    assert remaining[0]["quantity"] == 1


def test_remove_item_reports_shortfall(tmp_path):
    inventory = make_inventory(tmp_path)
    inventory.add_item("Soup", quantity=2, freeze_date="2026-02-01", today=TODAY)

    result = inventory.remove_item("Soup", quantity=5, today=TODAY)

    assert result["removed_quantity"] == 2
    assert result["shortfall"] == 3
    assert result["remaining_quantity"] == 0
    assert "message" in result
    assert inventory.list_items(today=TODAY) == []


def test_remove_item_rejects_unknown_name(tmp_path):
    inventory = make_inventory(tmp_path)
    with pytest.raises(InventoryError, match="No inventory item"):
        inventory.remove_item("Nothing", today=TODAY)


def test_eat_first_orders_by_freeze_date_and_honours_limit(tmp_path):
    inventory = make_inventory(tmp_path)
    inventory.add_item("Newest", freeze_date="2026-12-01", today=TODAY)
    inventory.add_item("Oldest", freeze_date="2026-01-01", today=TODAY)
    inventory.add_item("Middle", freeze_date="2026-07-01", today=TODAY)

    result = inventory.eat_first(limit=2, today=TODAY)

    assert [item["name"] for item in result] == ["Oldest", "Middle"]
    assert result[0]["age_days"] == 344


@pytest.mark.parametrize("limit", [0, -1, 1.5, True])
def test_eat_first_rejects_bad_limit(tmp_path, limit):
    inventory = make_inventory(tmp_path)
    with pytest.raises(InventoryError, match="limit"):
        inventory.eat_first(limit=limit, today=TODAY)


def test_flag_long_stored_uses_threshold_and_returns_quality_note(tmp_path):
    inventory = make_inventory(tmp_path)
    inventory.add_item("Old fish", freeze_date=(TODAY - timedelta(days=200)).isoformat(), today=TODAY)
    inventory.add_item("Fresh fish", freeze_date=(TODAY - timedelta(days=10)).isoformat(), today=TODAY)

    result = inventory.flag_long_stored(today=TODAY)

    assert result["threshold_days"] == DEFAULT_LONG_STORED_DAYS
    assert result["count"] == 1
    assert result["items"][0]["name"] == "Old fish"
    assert "not food-safety advice" in result["note"]

    custom = inventory.flag_long_stored(days=5, today=TODAY)
    assert custom["count"] == 2


def test_flag_long_stored_rejects_negative_days(tmp_path):
    inventory = make_inventory(tmp_path)
    with pytest.raises(InventoryError, match="days"):
        inventory.flag_long_stored(days=-1, today=TODAY)


def test_export_json_returns_and_writes_valid_payload(tmp_path):
    inventory = make_inventory(tmp_path)
    inventory.add_item("Berries", quantity=3, unit="bags", freeze_date="2026-08-01", today=TODAY)
    destination = tmp_path / "exports" / "freezer.json"

    result = inventory.export_json(output_path=str(destination))

    assert result["path"] == str(destination)
    assert result["item_count"] == 1
    parsed = json.loads(result["json"])
    assert parsed["version"] == 1
    assert parsed["items"][0]["name"] == "Berries"
    assert json.loads(destination.read_text()) == parsed


def test_export_without_path_does_not_write(tmp_path):
    inventory = make_inventory(tmp_path)
    inventory.add_item("Corn", freeze_date="2026-08-01", today=TODAY)

    result = inventory.export_json()

    assert result["path"] is None
    assert json.loads(result["json"])["items"][0]["name"] == "Corn"
    assert (tmp_path / "inventory.json").exists()


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"name": "  "}, "name"),
        ({"name": "Beef", "quantity": 0}, "quantity"),
        ({"name": "Beef", "quantity": -2}, "quantity"),
        ({"name": "Beef", "quantity": "two"}, "quantity"),
        ({"name": "Beef", "freeze_date": "2026-13-40"}, "freeze_date"),
        ({"name": "Beef", "freeze_date": "not a date"}, "freeze_date"),
        ({"name": "Beef", "freeze_date": "2026-12-12"}, "future"),
    ],
)
def test_add_item_validates_inputs(tmp_path, kwargs, message):
    inventory = make_inventory(tmp_path)
    with pytest.raises(InventoryError, match=message):
        inventory.add_item(today=TODAY, **kwargs)


def test_corrupt_file_is_reported_and_left_alone(tmp_path):
    path = tmp_path / "inventory.json"
    path.write_text("{not json", encoding="utf-8")

    inventory = Inventory(path)
    with pytest.raises(InventoryError, match="Could not read inventory file"):
        inventory.list_items(today=TODAY)
    assert path.read_text(encoding="utf-8") == "{not json"


def test_unsupported_schema_version_is_rejected(tmp_path):
    path = tmp_path / "inventory.json"
    path.write_text(json.dumps({"version": 99, "items": []}), encoding="utf-8")

    with pytest.raises(InventoryError, match="Unsupported inventory schema"):
        Inventory(path).list_items(today=TODAY)


def test_invalid_stored_item_is_rejected(tmp_path):
    path = tmp_path / "inventory.json"
    path.write_text(
        json.dumps(
            {
                "version": 1,
                "items": [
                    {
                        "name": "Ice cream",
                        "quantity": 1,
                        "freeze_date": "not-a-date",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(InventoryError, match="freeze_date"):
        Inventory(path).list_items(today=TODAY)


def test_default_path_uses_environment_override(tmp_path, monkeypatch):
    target = tmp_path / "custom" / "freezer.json"
    monkeypatch.setenv("FREEZER_INVENTORY_PATH", str(target))
    assert default_path() == target


def test_save_creates_parent_directories(tmp_path):
    inventory = Inventory(tmp_path / "deep" / "nested" / "inventory.json")
    inventory.add_item("Chicken", freeze_date="2026-10-01", today=TODAY)
    assert (tmp_path / "deep" / "nested" / "inventory.json").exists()


def test_empty_inventory_lists_nothing(tmp_path):
    assert make_inventory(tmp_path).list_items(today=TODAY) == []
    assert not (tmp_path / "inventory.json").exists()
