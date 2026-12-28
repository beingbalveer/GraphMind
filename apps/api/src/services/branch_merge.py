"""Deterministic collaborative branch ordering and conflict resolution.

The ordering key ``(clock, actorId, opId)`` matches the CRDT tie-break in
``collab_crdt.py`` so branch arrival order can never decide a winner.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from models.collaboration import BranchMergeResolution
from models.workspace import NodeModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class CollabAttribution:
    actor_id: str
    clock: int
    op_id: str

    @property
    def order_key(self) -> tuple[int, str, str]:
        return _order_key(self.clock, self.actor_id, self.op_id)


def _order_key(clock: Any, actor_id: Any, op_id: Any) -> tuple[int, str, str]:
    try:
        clock_int = int(clock or 0)
    except (TypeError, ValueError):
        clock_int = 0
    return (clock_int, str(actor_id or ""), str(op_id or ""))


def make_attribution(
    actor_id: str | None,
    clock: int,
    op_id: str | None,
    *,
    fallback_actor_id: str,
    fallback_op_id: str,
) -> CollabAttribution:
    actor = (actor_id or "").strip() or fallback_actor_id
    op = (op_id or "").strip() or fallback_op_id
    return CollabAttribution(actor_id=actor[:128], clock=max(0, int(clock or 0)), op_id=op[:128])


def branch_metadata(
    attr: CollabAttribution,
    *,
    rank: int = 0,
    merged_from: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "authorId": attr.actor_id,
        "actorId": attr.actor_id,
        "opId": attr.op_id,
        "clock": attr.clock,
        "rank": rank,
        "mergedFrom": merged_from or [],
    }


def metadata_order_key(meta: dict[str, Any] | None) -> tuple[int, str, str]:
    bm = (meta or {}).get("branchMerge") if isinstance(meta, dict) else None
    if not isinstance(bm, dict):
        return (0, "", "")
    return _order_key(bm.get("clock"), bm.get("actorId"), bm.get("opId"))


def _variant_key(variant: dict[str, Any]) -> tuple[int, str, str]:
    return _order_key(variant.get("clock"), variant.get("actorId"), variant.get("opId"))


def _dedupe_variants(variants: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_key: dict[tuple[int, str, str], dict[str, Any]] = {}
    for variant in variants:
        if not isinstance(variant, dict):
            continue
        key = _variant_key(variant)
        if key[1] == "" and key[2] == "":
            continue
        by_key.setdefault(key, variant)
    return [by_key[key] for key in sorted(by_key)]


def merge_existing_attribution(
    *,
    existing_content: str,
    existing_metadata: dict[str, Any] | None,
    attr: CollabAttribution,
    incoming_content: str,
) -> tuple[dict[str, Any], bool, str]:
    """Resolve an incoming collaborative write for an existing node id.

    Returns ``(merged_metadata, overwrite_existing, outcome)`` where outcome is
    one of ``winner``, ``loser`` or ``retry``. Losing variants are retained in
    ``metadata.branchMerge.mergedFrom`` in canonical order so arrival order does
    not change the resulting metadata.
    """
    meta = dict(existing_metadata or {})
    existing_bm = meta.get("branchMerge")
    incoming_variant = {
        "actorId": attr.actor_id,
        "clock": attr.clock,
        "opId": attr.op_id,
        "content": incoming_content,
    }
    if not isinstance(existing_bm, dict):
        # The node existed before collaboration was enabled; keep its content as
        # a stable synthetic losing variant so collaborative content never
        # destroys user data and dedupe retains the legacy provenance.
        old_variant = {
            "actorId": "",
            "clock": 0,
            "opId": "legacy",
            "content": existing_content,
        }
        merged = _dedupe_variants([old_variant])
        meta["branchMerge"] = branch_metadata(attr, rank=0, merged_from=merged)
        return meta, True, "winner"

    old_variant = {
        "actorId": str(existing_bm.get("actorId") or ""),
        "clock": int(existing_bm.get("clock") or 0),
        "opId": str(existing_bm.get("opId") or ""),
        "content": existing_content,
    }
    if old_variant["opId"] == attr.op_id and old_variant["actorId"] == attr.actor_id:
        return meta, False, "retry"

    existing_variants = existing_bm.get("mergedFrom")
    variants = list(existing_variants) if isinstance(existing_variants, list) else []
    old_key = _order_key(old_variant["clock"], old_variant["actorId"], old_variant["opId"])
    incoming_key = attr.order_key
    if incoming_key > old_key:
        merged = _dedupe_variants(variants + [old_variant])
        meta["branchMerge"] = branch_metadata(attr, rank=int(existing_bm.get("rank") or 0), merged_from=merged)
        return meta, True, "winner"

    merged = _dedupe_variants(variants + [incoming_variant])
    updated_bm = dict(existing_bm)
    updated_bm["mergedFrom"] = merged
    meta["branchMerge"] = updated_bm
    return meta, False, "loser"


async def finalize_sibling_resolution(
    session: AsyncSession,
    *,
    workspace_id: str,
    parent_node_id: str,
    touched_node_id: str,
) -> list[str]:
    """Assign deterministic ranks + persist branch_merge_resolutions rows.

    The parent node row is locked in the current transaction before reading
    siblings so concurrent branch creations under the same parent run one after
    another and each sees the previously committed sibling set.
    """
    await session.execute(
        select(NodeModel.id)
        .where(
            NodeModel.id == parent_node_id,
            NodeModel.workspace_id == workspace_id,
        )
        .with_for_update()
    )
    siblings = list(
        (
            await session.scalars(
                select(NodeModel).where(
                    NodeModel.workspace_id == workspace_id,
                    NodeModel.parent_id == parent_node_id,
                )
            )
        ).all()
    )
    collab_nodes: list[NodeModel] = []
    for sibling in siblings:
        meta = sibling.metadata_payload or {}
        bm = meta.get("branchMerge")
        if isinstance(bm, dict) and bm.get("opId"):
            collab_nodes.append(sibling)
    if not collab_nodes:
        return []
    collab_nodes.sort(key=lambda item: (metadata_order_key(item.metadata_payload), item.id))
    ordered_ids = [item.id for item in collab_nodes]
    now = _utc_now()
    for rank, sibling in enumerate(collab_nodes):
        meta = dict(sibling.metadata_payload or {})
        bm = dict(meta.get("branchMerge") or {})
        bm["rank"] = rank
        meta["branchMerge"] = bm
        sibling.metadata_payload = meta
    await session.flush()

    # Persist every sibling's canonical ordering row (idempotent upserts).
    for rank, sibling in enumerate(collab_nodes):
        meta = dict(sibling.metadata_payload or {})
        bm = dict(meta.get("branchMerge") or {})
        resolution = await session.get(
            BranchMergeResolution, (workspace_id, parent_node_id, sibling.id)
        )
        provenance = {
            "authorId": bm.get("authorId", bm.get("actorId", "")),
            "actorId": bm.get("actorId", ""),
            "opId": bm.get("opId", ""),
            "clock": int(bm.get("clock") or 0),
            "rank": rank,
            "mergedFrom": list(bm.get("mergedFrom") or []),
        }
        if resolution is None:
            resolution = BranchMergeResolution(
                workspace_id=workspace_id,
                parent_node_id=parent_node_id,
                merge_key=sibling.id,
                winner_node_id=sibling.id,
                ordered_node_ids=ordered_ids,
                rank=rank,
                provenance=provenance,
                created_at=now,
                updated_at=now,
            )
            session.add(resolution)
        else:
            resolution.winner_node_id = sibling.id
            resolution.ordered_node_ids = ordered_ids
            resolution.rank = rank
            resolution.provenance = provenance
            resolution.updated_at = now
    await session.flush()
    return ordered_ids


def ordered_children(nodes: list[NodeModel]) -> dict[str | None, list[NodeModel]]:
    """Group nodes by parent with deterministic collaborative sibling order."""
    grouped: dict[str | None, list[NodeModel]] = {}
    for node in nodes:
        grouped.setdefault(node.parent_id, []).append(node)
    for parent_id, children in grouped.items():
        has_collab = any(
            isinstance((child.metadata_payload or {}).get("branchMerge"), dict)
            for child in children
        )
        if not has_collab:
            continue
        augmented = list(enumerate(children))

        def sort_key(pair: tuple[int, NodeModel]) -> tuple[int, tuple[int, str, str], int]:
            index, child = pair
            meta = child.metadata_payload or {}
            if isinstance(meta.get("branchMerge"), dict):
                return (1, metadata_order_key(meta), index)
            return (0, (0, "", ""), index)

        grouped[parent_id] = [child for _, child in sorted(augmented, key=sort_key)]
    return grouped
