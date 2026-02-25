import asyncio
import datetime
from datetime import timezone

from loguru import logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from . import models, state
from .database import SessionLocal
from .google_api import GoogleIntegration
from .notion_api import NotionIntegration


class SyncManager:
    def __init__(self):
        self.last_sync = datetime.datetime.now(timezone.utc)

    async def run_sync_loop(self):
        logger.info("Starting SyncManager Background Loop...")
        while True:
            try:
                async with SessionLocal() as db:
                    await self.process_vital_decay(db)
                    await self.sync_google_tasks(db)
                    await self.sync_notion_tasks(db)
                    await self.sync_calendar_events(db)
                await asyncio.sleep(60)  # 1 minute tick
            except asyncio.CancelledError:
                logger.info("SyncManager Loop Cancelled.")
                break
            except Exception as e:
                logger.error("SyncManager Error: {}", e)
                await asyncio.sleep(60)

    async def process_vital_decay(self, db: AsyncSession):
        now = datetime.datetime.now(timezone.utc)
        active = await state.get_active_digimon(db)
        if not active:
            return

        try:
            last_updated = datetime.datetime.fromisoformat(active.last_updated)
            if last_updated.tzinfo is None:
                last_updated = last_updated.replace(tzinfo=timezone.utc)
        except ValueError:
            last_updated = now
            active.last_updated = now.isoformat()
            await db.commit()

        time_since_last_decay = (now - last_updated).total_seconds()

        # Every 60 minutes, decrease Hunger by 2 and Energy by 1
        if time_since_last_decay > 3600:
            active.hunger = max(0, active.hunger - 2)
            active.energy = max(0, active.energy - 1)

            # HP penalty if starving
            if active.hunger == 0:
                active.current_hp = max(0, active.current_hp - 5)
                active.care_mistakes += 1

            active.last_updated = now.isoformat()
            await db.commit()

    async def sync_google_tasks(self, db: AsyncSession):
        from .combat import Enemy, resolve_combat

        google = GoogleIntegration()
        if not await asyncio.to_thread(google.authenticate):
            return
        tasks = await asyncio.to_thread(google.get_tasks)

        res_existing = await db.execute(
            select(models.TaskSyncState).filter(models.TaskSyncState.source == "google_tasks")
        )
        existing = list(res_existing.scalars().all())

        current_ids = {t.get("id"): t for t in tasks if t.get("id")}
        existing_ids = {ex.id: ex for ex in existing}

        # Tasks that disappeared from the API were completed on Google's side
        for ex in existing:
            if ex.id not in current_ids and ex.status == "pending":
                ex.status = "completed"
                enemy = Enemy(
                    task_source="google_tasks", task_id=ex.id, title=ex.title, status="completed"
                )
                await resolve_combat(db, enemy)

        # New tasks or re-appeared tasks
        for t_id, t_data in current_ids.items():
            if t_id not in existing_ids:
                new_task = models.TaskSyncState(
                    id=t_id,
                    source="google_tasks",
                    title=t_data.get("title", "Untitled Task"),
                    status="pending",
                    attribute=Enemy(
                        "google_tasks", t_id, t_data.get("title", ""), "pending"
                    ).attribute,
                )
                db.add(new_task)
            elif existing_ids[t_id].status != "pending":
                # Task is in the API (incomplete), so mark as pending
                existing_ids[t_id].status = "pending"
                existing_ids[t_id].title = t_data.get("title", existing_ids[t_id].title)

        try:
            await db.commit()
        except Exception:
            await db.rollback()

    async def sync_notion_tasks(self, db: AsyncSession):
        from .combat import Enemy, resolve_combat

        notion = NotionIntegration()
        if not await asyncio.to_thread(notion.is_authenticated):
            return
            
        try:
            tasks = await asyncio.to_thread(notion.fetch_in_progress_tasks)
        except Exception as e:
            logger.error(f"Notion sync error: {e}")
            return

        res_existing = await db.execute(
            select(models.TaskSyncState).filter(models.TaskSyncState.source == "notion")
        )
        existing = list(res_existing.scalars().all())

        current_ids = {}
        for t in tasks:
            title_prop = t.get("properties", {}).get("Title", {}).get("title", [])
            title = title_prop[0].get("plain_text", "Untitled Notion Task") if title_prop else "Untitled Notion Task"
            current_ids[t["id"]] = {"title": title}
            
        existing_ids = {ex.id: ex for ex in existing}

        # Tasks that disappeared from the API were completed or moved
        for ex in existing:
            if ex.id not in current_ids and ex.status == "pending":
                ex.status = "completed"
                enemy = Enemy(
                    task_source="notion", task_id=ex.id, title=ex.title, status="completed"
                )
                await resolve_combat(db, enemy)

        # New tasks or re-appeared tasks
        for t_id, t_data in current_ids.items():
            if t_id not in existing_ids:
                new_task = models.TaskSyncState(
                    id=t_id,
                    source="notion",
                    title=t_data["title"],
                    status="pending",
                    attribute=Enemy(
                        "notion", t_id, t_data["title"], "pending"
                    ).attribute,
                )
                db.add(new_task)
            elif existing_ids[t_id].status != "pending":
                # Task is in the API (incomplete), so mark as pending
                existing_ids[t_id].status = "pending"
                existing_ids[t_id].title = t_data.get("title", existing_ids[t_id].title)

        try:
            await db.commit()
        except Exception:
            await db.rollback()

    async def sync_calendar_events(self, db: AsyncSession):
        google = GoogleIntegration()
        if not await asyncio.to_thread(google.authenticate):
            return
        events = await asyncio.to_thread(google.get_upcoming_events)
        # Mock logic to avoid too much complexity:
        # Just ensure events don't break the system, we can skip full combat tracking for events for now.
        pass
