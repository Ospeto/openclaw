import asyncio
import os
from contextlib import asynccontextmanager
from io import BytesIO

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from twa import validate_telegram_init_data
from src.game import state
from src.game.assets import AssetManager
from src.game.database import SessionLocal, init_db
from src.game.sync import SyncManager


async def background_sync_loop():
    manager = SyncManager()
    await manager.run_sync_loop()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Initialize DB
    await init_db()

    # Startup: Start Background Sync Loop
    async def _safe_sync_loop():
        try:
            await background_sync_loop()
        except asyncio.CancelledError:
            pass
        except Exception as e:
            # Simple print since logger isn't configured in main.py yet
            print(f"Background sync loop crashed: {e}")

    task = asyncio.create_task(_safe_sync_loop())
    yield
    # Shutdown: Clean up task
    task.cancel()


app = FastAPI(title="Nanobot Digimon Daemon", lifespan=lifespan)

from fastapi.middleware.cors import CORSMiddleware
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

static_dir = os.path.join(os.path.dirname(__file__), "static")
app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.get("/", response_class=HTMLResponse)
async def serve_digivice():
    index_path = os.path.join(static_dir, "index.html")
    if os.path.exists(index_path):
        with open(index_path, "r") as f:
            return f.read()
    return "<h1>Digivice Not Initialized</h1>"


@app.post("/webhook/telegram")
async def telegram_webhook(request: Request):
    data = await request.json()
    # TODO: Route messages to nanobot AgentLoop
    return {"status": "ok"}


@app.post("/twa/api/vitals")
async def twa_get_vitals(request: Request):
    body = await request.json()
    init_data = body.get("initData")
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "dummy")

    # Allow bypass if local testing explicitly sends 'dummy'
    is_dev = os.getenv("ENV", "dev") == "dev" or init_data == "dummy"
    if not is_dev and not validate_telegram_init_data(init_data, bot_token):
        raise HTTPException(status_code=401, detail="Invalid Telegram signature")

    async with SessionLocal() as db:
        active = await state.get_active_digimon(db)
        inv = await state.get_or_create_inventory(db)

        if active:
            sprite_name = active.species.replace(" ", "_") if active.species else active.name
            return {
                "active_digimon": {
                    "name": active.name,
                    "hp": active.current_hp,
                    "max_hp": active.max_hp,
                    "energy": active.energy,
                    "hunger": active.hunger,
                    "bond": active.bond,
                    "level": active.level,
                    "exp": active.exp,
                    "sprite": f"/twa/api/sprite/{sprite_name}",
                    "bits": inv.bits,
                }
            }

        # Fallback if no active digimon
        return {
            "active_digimon": {
                "name": "Digitama",
                "hp": 100,
                "max_hp": 100,
                "energy": 100,
                "hunger": 100,
                "bond": 0,
                "level": 0,
                "exp": 0,
                "sprite": "/twa/api/sprite/Digitama",
                "bits": 0,
            }
        }


@app.post("/twa/api/tasks")
async def twa_get_tasks(request: Request):
    body = await request.json()
    init_data = body.get("initData")
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "dummy")

    is_dev = os.getenv("ENV", "dev") == "dev" or init_data == "dummy"
    if not is_dev and not validate_telegram_init_data(init_data, bot_token):
        raise HTTPException(status_code=401, detail="Invalid Telegram signature")

    async with SessionLocal() as db:
        from sqlalchemy import select

        from src.game.models import TaskSyncState

        res = await db.execute(select(TaskSyncState).filter(TaskSyncState.status == "pending"))
        tasks = list(res.scalars().all())
        return {
            "tasks": [
                {
                    "id": t.id,
                    "source": t.source,
                    "title": t.title,
                    "attribute": t.attribute,
                }
                for t in tasks
            ]
        }


