"""Freezer inventory MCP server package."""

from .core import Inventory, InventoryError, default_path

__all__ = ["Inventory", "InventoryError", "default_path"]
__version__ = "1.0.0"
