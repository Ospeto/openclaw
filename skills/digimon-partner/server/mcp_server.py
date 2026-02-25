import asyncio
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel

import logging
logging.basicConfig(level=logging.INFO)

from src.game import shop, state
from src.game.database import SessionLocal, init_db

# Initialize FastMCP Server
mcp = FastMCP("DigimonPartner")


@mcp.tool()
async def feed_digimon(food_item: str) -> str:
    """Feed your Digimon an item from the shop (e.g. 'Meat' or 'Sirloin') to restore its Hunger and Energy. This uses Bits."""
    if food_item not in ["Meat", "Sirloin"]:
        return "Invalid food. Choose 'Meat' or 'Sirloin'."
        
    async with SessionLocal() as db:
        res = await shop.buy_item(db, food_item)
        if "error" in res:
            return f"Failed to feed: {res['error']}. Check your Bits!"

        digi = await state.get_active_digimon(db)
        if not digi:
            return "You don't have an active Digimon Partner."

        effect = shop.SHOP_CATALOG[food_item]["effect"]
        if "hunger" in effect:
            digi.hunger = min(100, digi.hunger + effect["hunger"])
            
        digi.energy = min(100, digi.energy + effect.get("energy", 10))
        await db.commit()
        return f"Successfully fed {food_item} to {digi.name}! Hunger is now {digi.hunger}/100 and Energy is {digi.energy}/100."


@mcp.tool()
async def heal_digimon() -> str:
    """Heal your Digimon using a Bandage. This cures sickness and restores HP. Uses Bits from your inventory."""
    async with SessionLocal() as db:
        res = await shop.buy_item(db, "Bandage")
        if "error" in res:
            return f"Failed to buy Bandage: {res['error']}"

        digi = await state.get_active_digimon(db)
        if not digi:
            return "No active Digimon Partner."

        effect = shop.SHOP_CATALOG["Bandage"]["effect"]
        digi.current_hp = min(digi.max_hp, digi.current_hp + effect["hp"])
        if effect.get("cure_sick") and digi.status_effects:
            status = list(digi.status_effects)
            if "Sick" in status:
                status.remove("Sick")
                digi.status_effects = status

        await db.commit()
        return f"Successfully healed {digi.name}. HP is now {digi.current_hp}/{digi.max_hp}."


@mcp.tool()
async def play_with_digimon() -> str:
    """Play a game with your Digimon to increase Bond and decrease Energy/Hunger. (Costs nothing but time)"""
    async with SessionLocal() as db:
        digi = await state.get_active_digimon(db)
        if not digi:
            return "No active Digimon Partner."

        if digi.energy < 20 or digi.hunger < 20:
            return f"{digi.name} is too exhausted/hungry to play right now!"

        digi.bond = min(100, digi.bond + 5)
        digi.energy -= 10
        digi.hunger -= 10
        await db.commit()

        return f"You played with {digi.name}! Bond increased to {digi.bond}. Energy is now {digi.energy}/100 and Hunger is {digi.hunger}/100."


@mcp.tool()
async def list_tasks() -> str:
    """List all pending tasks synchronized from Google Tasks or Notion. This tells you what the human needs to complete, so your Digimon character can aggressively encourage them to do it."""
    from sqlalchemy import select
    from src.game import models

    if not task_titles:
        from src.game import sync
        sm = sync.SyncManager()
        async with SessionLocal() as db_sync:
            await sm.sync_google_tasks(db_sync)
            await sm.sync_notion_tasks(db_sync)
            
        async with SessionLocal() as db:
            res = await db.execute(
                select(models.TaskSyncState).filter(
                    models.TaskSyncState.status == "pending",
                    models.TaskSyncState.source.in_(["google_tasks", "notion"])
                )
            )
            tasks = res.scalars().all()
            task_titles = [t.title for t in tasks]

    if not task_titles:
        return "You have ZERO pending tasks! Good job! Tell the user they are completely clear."

    task_lines = [f"{i + 1}. [{t.source}] {t.title} (ID: {t.id})" for i, t in enumerate(tasks)]
    output = "**Pending Tasks:**\n" + "\n".join(f"- {t}" for t in task_lines)
    return f"PENDING TASKS:\n{output}\n\nTell the human they need to finish these to gain EXP and Food!"


