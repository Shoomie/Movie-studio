# Local Audit: `experiments/tools/iki`

Factual audit of the local `iki` checkout at `/run/media/simon/Dunderdisken/Programmering/Anime/experiments/tools/iki`.

## 1. Environment Compatibility

| Check | Requirement (`package.json`) | Local System | Status |
|---|---|---|---|
| Node.js | `>=22.13.0` | `v22.14.0` (linux x64) | ✅ Compatible |
| Package manager | `pnpm >=11.0.0` (`pnpm@11.25.0`) | Not installed on `PATH` (no `corepack` either) | ⚠️ Needs `pnpm` to build from source |
| Browser (for pose renders) | Chrome / Edge / Chromium | `/usr/bin/chromium` | ✅ Found |
| Local build artifacts | `node_modules/` & `packages/*/dist/` | Missing (`NO_NODE_MODULES`, `NO_MCP_DIST`) | ⚠️ Not built yet |

## 2. Package Entrypoints

Workspace monorepo under `packages/`:

- **`@ikijs/format`** (`0.16.1`) — `.iki` JSON schema, types, loader, validator (`dist/index.{js,mjs,d.ts}`). Zero runtime dependencies.
- **`@ikijs/editor`** (`0.57.0`) — DOM-free headless editing core and auto-rigger (`dist/index.{js,mjs,d.ts}`). Depends only on `@ikijs/format`.
- **`@ikijs/engine`** (`0.17.0`) — WebGL2 browser runtime (`dist/index.{js,mjs,d.ts}`). Depends only on `@ikijs/format`.
- **`@ikijs/mcp`** (`0.62.0`) — Stdio MCP server (`bin: { "iki-mcp": "dist/cli.js" }`) using `StdioServerTransport`. Depends on `@ikijs/editor`, `@ikijs/format`, `@modelcontextprotocol/sdk`, `sharp`, and `zod`.

### Plugin MCP config (`plugin/.mcp.json`)

```json
{
  "mcpServers": {
    "iki": {
      "command": "npx",
      "args": ["-y", "@ikijs/mcp@^0.62.0"],
      "env": {
        "IKI_PLUGIN": "iki@0.71.1"
      }
    }
  }
}
```

### 15 Registered MCP Tools (`packages/mcp/src/server.ts`)

1. `validate_iki`
2. `describe_iki`
3. `list_standard_parameters`
4. `describe_rig_plan`
5. `auto_rig_from_layers`
6. `render_rig_plan_ladder`
7. `compose_layers_from_parts`
8. `measure_layers`
9. `measure_turn_reference`
10. `render_poses`
11. `probe_rig`
12. `view_illustration_grid`
13. `cut_layers_from_illustration`
14. `merge_generated_layer`
15. `lift_eye_set`

## 3. Offline & Paid API Key Reality

- **`@ikijs/mcp` itself is 100% offline and requires NO paid API keys.** Grepping `packages/mcp/src/` for `GEMINI`, `API_KEY`, `fetch(`, `openai`, `anthropic`, and `nano` returns **zero matches**. All layer measurement, landmark cutting, auto-rigging, `.iki` validation, and headless Chromium pose rendering run locally.
- **Paid API calls live only in optional plugin helper scripts:**
  - `plugin/skills/iki-create-image/decompose-layers.mjs` — uses `MODEL = "gemini-nano-banana-3"` and reads `GEMINI_API_KEY` (~US$0.40/request per `plugin/README.md`).
  - `plugin/skills/iki-create-image/codex.sh` — invokes Codex CLI's image tool (`gpt-6-luna`) or `OPENAI_API_KEY`.
- **€0 alternative documented by `iki`:** Either hand-supply separated RGBA PNG/PSD layers, use landmark cutting (`view_illustration_grid` + `cut_layers_from_illustration`) for a bust, or use the Gemini web app with the prompts emitted by `iki-import-illustration` (`layers.md` / `face-features.md`).

## 4. Exact Steps to Plug a Nano Banana 3 Layered Character Sheet into `iki` (Sundsvall Future)

1. **Enable `@ikijs/mcp` locally** (pick one):
   - Via npm (no local build needed, needs internet once): `npx -y @ikijs/mcp@^0.62.0`
   - From local checkout (offline after install): install `pnpm@11.x`, run `pnpm install && pnpm build` inside `experiments/tools/iki/`, then run `node packages/mcp/dist/cli.js`.
2. **Prepare front-facing Sundsvall Future protagonist plate** (bust/waist-up with neutral open eyes and calm mouth on clean background; recommended over the emotional couch plate `00_protagonist_human_swedish_man.jpg` so tears/couch aren't baked into the rig).
3. **Generate or supply separated layers:**
   - *Option A (API):* Run `node plugin/skills/iki-create-image/decompose-layers.mjs --check`, then decompose the plate with `GEMINI_API_KEY` set (`gemini-nano-banana-3`).
   - *Option B (€0):* Feed the plate into Gemini web / NB3 using the 4–5 prompts in `plugin/skills/iki-import-illustration/layers.md` (and optional 6 face-feature prompts in `face-features.md`), saving clean role-named PNGs (`back_hair`, `head_base`, `eye_L`/`eye_R`, `brow_L`/`brow_R`, `mouth`, `front_hair`, `body`, etc.).
4. **Compose, measure, and auto-rig locally via MCP (offline):**
   - Call `compose_layers_from_parts` (or `view_illustration_grid` → `cut_layers_from_illustration`).
   - Run `measure_layers` to verify geometry/overlap issues before rigging.
   - Run `auto_rig_from_layers` to emit `protagonist.iki` (plain JSON with embedded textures).
   - Verify visually via `render_poses` and `probe_rig` (uses local `/usr/bin/chromium`).
5. **Drive at 12 fps inside `composite_60env_12char.py`:**
   - Load `protagonist.iki` in headless Chromium / Playwright with `@ikijs/engine` (`IkiPlayer` + `IkiMotion`), stepping `StandardParameter.MouthOpen` from `act4_c1_mouth_cues.json` at `12 fps` with transparent canvas background, export RGBA PNG cels, and feed directly into this compositor over native 4K60 Blender Stora Torget backgrounds.
