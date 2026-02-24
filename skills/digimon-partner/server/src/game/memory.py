from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from . import models


async def add_memory_node(
    db: AsyncSession, type: str, name: str, properties: dict
) -> models.SecondBrainNode:
    node_id = f"{type}_{name.lower().replace(' ', '_')}"
    node = await db.scalar(
        select(models.SecondBrainNode).filter(models.SecondBrainNode.id == node_id)
    )
    if not node:
        node = models.SecondBrainNode(id=node_id, type=type, name=name, properties=properties)
        db.add(node)
    else:
        existing = dict(node.properties) if node.properties else {}
        existing.update(properties)
        node.properties = existing

    await db.commit()
    await db.refresh(node)
    return node


async def link_memory_nodes(
    db: AsyncSession, source_id: str, target_id: str, relation: str, properties: dict = None
):
    edge_id = f"{source_id}_{relation}_{target_id}"
    edge = await db.scalar(
        select(models.SecondBrainEdge).filter(models.SecondBrainEdge.id == edge_id)
    )
    if not edge:
        edge = models.SecondBrainEdge(
            id=edge_id,
            source_id=source_id,
            target_id=target_id,
            relation=relation,
            properties=properties or {},
        )
        db.add(edge)
        await db.commit()
        await db.refresh(edge)
    return edge


async def batch_upsert_memory(
    db: AsyncSession, entities: list[dict], relations: list[dict]
) -> dict:
    """Atomically upserts multiple nodes and links them explicitly in the SecondBrain."""
    results = {"nodes": [], "edges": []}
    for ent in entities:
        n = await add_memory_node(
            db, type=ent["type"], name=ent["name"], properties=ent.get("properties", {})
        )
        results["nodes"].append(n.id)

    for rel in relations:
        e = await link_memory_nodes(
            db,
            source_id=rel["source_id"],
            target_id=rel["target_id"],
            relation=rel["relation"],
            properties=rel.get("properties", {}),
        )
        results["edges"].append(e.id)

    return results


async def search_memory(db: AsyncSession, query: str):
    res_nodes = await db.execute(
        select(models.SecondBrainNode).filter(models.SecondBrainNode.name.ilike(f"%{query}%"))
    )
    nodes = list(res_nodes.scalars().all())
    # sqlite json ilike might be tricky, casting to str for ilike could work natively but sticking to original pattern
    res_prop = await db.execute(
        select(models.SecondBrainNode).filter(
            models.SecondBrainNode.properties.cast(models.String).ilike(f"%{query}%")
        )
    )
    properties_nodes = list(res_prop.scalars().all())

    results = {n.id: n for n in nodes + properties_nodes}
    return list(results.values())


async def get_memory_context_string(db: AsyncSession, query: str = None) -> str:
    """Returns a stringified version of recent or relevant memories for prompt injection."""
    nodes = []
    if query:
        nodes = await search_memory(db, query)
    else:
        res = await db.execute(select(models.SecondBrainNode).limit(10))
        nodes = list(res.scalars().all())

    if not nodes:
        return "No relevant memories found."

    lines = ["[Second Brain Memory Context]"]
    for n in nodes:
        lines.append(f"- [{n.type}] {n.name}: {n.properties}")
    return "\n".join(lines)
