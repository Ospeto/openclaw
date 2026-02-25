# Telegram Mini App Migration Plan: Nanobot → OpenClaw

## Overview

Migrate the **Digivice Telegram Web App (TWA)** from `nanobot/daemon/` to `openclaw/skills/digimon-partner/server/`, making it run alongside the existing MCP server as a dual-mode server (MCP + HTTP).

---

## Source Files (Nanobot)

| File                                     | Purpose                                            | Lines     |
| ---------------------------------------- | -------------------------------------------------- | --------- |
| `nanobot/daemon/main.py`                 | FastAPI server with all `/twa/api/*` endpoints     | 655       |
| `nanobot/daemon/twa.py`                  | Telegram initData HMAC validation                  | 31        |
| `nanobot/daemon/static/index.html`       | Full Digivice UI (HTML/CSS/JS, self-contained)     | 1403      |
| `nanobot/daemon/static/*.png`            | Digivice hardware renders (casing, buttons, views) | ~30 files |
| `nanobot/daemon/static/models/digivice/` | 3D model files (.dae) + textures                   | ~20 files |

## Target Location (OpenClaw)

```
skills/digimon-partner/server/
├── mcp_server.py          # EXISTING - MCP tools (feed, play, heal, tasks)
├── http_server.py         # NEW - FastAPI HTTP server for TWA endpoints
├── twa.py                 # NEW - Telegram initData validation (copy from nanobot)
├── static/                # NEW - copy entire nanobot/daemon/static/ directory
│   ├── index.html         # Digivice UI (with API URL updates)
│   ├── *.png              # Digivice renders
│   └── models/            # 3D model assets
└── src/game/              # EXISTING - game logic already migrated
```

---

## Step-by-Step Implementation

### Step 1: Copy Static Assets

Copy the entire `static/` directory from nanobot daemon to the skill server:

```bash
cp -r /Users/macbookair/Digimon_Brain_Branch/nanobot/nanobot/daemon/static \
      /Users/macbookair/OpenClaw_Digimon/openclaw/skills/digimon-partner/server/static
```

### Step 2: Copy TWA Validation Module

Copy `twa.py` (Telegram HMAC validation):

```bash
cp /Users/macbookair/Digimon_Brain_Branch/nanobot/nanobot/daemon/twa.py \
   /Users/macbookair/OpenClaw_Digimon/openclaw/skills/digimon-partner/server/twa.py
```

### Step 3: Create `http_server.py`

Create a new FastAPI app at `skills/digimon-partner/server/http_server.py`.

This file should:

1. **Import from the existing game modules** (same as `mcp_server.py` does):

   ```python
   from src.game import state, shop
   from src.game.database import SessionLocal, init_db
   from src.game.assets import AssetManager
   from twa import validate_telegram_init_data
   ```

2. **Copy ALL endpoint functions** from `nanobot/daemon/main.py` (lines 49-655):
   - `GET /` → serve `index.html`
   - `POST /twa/api/vitals` → get active Digimon stats
   - `POST /twa/api/tasks` → list pending tasks
   - `POST /twa/api/tasks/{task_id}/complete` → complete a task (triggers combat)
   - `POST /twa/api/evolution_tree` → evolution tree data
   - `POST /twa/api/hatch` → hatch Digitama based on weather + time
   - `GET /twa/api/sprite/{name}` → proxy Digimon sprite from AssetManager cache
   - `POST /twa/api/action` → feed/play/clean/buy_egg actions
   - `POST /twa/api/roster` → list team roster
   - `POST /twa/api/roster/select` → switch active partner
   - `POST /twa/api/farm` → list DigiFarm
   - `POST /twa/api/incubator` → list incubator eggs
   - `POST /twa/api/transfer` → move Digimon between locations
   - `POST /twa/api/inventory` → get items/bits/crests
   - `GET /health` → health check

3. **Fix import paths** — replace all `from nanobot.game.*` with `from src.game.*`:
   - `from nanobot.game.models import ...` → `from src.game.models import ...`
   - `from nanobot.game.combat import ...` → `from src.game.combat import ...`
   - `from nanobot.game.encyclopedia import ...` → `from src.game.encyclopedia import ...`
   - `from nanobot.game.evolution import ...` → `from src.game.evolution import ...`
   - `from nanobot.game.weather import ...` → `from src.game.weather import ...`
   - `from nanobot.game.notion_api import ...` → `from src.game.notion_api import ...`
   - `from nanobot.game.google_api import ...` → `from src.game.google_api import ...`
   - `from nanobot.daemon.twa import ...` → `from twa import ...`

4. **Add the background sync loop** (lifespan context manager from `main.py` lines 17-40)