@mcp.tool()
async def complete_task(task_id: str, source: str) -> str:
    """Mark a task as completed (deleted). Use the Exact ID from the list_tasks tool output."""
    from sqlalchemy import select
    from src.game import models
    from src.game.combat import Enemy, resolve_combat

    async with SessionLocal() as db:
        res = await db.execute(
            select(models.TaskSyncState).filter(
                models.TaskSyncState.id == task_id, models.TaskSyncState.source == source
            )
        )
        task = res.scalars().first()
        if not task:
            return f"Error: No pending {source} task with ID {task_id} found."

        success = False
        if source == "google_tasks":
            from src.game.google_api import GoogleIntegration
            google = GoogleIntegration()
            success = await asyncio.to_thread(google.complete_task, task_id)
        elif source == "notion":
            from src.game.notion_api import NotionIntegration
            notion = NotionIntegration()
            success = await asyncio.to_thread(notion.complete_task, task_id)
        else:
            return f"Unknown source (only google_tasks and notion supported): {source}"

        if success:
            task.status = "completed"
            enemy = Enemy(
                task_source=source, task_id=task_id, title=task.title, status="completed"
            )
            await resolve_combat(db, enemy)
            await db.commit()
            return f"Successfully completed/deleted the task '{task.title}'! You slayed this Dark Data!"
        else:
            return f"Failed to complete task '{task.title}'. API error occurred."


@mcp.tool()
async def get_todays_events() -> str:
    """Check Google Calendar for upcoming events today."""
    from src.game.google_api import GoogleIntegration
    google = GoogleIntegration()
    events = await asyncio.to_thread(google.get_upcoming_events)
    
    if not events:
        return "You have no upcoming events on your calendar."
        
    lines = []
    for e in events:
        summary = e.get("summary", "Untitled Event")
        start = e["start"].get("dateTime", e["start"].get("date"))
        lines.append(f"- {summary} at {start}")
        
    output = "\n".join(lines)
    return f"**Upcoming Calendar Events:**\n{output}\n\nTell the Tamer to prepare for these!"

@mcp.tool()
async def add_assignment(title: str, due_date: str = "", task_type: str = "Assignment") -> str:
    """Add a new assignment or exam to both the MAS Notion Dashboard AND Google Tasks."""
    results = []

    # 1. Create in Notion MAS Dashboard
    try:
        from src.game.notion_api import NotionIntegration, NotionIntegrationError
        notion = NotionIntegration()
        notion_result = await asyncio.to_thread(
            notion.create_assignment, title=title, due_date=due_date if due_date else None, task_type=task_type
        )
        if notion_result:
            results.append("✅ Added to Notion MAS Dashboard")
        else:
            results.append("❌ Failed to add to Notion")
    except Exception as e:
        results.append(f"❌ Notion error: {e}")

    # 2. Create in Google Tasks
    try:
        from src.game.google_api import GoogleIntegration
        google = GoogleIntegration()
        google_result = await asyncio.to_thread(
            google.create_task, title=title, due_date=due_date if due_date else None, notes=f"Type: {task_type}"
        )
        if google_result:
            results.append("✅ Added to Google Tasks")
        else:
            results.append("❌ Failed to add to Google Tasks")
    except Exception as e:
        results.append(f"❌ Google Tasks error: {e}")

    status = "\n".join(results)
    return f"Assignment '{title}' (Due: {due_date or 'No date'}, Type: {task_type}):\n{status}\n\nTell the Tamer their assignment has been logged! Encourage them to start working on it!"


if __name__ == "__main__":
    asyncio.run(init_db())
    mcp.run("stdio")