@app.post("/twa/api/tasks/{task_id}/complete")
async def twa_complete_task(task_id: str, request: Request):
    body = await request.json()
    init_data = body.get("initData")
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "dummy")

    is_dev = os.getenv("ENV", "dev") == "dev" or init_data == "dummy"
    if not is_dev and not validate_telegram_init_data(init_data, bot_token):
        raise HTTPException(status_code=401, detail="Invalid Telegram signature")

    async with SessionLocal() as db:
        from sqlalchemy import select

        from src.game.combat import Enemy, resolve_combat
        from src.game.models import TaskSyncState

        res = await db.execute(select(TaskSyncState).filter(TaskSyncState.id == task_id))
        task = res.scalars().first()
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")
        if task.status == "completed":
            return {"status": "already_completed"}

        success = False
        if task.source == "notion":
            from src.game.notion_api import NotionIntegration

            success = await asyncio.to_thread(NotionIntegration().complete_task, task.id)
        elif task.source == "google_tasks":
            from src.game.google_api import GoogleIntegration

            success = await asyncio.to_thread(GoogleIntegration().complete_task, task.id)

        if not success:
            raise HTTPException(
                status_code=500, detail=f"Failed to complete task in upstream {task.source}"
            )

        task.status = "completed"
        enemy = Enemy(
            task_source=task.source, task_id=task.id, title=task.title, status="completed"
        )
        combat_result = await resolve_combat(db, enemy)

        await db.commit()

        return {"status": "success", "combat_result": combat_result}


@app.post("/twa/api/evolution_tree")
async def twa_get_evolution_tree(request: Request, background_tasks: BackgroundTasks):
    body = await request.json()
    init_data = body.get("initData")
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "dummy")

    is_dev = os.getenv("ENV", "dev") == "dev" or init_data == "dummy"
    if not is_dev and not validate_telegram_init_data(init_data, bot_token):
        raise HTTPException(status_code=401, detail="Invalid Telegram signature")

    async with SessionLocal() as db:
        try:
            from sqlalchemy import select

            from src.game.encyclopedia import Digipedia
            from src.game.evolution import generate_evolution_conditions
            from src.game.models import EvolutionRule

            active = await state.get_active_digimon(db)
            if not active or active.name == "Digitama":
                return {"current": "Digitama", "prev": None, "next": []}

            info = await Digipedia.get_digimon_info(active.name)
            if not info:
                return {"current": active.name, "prev": None, "next": []}

            prior = info.get("evolvesFrom", [])
            next_evos = info.get("evolvesTo", [])

            prev_data = None
            if prior:
                prev_name = prior[0].get("name")
                prev_data = {
                    "name": prev_name,
                    "image": f"/twa/api/sprite/{prev_name}" if prev_name else None,
                }

            async def fetch_tree(d_name: str, current_depth: int, max_depth: int = 3):
                d_info = await Digipedia.get_digimon_info(d_name)
                if not d_info or current_depth > max_depth:
                    return []

                evos = []
                for n in d_info.get("evolvesTo", []):
                    t_name = n.get("name")
                    if not t_name or not n.get("canon"):
                        continue

                    cond = "Hidden Req."
                    if current_depth == 1:
                        res_rule = await db.execute(
                            select(EvolutionRule).filter_by(
                                base_digimon=d_name, target_digimon=t_name
                            )
                        )
                        rule = res_rule.scalars().first()
                        if rule:
                            cond = rule.condition_string
                        else:
                            background_tasks.add_task(generate_evolution_conditions, d_name, t_name)
                            cond = "Analyzing Data..."

                    evos.append(
                        {
                            "name": t_name,
                            "condition": cond,
                            "image": f"/twa/api/sprite/{t_name}",
                            "next": await fetch_tree(t_name, current_depth + 1, max_depth),
                        }
                    )
                    # Cap the number of branches per node to keep it readable (3 for direct children, 1 for grandchildren)
                    if len(evos) >= (3 if current_depth == 1 else 1):
                        break
                return evos

            next_list = await fetch_tree(active.name, 1, 3)

            return {
                "current": active.name,
                "current_image": f"/twa/api/sprite/{active.name}",
                "prev": prev_data,
                "next": next_list,
            }
        except Exception as e:
            print(f"Error fetching evo tree: {e}")
            return {"current": "Unknown", "prev": None, "next": []}


