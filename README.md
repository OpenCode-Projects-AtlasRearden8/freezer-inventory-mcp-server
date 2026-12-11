# Freezer Inventory MCP Server

A small, local-first [Model Context Protocol](https://modelcontextprotocol.io) server for keeping track of frozen food. Add items with freeze dates and quantities, remove them as they are used, see what to eat first, flag food that has been stored a long time, and export everything as JSON.

It is built for the real household problem of buying frozen food on sale, pushing it to the back of the freezer, and finding it a year later. No account, no cloud, no network calls, and no API keys. Everything lives in one plain JSON file on your computer.

> Storage-time flags are gentle quality reminders, not food-safety advice. Check each item and use your own judgement.

Made by [Asdale Dynamics, LLC](https://dylanasdale.github.io).

## What it does

The server exposes six MCP tools:

| Tool | What it does |
| --- | --- |
| `add_item` | Add food with a name, quantity, unit, freeze date, and optional note. |
| `remove_item` | Remove a quantity by name, using the oldest packages first. |
| `list_items` | List everything, oldest freeze date first, with age in days. |
| `eat_first` | Return the oldest items (default 10) so they get used next. |
| `flag_long_stored` | Flag items stored at least N days (default 180). |
| `export_json` | Return the full inventory as JSON and optionally write it to a file. |

Data is validated on load. Bad dates, non-positive quantities, corrupt files, and unknown schema versions produce clear errors instead of silent data loss. Writes are atomic, so an interrupted save will not leave a half-written inventory.

## Requirements

- Python 3.10 or newer
- The MCP Python SDK (`mcp` 2.3 or newer)

The project has been tested with Python 3.13 and `mcp` 2.3.0.

## Usage

### 1. Install

From this folder:

```bash
cd freezer-inventory-mcp-server
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

On Windows, activate the virtual environment with:

```bat
.venv\Scripts\activate
```

### 2. Run the tests

The suite is offline and uses only temporary files:

```bash
python3 -m pytest
```

### 3. Try the human-friendly CLI

The CLI reads and writes the same JSON file as the MCP server. It is handy for a quick look or for adding the first few items before connecting an AI assistant.

```bash
python3 -m freezer_inventory_mcp.cli add "Ground beef" --quantity 2 --unit lb --freeze-date 2026-10-01 --notes "sale pack"
python3 -m freezer_inventory_mcp.cli add "Peas" --quantity 1 --unit bag --freeze-date 2026-11-20
python3 -m freezer_inventory_mcp.cli list
python3 -m freezer_inventory_mcp.cli eat-first --limit 5
python3 -m freezer_inventory_mcp.cli long-stored --days 180
python3 -m freezer_inventory_mcp.cli remove "Ground beef" --quantity 1
python3 -m freezer_inventory_mcp.cli export --output freezer-export.json
```

To use a specific inventory file, put `--path` before the command:

```bash
python3 -m freezer_inventory_mcp.cli --path ./freezer.json list
```

### 4. Connect it to an MCP client

Add this to your MCP client configuration. Replace `/absolute/path/to/freezer-inventory-mcp-server` with the real path to this folder. Using an absolute path avoids surprises when the client starts the server from another directory.

```json
{
  "mcpServers": {
    "freezer-inventory": {
      "command": "python3",
      "args": [
        "-m",
        "freezer_inventory_mcp.server"
      ],
      "cwd": "/absolute/path/to/freezer-inventory-mcp-server",
      "env": {
        "FREEZER_INVENTORY_PATH": "/absolute/path/to/freezer-inventory.json"
      }
    }
  }
}
```

If you installed the package into a virtual environment, point `command` at that environment's Python, for example `/absolute/path/to/freezer-inventory-mcp-server/.venv/bin/python3`.

Start the server manually to check that it launches:

```bash
python3 -m freezer_inventory_mcp.server
```

It waits quietly on stdin for MCP messages. That is expected for a stdio server; your MCP client normally starts it for you.

### 5. Example conversation

Once connected, you can ask your assistant things like:

- "Add two pounds of ground beef to the freezer, frozen today."
- "What should we eat first?"
- "Flag anything that has been in the freezer for more than six months."
- "We used one bag of peas. Take it off the list."
- "Export the freezer inventory to `~/Documents/freezer.json`."

The assistant calls the tools and reports back. You stay in control of what gets added or removed.

## Where the data lives

By default the inventory is stored at:

```text
~/.freezer-inventory.json
```

Set `FREEZER_INVENTORY_PATH` to use a different file:

```bash
export FREEZER_INVENTORY_PATH="$HOME/Documents/freezer.json"
```

The CLI also accepts `--path`. The MCP server reads the environment variable each time it opens the inventory.

## Inventory format

The file is deliberately simple and portable:

```json
{
  "version": 1,
  "items": [
    {
      "id": "7f8c2d1e4b6a4c3d9e0f1a2b3c4d5e6f",
      "name": "Ground beef",
      "quantity": 2,
      "unit": "lb",
      "freeze_date": "2026-10-01",
      "notes": "sale pack",
      "added_at": "2026-10-01"
    }
  ]
}
```

- `quantity` is a positive number. Whole numbers are shown without a decimal.
- `freeze_date` and `added_at` use `YYYY-MM-DD`.
- `id` is generated automatically.
- Exports use the same schema, so an exported file can be copied back into place as the live inventory.

You can edit the file by hand while the server is not running. Keep the schema valid, or the next load will report the problem instead of guessing.

## How removal works

When you remove an item by name, matching is case-insensitive. If several packages share that name, the oldest freeze date goes first. If you ask for more than is available, the server removes everything that matches and reports the shortfall, so you can correct the count instead of wondering where the extra went.

## Development

Run the tests with:

```bash
python3 -m pytest
```

The integration tests launch the real stdio server in a subprocess, perform the MCP initialization handshake, list tools, and call them through JSON-RPC. No network access is required.

Project layout:

```text
freezer_inventory_mcp/
  core.py       inventory logic and JSON storage
  server.py     stdio MCP server and tools
  cli.py        optional command-line helper
tests/
  test_core.py                 unit tests
  test_server_integration.py   real stdio JSON-RPC tests
```

## Privacy and safety

- No network requests, telemetry, accounts, or API keys.
- No food-safety determinations. The long-storage flag is a quality reminder only.
- No personal data is bundled with the project. Your inventory stays in the file you choose.

## License

MIT. See [LICENSE](LICENSE).

Copyright (c) 2026 Asdale Dynamics, LLC.