5. **Mount static files**:

   ```python
   static_dir = os.path.join(os.path.dirname(__file__), "static")
   app.mount("/static", StaticFiles(directory=static_dir), name="static")
   ```

6. **Add CORS middleware** (needed for Telegram Mini App):
   ```python
   from fastapi.middleware.cors import CORSMiddleware
   app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
   ```

### Step 4: Modify `mcp_server.py` to Also Start HTTP Server

Update `mcp_server.py` so it runs BOTH the MCP server (stdio) AND the FastAPI HTTP server on a configurable port.

At the bottom of `mcp_server.py`, replace:

```python
if __name__ == "__main__":
    asyncio.run(init_db())
    mcp.run("stdio")
```

With:

```python
import threading
import uvicorn

def start_http_server():
    from http_server import app
    port = int(os.environ.get("DIGIMON_HTTP_PORT", "8321"))
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info")

if __name__ == "__main__":
    asyncio.run(init_db())

    # Start HTTP server in background thread
    http_thread = threading.Thread(target=start_http_server, daemon=True)
    http_thread.start()

    # Run MCP server in main thread (stdio)
    mcp.run("stdio")
```

**Alternative approach** (simpler, recommended): Instead of threading, create a separate entry point:

```bash
# MCP mode (called by OpenClaw skill):
uv run mcp_server.py

# HTTP mode (for Telegram Mini App):
uv run http_server.py
```

And add to `http_server.py`:

```python
if __name__ == "__main__":
    import uvicorn
    asyncio.run(init_db())
    port = int(os.environ.get("DIGIMON_HTTP_PORT", "8321"))
    uvicorn.run(app, host="0.0.0.0", port=port)
```

### Step 5: Add `uvicorn` to Dependencies

Update `skills/digimon-partner/server/pyproject.toml` to add `uvicorn` and `fastapi`:

```toml
dependencies = [
    # ... existing deps ...
    "fastapi>=0.115.0",
    "uvicorn>=0.32.0",
]
```

### Step 6: Update `index.html` API URLs

The nanobot `index.html` uses relative URLs (`/twa/api/vitals`, etc.) which assume the FastAPI server is the root. Since we're running the HTTP server on its own port (e.g., 8321), the frontend needs to know the base URL.

**Option A (recommended):** Keep relative URLs — they'll work as-is since the HTTP server will be the root of port 8321.

**Option B:** If proxying through OpenClaw gateway, we need to prefix URLs. For now, **Option A** is simpler.

The only change needed in `index.html` is the sprite URL on line 1172:

```javascript
// OLD (uses external API):
img.src =
  d.active_digimon.sprite.replace("/twa/api/sprite/", "https://digi-api.com/images/digimon/w/") +
  ".png";

// NEW (use local proxy):
img.src = d.active_digimon.sprite;
```

This ensures sprites are served from the local AssetManager cache instead of hitting the external API.

### Step 7: Check Missing Game Modules

The HTTP server imports these modules that may not be in the MCP server's `src/game/` yet:

| Module                  | Purpose                                                                                       | Status                               |
| ----------------------- | --------------------------------------------------------------------------------------------- | ------------------------------------ |
| `src.game.state`        | `get_active_digimon()`, `set_active_digimon()`, `feed_digimon()`, `get_or_create_inventory()` | ✅ Should exist (used by MCP server) |
| `src.game.models`       | `DigimonState`, `TaskSyncState`, `EvolutionRule`, `Inventory`                                 | ✅ Should exist                      |
| `src.game.database`     | `SessionLocal`, `init_db`                                                                     | ✅ Should exist                      |
| `src.game.assets`       | `AssetManager.get_sprite_path()`                                                              | ⚠️ Check if migrated                 |
| `src.game.combat`       | `Enemy`, `resolve_combat()`                                                                   | ⚠️ Check if migrated                 |
| `src.game.encyclopedia` | `Digipedia.get_digimon_info()`                                                                | ⚠️ Check if migrated                 |
| `src.game.evolution`    | `hatch_digitama()`, `generate_evolution_conditions()`                                         | ⚠️ Check if migrated                 |
| `src.game.weather`      | `get_weather_condition()`                                                                     | ⚠️ Check if migrated                 |
| `src.game.sync`         | `SyncManager`                                                                                 | ✅ Should exist                      |
| `src.game.shop`         | `buy_item()`, `SHOP_CATALOG`                                                                  | ✅ Should exist                      |
| `src.game.notion_api`   | `NotionIntegration`                                                                           | ✅ Should exist                      |
| `src.game.google_api`   | `GoogleIntegration`                                                                           | ✅ Should exist                      |