@app.post("/twa/api/hatch")
async def twa_hatch_egg(request: Request):
    """
    Evaluates weather and time passed from frontend to hatch the Digitama.
    """
    body = await request.json()
    init_data = body.get("initData")
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "dummy")

    is_dev = os.getenv("ENV", "dev") == "dev" or init_data == "dummy"
    if not is_dev and not validate_telegram_init_data(init_data, bot_token):
        raise HTTPException(status_code=401, detail="Invalid Telegram signature")

    lat = body.get("latitude", 0.0)
    lon = body.get("longitude", 0.0)
    offset_minutes = body.get("utc_offset", 0)  # E.g., -420 for PDT

    # Calculate local hour
    import datetime
    from datetime import timezone

    utc_now = datetime.datetime.now(timezone.utc)
    local_time = utc_now + datetime.timedelta(minutes=offset_minutes)
    local_hour = local_time.hour

    from src.game.weather import get_weather_condition

    weather = await get_weather_condition(lat, lon)

    async with SessionLocal() as db:
        try:
            from src.game.evolution import hatch_digitama
            from src.game.models import DigimonState

            active = await state.get_active_digimon(db)
            if not active:
                # Fallback initialization organically skipping CLI tool
                active = DigimonState(
                    name="Digitama",
                    species="Digitama",
                    stage="Digitama",
                    attribute="None",
                    element="None",
                    level=0,
                    is_active=True,
                )
                db.add(active)
                await db.flush()

            if active.stage != "Digitama":
                raise HTTPException(status_code=400, detail="No active Digitama to hatch.")

            if active.hatch_time:
                hatch_dt = datetime.datetime.fromisoformat(active.hatch_time)
                now_utc = datetime.datetime.now(timezone.utc)
                if hatch_dt.tzinfo is None:
                    hatch_dt = hatch_dt.replace(tzinfo=timezone.utc)

                if now_utc < hatch_dt:
                    remaining = int((hatch_dt - now_utc).total_seconds())
                    raise HTTPException(
                        status_code=400,
                        detail=f"Egg is not ready. Try again in {remaining} seconds.",
                    )

            result = hatch_digitama(weather=weather, hour=local_hour)

            active.species = result["species"]
            active.name = result["name"]
            active.stage = result["stage"]
            active.attribute = result["attribute"]
            active.element = result["element"]
            active.level = result["level"]
            active.max_hp = 100
            active.current_hp = 100
            active.hunger = 100
            active.energy = 100
            active.hatch_time = None

            await db.commit()

            return {
                "status": "success",
                "digimon": {
                    "name": active.name,
                    "species": active.species,
                    "weather_cond": weather,
                    "time_hour": local_hour,
                },
            }
        except HTTPException as he:
            await db.rollback()
            raise he
        except Exception as e:
            await db.rollback()
            print(f"Error hatching egg: {e}")
            raise HTTPException(status_code=500, detail="Internal error during hatching.")


@app.get("/twa/api/sprite/{name}")
async def proxy_digimon_sprite(name: str):
    """
    Returns the Digimon sprite from the local cache via AssetManager,
    falling back to a transparent pixel if not found.
    """
    sprite_path = await AssetManager.get_sprite_path(name)
    if sprite_path and os.path.exists(sprite_path):
        from fastapi.responses import FileResponse

        return FileResponse(sprite_path, media_type="image/png")

    print(f"Sprite not found for {name}")
    empty_png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\x0bIDAT\x08\xd7c\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
    return StreamingResponse(BytesIO(empty_png), media_type="image/png")


