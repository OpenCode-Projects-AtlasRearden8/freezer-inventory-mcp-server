from __future__ import annotations

import json
import os
import select
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


class MCPClient:
    def __init__(self, inventory_path: Path) -> None:
        env = os.environ.copy()
        env["FREEZER_INVENTORY_PATH"] = str(inventory_path)
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "freezer_inventory_mcp.server"],
            cwd=str(ROOT),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            env=env,
        )
        self._next_id = 1

    def send(self, message: dict) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps(message) + "\n")
        self.proc.stdin.flush()

    def read(self, timeout: float = 15.0) -> dict:
        assert self.proc.stdout is not None
        deadline = time.monotonic() + timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AssertionError(
                    "Timed out waiting for MCP response.\nstderr:\n" + self.stderr()
                )
            ready, _, _ = select.select([self.proc.stdout], [], [], remaining)
            if not ready:
                raise AssertionError(
                    "Timed out waiting for MCP response.\nstderr:\n" + self.stderr()
                )
            line = self.proc.stdout.readline()
            if not line:
                raise AssertionError("MCP server closed stdout.\nstderr:\n" + self.stderr())
            line = line.strip()
            if not line:
                continue
            return json.loads(line)

    def stderr(self) -> str:
        if self.proc.stderr is None:
            return ""
        if self.proc.poll() is None:
            return "(server still running)"
        return self.proc.stderr.read()

    def request(self, method: str, params: dict | None = None) -> dict:
        request_id = self._next_id
        self._next_id += 1
        payload = {"jsonrpc": "2.0", "id": request_id, "method": method}
        if params is not None:
            payload["params"] = params
        self.send(payload)
        while True:
            message = self.read()
            if message.get("id") == request_id:
                return message

    def notify(self, method: str, params: dict | None = None) -> None:
        payload = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = params
        self.send(payload)

    def call(self, name: str, arguments: dict | None = None) -> dict:
        return self.request("tools/call", {"name": name, "arguments": arguments or {}})

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)


@pytest.fixture()
def client(tmp_path):
    instance = MCPClient(tmp_path / "inventory.json")
    try:
        response = instance.request(
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "pytest", "version": "1.0"},
            },
        )
        assert "result" in response, response
        instance.notify("notifications/initialized")
        yield instance
    finally:
        instance.close()


def payload(response: dict) -> dict | list:
    assert "result" in response, response
    content = response["result"]["content"]
    assert content and content[0]["type"] == "text"
    return json.loads(content[0]["text"])


def test_tools_list_exposes_the_documented_tools(client):
    response = client.request("tools/list")
    assert "result" in response, response
    tools = {tool["name"]: tool for tool in response["result"]["tools"]}

    assert set(tools) == {
        "add_item",
        "remove_item",
        "list_items",
        "eat_first",
        "flag_long_stored",
        "export_json",
    }
    assert tools["add_item"]["inputSchema"]["required"] == ["name"]
    assert "quantity" in tools["add_item"]["inputSchema"]["properties"]
    assert "freeze_date" in tools["add_item"]["inputSchema"]["properties"]


def test_add_list_eat_flag_remove_export_workflow(client, tmp_path):
    today = date.today()
    old_date = (today - timedelta(days=220)).isoformat()
    new_date = (today - timedelta(days=5)).isoformat()

    added = payload(
        client.call(
            "add_item",
            {
                "name": "Ground beef",
                "quantity": 2,
                "unit": "lb",
                "freeze_date": old_date,
                "notes": "sale pack",
            },
        )
    )
    assert added["name"] == "Ground beef"
    assert added["quantity"] == 2
    assert added["unit"] == "lb"

    payload(
        client.call(
            "add_item",
            {"name": "Peas", "quantity": 1, "unit": "bag", "freeze_date": new_date},
        )
    )

    listed = payload(client.call("list_items"))
    assert [item["name"] for item in listed] == ["Ground beef", "Peas"]
    assert listed[0]["age_days"] == 220

    first = payload(client.call("eat_first", {"limit": 1}))
    assert [item["name"] for item in first] == ["Ground beef"]

    flagged = payload(client.call("flag_long_stored", {"days": 180}))
    assert flagged["count"] == 1
    assert flagged["items"][0]["name"] == "Ground beef"
    assert "not food-safety advice" in flagged["note"]

    removed = payload(client.call("remove_item", {"name": "ground beef", "quantity": 1}))
    assert removed["removed_quantity"] == 1
    assert removed["remaining_quantity"] == 1

    destination = tmp_path / "export.json"
    exported = payload(client.call("export_json", {"output_path": str(destination)}))
    assert exported["item_count"] == 2
    assert exported["path"] == str(destination)
    written = json.loads(destination.read_text(encoding="utf-8"))
    assert [item["name"] for item in written["items"]] == ["Ground beef", "Peas"]


def test_invalid_tool_input_returns_mcp_error(client):
    response = client.call(
        "add_item",
        {"name": "Future food", "freeze_date": "2999-01-01"},
    )
    assert "result" in response, response
    result = response["result"]
    assert result.get("isError") is True
    assert "future" in result["content"][0]["text"]


def test_unknown_tool_returns_mcp_error(client):
    response = client.call("does_not_exist")
    assert "error" in response or response.get("result", {}).get("isError") is True
