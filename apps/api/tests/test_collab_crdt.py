import itertools
import json
from pathlib import Path

from services import collab_crdt

VECTORS = json.loads(
    (Path(__file__).parent / "fixtures" / "collab_crdt_vectors.json").read_text()
)["vectors"]


def test_shared_vectors_converge_under_all_permutations() -> None:
    for vector in VECTORS:
        ops = vector["ops"]
        for order in itertools.permutations(ops):
            state, _ = collab_crdt.apply_ops(collab_crdt.empty_state(), list(order))
            assert collab_crdt.canonical_json(state) == vector["expectedCanonical"], (
                vector["name"],
                order,
            )
            assert collab_crdt.materialize(state) == vector["expectedValues"]


def test_idempotent_duplicate_ops_do_not_change_state() -> None:
    state, applied = collab_crdt.apply_ops(collab_crdt.empty_state(), VECTORS[0]["ops"])
    duplicate = VECTORS[0]["ops"][-1]
    next_state, applied_again = collab_crdt.apply_op(state, duplicate)
    assert applied_again is False
    assert next_state == state
    assert collab_crdt.canonical_json(next_state) == collab_crdt.canonical_json(state)


def test_concurrent_edits_are_order_independent() -> None:
    alice = {
        "opId": "a-1", "actorId": "alice", "clock": 4,
        "type": "set", "field": "positions.segment:r", "value": {"x": 100, "y": 200},
    }
    bob = {
        "opId": "b-1", "actorId": "bob", "clock": 4,
        "type": "set", "field": "positions.segment:r", "value": {"x": 300, "y": 400},
    }
    first, _ = collab_crdt.apply_ops(collab_crdt.empty_state(), [alice, bob])
    second, _ = collab_crdt.apply_ops(collab_crdt.empty_state(), [bob, alice])
    assert collab_crdt.canonical_json(first) == collab_crdt.canonical_json(second)
    # Deterministic tie-break picks the lexicographically larger actor id.
    assert collab_crdt.materialize(first)["positions.segment:r"] == {"x": 300, "y": 400}


def test_delete_tombstone_and_later_set_resolution() -> None:
    delete_op = {
        "opId": "del-1", "actorId": "bob", "clock": 5,
        "type": "delete", "field": "positions.segment:x", "value": None,
    }
    state, _ = collab_crdt.apply_ops(collab_crdt.empty_state(), [
        {"opId": "set-1", "actorId": "alice", "clock": 2, "type": "set",
         "field": "positions.segment:x", "value": {"x": 1, "y": 2}},
        delete_op,
    ])
    assert "positions.segment:x" not in collab_crdt.materialize(state)
    state_after, _ = collab_crdt.apply_op(state, {
        "opId": "set-2", "actorId": "carol", "clock": 6, "type": "set",
        "field": "positions.segment:x", "value": {"x": 9, "y": 8},
    })
    assert collab_crdt.materialize(state_after)["positions.segment:x"] == {"x": 9, "y": 8}
    # Re-applying the older tombstone after the newer set cannot delete it.
    replayed, _ = collab_crdt.apply_op(state_after, delete_op)
    assert replayed == state_after


def test_invalid_ops_are_rejected() -> None:
    for raw in [
        {"opId": "", "actorId": "a", "clock": 1, "type": "set", "field": "x", "value": 1},
        {"opId": "o", "actorId": "a", "clock": -1, "type": "set", "field": "x", "value": 1},
        {"opId": "o", "actorId": "a", "clock": 1, "type": "move", "field": "x", "value": 1},
        {"opId": "o", "actorId": "a", "clock": 1, "type": "set", "field": "", "value": 1},
    ]:
        try:
            collab_crdt.normalize_op(raw)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Invalid op accepted: {raw}")