@app.post("/twa/api/action")
async def twa_digimon_action(request: Request):
    """
    Handles simple actions like Feed, Play, Clean from the Minigame.
    """
    body = await request.json()
    init_data = body.get("initData")
    action = body.get("action")
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "dummy")

    is_dev = os.getenv("ENV", "dev") == "dev" or init_data == "dummy"
    if not is_dev and not validate_telegram_init_data(init_data, bot_token):
        raise HTTPException(status_code=401, detail="Invalid Telegram signature")

    async with SessionLocal() as db:
        try:
            active = await state.get_active_digimon(db)
            if not active:
                raise HTTPException(status_code=400, detail="No active Digimon")

            if action == "feed":
                res = await state.feed_digimon(db, active.id, "Meat")
                await db.commit()
                return {"status": "success", "message": None, "result": res}
            elif action == "buy_egg":
                from src.game.models import DigimonState

                new_egg = DigimonState(
                    species="Digitama",
                    name="Digitama",
                    stage="Digitama",
                    attribute="Unknown",
                    element="Unknown",
                    level=0,
                    location="incubator",
                    is_active=False,
                )
                db.add(new_egg)
                await db.commit()
                return {
                    "status": "success",
                    "message": "You bought a new Egg! It is available in your roster.",
                    "result": {},
                }
            elif action == "play":
                # Very basic play implementation until we have complex minigames
                active.energy = max(0, active.energy - 10)
                active.hunger = max(0, active.hunger - 10)
                active.exp += 15
                active.bond = min(100, active.bond + 5)
                await db.commit()
                return {"status": "success", "message": "Played with partner!"}
            elif action == "clean":
                active.bond = min(100, active.bond + 2)
                await db.commit()
                return {"status": "success", "message": "Cleaned up area."}
            else:
                raise HTTPException(status_code=400, detail="Unknown action")
        except HTTPException as he:
            await db.rollback()
            raise he
        except Exception:
            await db.rollback()
            raise HTTPException(status_code=500, detail="Internal server error")


@app.get("/health")
def health_check():
    return {"status": "ok", "service": "digimon_daemon"}


@app.post("/twa/api/roster")
async def twa_get_roster(request: Request):
    """
    Returns the list of Digimon currently in the player's active team ('roster' location).
    """
    body = await request.json()
    init_data = body.get("initData")
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "dummy")

    is_dev = os.getenv("ENV", "dev") == "dev" or init_data == "dummy"
    if not is_dev and not validate_telegram_init_data(init_data, bot_token):
        raise HTTPException(status_code=401, detail="Invalid Telegram signature")

    async with SessionLocal() as db:
        from sqlalchemy import select

        from src.game.models import DigimonState

        # Only fetch Digimon explicitly assigned to the active team roster
        res = await db.execute(
            select(DigimonState).filter(DigimonState.location == "roster").order_by(DigimonState.id)
        )
        all_digi = list(res.scalars().all())
        roster = [
            {
                "id": d.id,
                "name": d.name,
                "stage": d.stage,
                "location": d.location,
                "level": d.level,
                "current_hp": d.current_hp,
                "is_active": d.is_active,
            }
            for d in all_digi
        ]
        return {"roster": roster}


@app.post("/twa/api/roster/select")
async def twa_select_partner(request: Request):
    """
    Switch the active Digimon to the one specified by digimon_id.
    """
    body = await request.json()
    init_data = body.get("initData")
    digimon_id = body.get("digimon_id")
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "dummy")

    is_dev = os.getenv("ENV", "dev") == "dev" or init_data == "dummy"
    if not is_dev and not validate_telegram_init_data(init_data, bot_token):
        raise HTTPException(status_code=401, detail="Invalid Telegram signature")

    if not digimon_id:
        raise HTTPException(status_code=400, detail="digimon_id required")

    async with SessionLocal() as db:
        target = await state.set_active_digimon(db, int(digimon_id))
        if not target:
            raise HTTPException(status_code=404, detail="Digimon not found")
        await db.commit()
        return {"status": "success", "active": target.name}


