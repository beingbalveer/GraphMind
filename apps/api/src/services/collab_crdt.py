"""Deterministic LWW-register CRDT for collaborative canvas/thread state.

Semantics are intentionally small and identical in the TypeScript client
(``apps/web/src/lib/collaboration/crdt.ts``):

* State is a map of field-path LWW registers plus a Lamport clock and a sorted
  set of applied op IDs for idempotent deduplication.
* Each register write carries ``(clock, actorId, opId)``; the lexicographically
  greatest tuple wins regardless of arrival order.
* Deletes are tombstones (``deleted: true``, ``value: None``) and therefore
  compete with sets under the same deterministic tie-break.
* Applying the same ops in any order converges to the exact same canonical
  state, which can be verified byte-for-byte with json.dumps(sort_keys=True).
"""

from __future__ import annotations

import copy
import json
from typing import Any, Iterable

VALID_OP_TYPES = {"set", "delete"}


def empty_state() -> dict[str, Any]:
    return {"clock": 0, "fields": {}, "seenOpIds": []}


def order_key(clock: int, actor_id: str, op_id: str) -> tuple[int, str, str]:
    """Canonical deterministic order/tie-break key for LWW and branch merges."""
    return (int(clock), str(actor_id or ""), str(op_id or ""))


def normalize_state(raw: Any) -> dict[str, Any]:
    """Return a canonical, JSON-safe CRDT state snapshot."""
    if not isinstance(raw, dict):
        return empty_state()
    fields_raw = raw.get("fields")
    fields: dict[str, dict[str, Any]] = {}
    if isinstance(fields_raw, dict):
        for field, value in fields_raw.items():
            if not isinstance(field, str) or not isinstance(value, dict):
                continue
            fields[field] = {
                "actorId": str(value.get("actorId") or ""),
                "clock": int(value.get("clock") or 0),
                "deleted": bool(value.get("deleted", value.get("type") == "delete")),
                "opId": str(value.get("opId") or ""),
                "value": copy.deepcopy(value.get("value")),
            }
    seen_raw = raw.get("seenOpIds")
    seen = sorted({
        str(op_id) for op_id in seen_raw if isinstance(op_id, str) and op_id
    }) if isinstance(seen_raw, list) else []
    return {
        "clock": max(0, int(raw.get("clock") or 0)),
        "fields": fields,
        "seenOpIds": seen,
    }


def normalize_op(raw: dict[str, Any], *, actor_id: str | None = None) -> dict[str, Any]:
    op_type = str(raw.get("type") or "set")
    if op_type not in VALID_OP_TYPES:
        raise ValueError("Invalid collaboration op type")
    op_id = str(raw.get("opId") or "").strip()
    field = str(raw.get("field") or "").strip()
    if not op_id or len(op_id) > 128:
        raise ValueError("Invalid collaboration op id")
    if not field or len(field) > 256:
        raise ValueError("Invalid collaboration field")
    actor = actor_id if actor_id is not None else str(raw.get("actorId") or "")
    if not actor or len(actor) > 128:
        raise ValueError("Invalid collaboration actor id")
    clock_raw = raw.get("clock")
    if isinstance(clock_raw, bool) or not isinstance(clock_raw, (int, float)):
        raise ValueError("Invalid collaboration clock")
    if isinstance(clock_raw, float) and not clock_raw.is_integer():
        raise ValueError("Invalid collaboration clock")
    clock = int(clock_raw)
    if clock < 0 or clock > 9_007_199_254_740_991:
        raise ValueError("Invalid collaboration clock")
    value = copy.deepcopy(raw.get("value"))
    if op_type == "delete":
        value = None
    return {
        "opId": op_id,
        "actorId": actor,
        "clock": clock,
        "type": op_type,
        "field": field,
        "value": value,
    }


def apply_op(state: dict[str, Any], op: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """Apply one canonical op. Returns ``(state, applied)``; never mutates input."""
    current = normalize_state(state)
    op_id = str(op["opId"])
    seen = set(current["seenOpIds"])
    if op_id in seen:
        return current, False
    fields = dict(current["fields"])
    field = str(op["field"])
    candidate_key = order_key(op["clock"], op["actorId"], op_id)
    existing = fields.get(field)
    existing_key = (
        order_key(existing["clock"], existing["actorId"], existing["opId"])
        if existing is not None
        else None
    )
    if existing_key is None or candidate_key > existing_key:
        fields[field] = {
            "actorId": str(op["actorId"]),
            "clock": int(op["clock"]),
            "deleted": op.get("type") == "delete",
            "opId": op_id,
            "value": None if op.get("type") == "delete" else copy.deepcopy(op.get("value")),
        }
    seen.add(op_id)
    next_state = {
        "clock": max(current["clock"], int(op["clock"])),
        "fields": fields,
        "seenOpIds": sorted(seen),
    }
    return normalize_state(next_state), True


def apply_ops(
    state: dict[str, Any], ops: Iterable[dict[str, Any]]
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Apply ops in order, returning the resulting state and newly applied ops."""
    current = normalize_state(state)
    applied: list[dict[str, Any]] = []
    for op in ops:
        current, was_applied = apply_op(current, op)
        if was_applied:
            applied.append(op)
    return current, applied


def materialize(state: dict[str, Any]) -> dict[str, Any]:
    """Return visible field values (tombstones omitted)."""
    current = normalize_state(state)
    return {
        field: copy.deepcopy(entry["value"])
        for field, entry in sorted(current["fields"].items())
        if not entry["deleted"]
    }


def canonical_json(value: Any) -> str:
    """Canonical JSON used by parity tests across Python and TypeScript."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
