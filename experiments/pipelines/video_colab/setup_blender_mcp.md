# Setup Guide: `blender-mcp` ↔ Blender 5.3.1 + Antigravity/Gemini

Verified against the local clone at `experiments/tools/blender-mcp` (`mcp-for-blender` v2.7.0, addon v2.11) and Blender **5.3.1** (`/usr/bin/blender`).

## Why this works cleanly here
- `uvx` is already installed at `/home/simon/.local/bin/uvx` (`uv 0.14.0`).
- `blender-mcp/addon.py` v2.11 explicitly supports **Blender 5.3+** (including slotted actions and native `.spz` Gaussian splat import).
- Neither `~/.config/blender/5.3/scripts/addons/` nor `~/.gemini/antigravity/mcp_config.json` exists yet, so there are no conflicting configs to overwrite.

---

## Option A — Recommended: Automated setup (one command)

```bash
uvx --refresh-package mcp-for-blender mcp-for-blender@latest setup
```

When prompted, select **Antigravity**. This adds the `blender` entry to Antigravity's MCP config (saving a `.bak` if one exists) and installs/enables the addon in Blender 5.3.

---

## Option B — Manual setup (exact config snippet)

### 1. Install the Blender addon into Blender 5.3.1

Using the CLI:
```bash
uvx mcp-for-blender install-addon
```

Or copy the already-cloned addon directly (zero PyPI download for the addon file):
```bash
mkdir -p ~/.config/blender/5.3/scripts/addons
cp /run/media/simon/Dunderdisken/Programmering/Anime/experiments/tools/blender-mcp/addon.py \
   ~/.config/blender/5.3/scripts/addons/blender_mcp.py
```

Then in **Blender 5.3.1**:
1. Open **Edit → Preferences → Add-ons**.
2. Search for **MCP for Blender** and enable **Interface: MCP for Blender**.
3. Press **`N`** in the 3D Viewport → open the **MCP for Blender** sidebar tab → verify/click **Start MCP Server** (default `localhost:9876`).

### 2. Wire into Antigravity (`~/.gemini/antigravity/mcp_config.json`)

Create or merge this into `~/.gemini/antigravity/mcp_config.json` (note: Antigravity 2.0 may also check `~/.gemini/config/mcp_config.json` — `setup_cli.py` detects whichever directory is active):

```json
{
  "mcpServers": {
    "blender-mcp": {
      "command": "uvx",
      "args": ["mcp-for-blender"],
      "env": {
        "BLENDER_HOST": "localhost",
        "BLENDER_PORT": "9876"
      }
    }
  }
}
```

> **Note:** To run strictly from the local clone instead of PyPI, replace `"args"` with:
> `["--from", "/run/media/simon/Dunderdisken/Programmering/Anime/experiments/tools/blender-mcp", "mcp-for-blender"]`

### 3. Restart & Verify
1. Fully quit and reopen **Antigravity**.
2. Open **Blender 5.3.1** (confirm **MCP for Blender** server is listening on port `9876`).
3. Ask Gemini in Antigravity: *"Inspect the current Blender scene and list all objects and lights."*

### Gotchas
- Run **only one** MCP client connected to Blender port `9876` at a time.
- Do **not** install `nanolize` and `blender-mcp` into the same Python venv (`nanolize` requires `mcp>=2.3,<3`, while `blender-mcp` requires `mcp>=1.26.0,<2`). Using `uvx` keeps `blender-mcp` isolated automatically.
- To disable the daily PyPI update check in `blender-mcp`, add `"BLENDERMCP_NO_UPDATE_CHECK": "1"` to the `env` block above.