@app.post("/twa/api/farm")
async def twa_get_farm(request: Request):
    """Returns Digimon stored in the DigiFarm."""
    body = await request.json()
    init_data = body.get("initData")
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "dummy")

    is_dev = os.getenv("ENV", "dev") == "dev" or init_data == "dummy"
    if not is_dev and not validate_telegram_init_data(init_data, bot_token):
        raise HTTPException(status_code=401, detail="Invalid Telegram signature")

    async with SessionLocal() as db:
        from sqlalchemy import select

        from src.game.models import DigimonState

        res = await db.execute(
            select(DigimonState).filter(DigimonState.location == "farm").order_by(DigimonState.id)
        )
        farm_digi = list(res.scalars().all())
        farm = [
            {
                "id": d.id,
                "name": d.name,
                "stage": d.stage,
                "level": d.level,
                "current_hp": d.current_hp,
            }
            for d in farm_digi
        ]
        return {"farm": farm}


@app.post("/twa/api/incubator")
async def twa_get_incubator(request: Request):
    """Returns Eggs stored in the Incubator."""
    body = await request.json()
    init_data = body.get("initData")
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "dummy")

    is_dev = os.getenv("ENV", "dev") == "dev" or init_data == "dummy"
    if not is_dev and not validate_telegram_init_data(init_data, bot_token):
        raise HTTPException(status_code=401, detail="Invalid Telegram signature")

    async with SessionLocal() as db:
        from sqlalchemy import select

        from src.game.models import DigimonState

        res = await db.execute(
            select(DigimonState)
            .filter(DigimonState.location == "incubator")
            .order_by(DigimonState.id)
        )
        egg_digi = list(res.scalars().all())
        incubator = [{"id": d.id, "name": d.name, "stage": d.stage} for d in egg_digi]
        return {"incubator": incubator}


@app.post("/twa/api/transfer")
async def twa_transfer_digimon(request: Request):
    body = await request.json()
    init_data = body.get("initData")
    digimon_id = body.get("digimon_id")
    target_location = body.get("target_location")  # 'roster', 'farm', 'incubator'
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "dummy")

    is_dev = os.getenv("ENV", "dev") == "dev" or init_data == "dummy"
    if not is_dev and not validate_telegram_init_data(init_data, bot_token):
        raise HTTPException(status_code=401, detail="Invalid Telegram signature")

    if not digimon_id or not target_location:
        raise HTTPException(status_code=400, detail="digimon_id and target_location required")

    async with SessionLocal() as db:
        from sqlalchemy import select

        from src.game.models import DigimonState

        res = await db.execute(select(DigimonState).filter(DigimonState.id == int(digimon_id)))
        target = res.scalars().first()
        if not target:
            raise HTTPException(status_code=404, detail="Digimon not found")

        # Enforce specific limits or business logic here if needed
        # e.g., only transferring Digitama to Incubator
        if target.stage != "Digitama" and target_location == "incubator":
            raise HTTPException(status_code=400, detail="Only eggs can be stored in the Incubator")

        target.location = target_location
        if target_location != "roster":
            target.is_active = False  # Deactivate if moved to storage

        await db.commit()
        return {"status": "success", "message": f"Moved to {target_location}!"}


@app.post("/twa/api/inventory")
async def twa_get_inventory(request: Request):
    """Returns the player's items, bits, crests, and digimentals."""
    body = await request.json()
    init_data = body.get("initData")
    bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "dummy")

    is_dev = os.getenv("ENV", "dev") == "dev" or init_data == "dummy"
    if not is_dev and not validate_telegram_init_data(init_data, bot_token):
        raise HTTPException(status_code=401, detail="Invalid Telegram signature")

    async with SessionLocal() as db:
        from sqlalchemy import select

        from src.game.models import Inventory

        res = await db.execute(select(Inventory))
        inv = res.scalars().first()
        if not inv:
            return {"bits": 0, "items": {}, "crests": [], "digimentals": []}

        return {
            "bits": inv.bits,
            "items": inv.items,
            "crests": inv.crests,
            "digimentals": inv.digimentals,
        }

if __name__ == "__main__":
    import uvicorn
    asyncio.run(init_db())
    port = int(os.environ.get("DIGIMON_HTTP_PORT", "8321"))
    uvicorn.run("http_server:app", host="0.0.0.0", port=port)