**Action**: Check `skills/digimon-partner/server/src/game/` for the ⚠️ modules. If missing, copy them from:

```
/Users/macbookair/Digimon_Brain_Branch/nanobot/nanobot/game/
```

The specific files to check:

```bash
ls skills/digimon-partner/server/src/game/
# Should contain: assets.py, combat.py, encyclopedia.py, evolution.py, weather.py
```

If missing, copy each one and update internal imports from `nanobot.game.*` to relative imports.

### Step 8: Configure Telegram Bot Menu Button

Set the Telegram bot's menu button to point to the Mini App URL.

Using the Telegram Bot API:

```bash
curl -X POST "https://api.telegram.org/bot<BOT_TOKEN>/setChatMenuButton" \
  -H "Content-Type: application/json" \
  -d '{
    "menu_button": {
      "type": "web_app",
      "text": "Digivice",
      "web_app": {
        "url": "https://<YOUR_PUBLIC_URL>:8321/"
      }
    }
  }'
```

**Note:** Telegram Mini Apps require HTTPS. For local dev, you can use:

- `ngrok http 8321` to get a temporary HTTPS URL
- Or configure a reverse proxy with SSL

### Step 9: Sync to Managed Skills Directory

After all changes, sync to the managed skills directory:

```bash
cp -r skills/digimon-partner ~/.openclaw/skills/digimon-partner
```

### Step 10: Test

1. **Start the HTTP server**:

   ```bash
   cd skills/digimon-partner/server
   uv run http_server.py
   ```

2. **Open browser** to `http://localhost:8321/` — should see the Digivice UI

3. **Verify endpoints**:

   ```bash
   # Health check
   curl http://localhost:8321/health

   # Get vitals (dev mode)
   curl -X POST http://localhost:8321/twa/api/vitals \
     -H "Content-Type: application/json" \
     -d '{"initData": "dummy"}'
   ```

4. **Test in Telegram** (requires HTTPS):
   - Start ngrok: `ngrok http 8321`
   - Set menu button URL to ngrok HTTPS URL
   - Open from Telegram bot

---

## Architecture Diagram

```
┌─────────────────────────────────────────────────────┐
│                   OpenClaw Gateway                   │
│                  (port 18789, Node.js)                │
│                                                      │
│  ┌──────────────┐    ┌───────────────────────────┐  │
│  │  Canvas UI    │    │   Digimon Overlay         │  │
│  │  (a2ui.ts)   │    │   (digimon-overlay.ts)    │  │
│  └──────────────┘    └───────────────────────────┘  │
│                                                      │
│  Skill: digimon-partner (MCP via stdio)             │
│  └─► mcp_server.py → feed, play, heal, tasks        │
└─────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────┐
│          Digimon HTTP Server (port 8321)             │
│              (FastAPI, Python, uvicorn)               │
│                                                      │
│  ┌──────────────┐    ┌───────────────────────────┐  │
│  │  GET /        │    │  /twa/api/*              │  │
│  │  Digivice     │    │  vitals, tasks, roster,  │  │
│  │  index.html   │    │  farm, hatch, evolve,    │  │
│  │              │    │  action, inventory       │  │
│  └──────────────┘    └───────────────────────────┘  │
│                                                      │
│  Serves: /static/* (digivice renders, 3D models)    │
│  Uses: src/game/* (shared game DB + logic)          │
└─────────────────────────────────────────────────────┘

              ▲
              │ HTTPS (via ngrok or reverse proxy)
              │
    ┌─────────┴─────────┐
    │ Telegram Mini App  │
    │  (TWA WebApp)     │
    └───────────────────┘
```

---

## Environment Variables Needed

| Variable             | Purpose                              | Default              |
| -------------------- | ------------------------------------ | -------------------- |
| `DIGIMON_HTTP_PORT`  | Port for the HTTP server             | `8321`               |
| `TELEGRAM_BOT_TOKEN` | For TWA HMAC validation              | `dummy` (dev bypass) |
| `ENV`                | Set to `dev` to bypass Telegram auth | `dev`                |
| `NOTION_API_KEY`     | For Notion task sync                 | (optional)           |

---

## Estimated Work

| Step                          | Time        |
| ----------------------------- | ----------- |
| 1-2: Copy static + twa.py     | 2 min       |
| 3: Create http_server.py      | 15 min      |
| 4: Wire up MCP + HTTP         | 5 min       |
| 5: Add dependencies           | 2 min       |
| 6: Update index.html          | 2 min       |
| 7: Check/copy missing modules | 10 min      |
| 8: Telegram bot config        | 5 min       |
| 9-10: Sync + test             | 5 min       |
| **Total**                     | **~45 min** |
