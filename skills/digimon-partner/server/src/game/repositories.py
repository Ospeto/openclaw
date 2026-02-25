"""Repository pattern for database models."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.game.models import DigimonState, Inventory, TaskSyncState


class DigimonRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_active(self) -> DigimonState | None:
        result = await self.db.execute(select(DigimonState).filter(DigimonState.is_active == True))
        return result.scalars().first()

    async def get_all(self) -> list[DigimonState]:
        result = await self.db.execute(select(DigimonState))
        return list(result.scalars().all())


class TaskRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_pending_by_source(self, source: str) -> list[TaskSyncState]:
        result = await self.db.execute(
            select(TaskSyncState).filter(
                TaskSyncState.status == "pending", TaskSyncState.source == source
            )
        )
        return list(result.scalars().all())

    async def get_pending(self) -> list[TaskSyncState]:
        result = await self.db.execute(
            select(TaskSyncState).filter(TaskSyncState.status == "pending")
        )
        return list(result.scalars().all())

    async def get_by_id(self, task_id: str) -> TaskSyncState | None:
        result = await self.db.execute(select(TaskSyncState).filter(TaskSyncState.id == task_id))
        return result.scalars().first()


class InventoryRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get(self) -> Inventory:
        result = await self.db.execute(select(Inventory))
        inv = result.scalars().first()
        if not inv:
            inv = Inventory()
            self.db.add(inv)
            await self.db.commit()
            await self.db.refresh(inv)
        return inv
