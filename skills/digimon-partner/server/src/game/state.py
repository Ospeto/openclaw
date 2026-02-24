import datetime
from datetime import timezone

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from . import models, schemas


async def get_or_create_inventory(db: AsyncSession) -> models.Inventory:
    inv = await db.scalar(select(models.Inventory))
    if not inv:
        inv = models.Inventory(bits=0, items={}, crests=[], digimentals=[])
        db.add(inv)
        await db.commit()
        await db.refresh(inv)
    return inv


async def get_active_digimon(db: AsyncSession) -> models.DigimonState:
    digi = await db.scalar(
        select(models.DigimonState).filter(models.DigimonState.is_active == True)
    )
    return digi


async def set_active_digimon(db: AsyncSession, digimon_id: int):
    # de-activate all
    await db.execute(update(models.DigimonState).values(is_active=False))
    # activate target
    target = await db.scalar(
        select(models.DigimonState).filter(models.DigimonState.id == digimon_id)
    )
    if target:
        target.is_active = True
        await db.commit()
        await db.refresh(target)
    return target


async def add_digimon(db: AsyncSession, digimon: schemas.DigimonCreate) -> models.DigimonState:
    db_digimon = models.DigimonState(**digimon.model_dump())
    db.add(db_digimon)
    await db.commit()
    await db.refresh(db_digimon)

    # If it's the first one, make it active
    count_res = await db.scalar(select(func.count()).select_from(models.DigimonState))
    if count_res == 1:
        db_digimon.is_active = True
        await db.commit()

    return db_digimon


async def feed_digimon(db: AsyncSession, digimon_id: int, item_name: str) -> dict:
    digi = await db.scalar(select(models.DigimonState).filter(models.DigimonState.id == digimon_id))
    if not digi:
        return {"success": False, "message": "No such Digimon"}

    recovered = 15
    digi.hunger = min(100, digi.hunger + recovered)
    digi.energy = min(100, digi.energy + 5)

    await db.commit()
    return {
        "success": True,
        "hunger_recovered": recovered,
        "message": f"Fed {digi.name} {item_name}!",
    }


async def update_guardrails(db: AsyncSession, input_tokens: int, output_tokens: int, cost: float):
    date_str = datetime.datetime.now(timezone.utc).strftime("%Y-%m-%d")
    rail = await db.scalar(
        select(models.GuardrailState).filter(models.GuardrailState.date_str == date_str)
    )
    if not rail:
        rail = models.GuardrailState(date_str=date_str)
        db.add(rail)

    rail.daily_input_tokens += input_tokens
    rail.daily_output_tokens += output_tokens
    rail.cost_estimate += cost
    await db.commit()


async def check_guardrails(db: AsyncSession, max_cost: float = 0.5) -> bool:
    date_str = datetime.datetime.now(timezone.utc).strftime("%Y-%m-%d")
    rail = await db.scalar(
        select(models.GuardrailState).filter(models.GuardrailState.date_str == date_str)
    )
    if not rail:
        rail = models.GuardrailState(date_str=date_str)
        db.add(rail)
        await db.commit()
        return True  # Safe
    if rail.cost_estimate >= max_cost:
        return False
    return True
