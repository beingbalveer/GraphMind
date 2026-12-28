import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import {
  applyCollabOp,
  applyCollabOps,
  canonicalStringify,
  createLocalDeleteOp,
  createLocalOp,
  emptyCollabState,
  materializeCollab,
  normalizeCollabOp,
  type CollaborationOp,
} from "../crdt";

const fixture = JSON.parse(
  fs.readFileSync(
    path.resolve(__dirname, "../../../../../api/tests/fixtures/collab_crdt_vectors.json"),
    "utf-8",
  ),
) as {
  vectors: Array<{
    name: string;
    ops: CollaborationOp[];
    expectedCanonical: string;
    expectedValues: Record<string, unknown>;
  }>;
};

describe("collaboration CRDT parity with Python", () => {
  it.each(fixture.vectors.map((vector) => [vector.name, vector] as const))(
    "matches shared canonical vector %s",
    (_name, vector) => {
      const forward = applyCollabOps(emptyCollabState(), vector.ops).state;
      const reversed = applyCollabOps(emptyCollabState(), [...vector.ops].reverse()).state;
      const rotated = applyCollabOps(emptyCollabState(), [
        ...vector.ops.slice(1),
        vector.ops[0],
      ]).state;
      expect(canonicalStringify(forward)).toBe(vector.expectedCanonical);
      expect(canonicalStringify(reversed)).toBe(vector.expectedCanonical);
      expect(canonicalStringify(rotated)).toBe(vector.expectedCanonical);
      expect(materializeCollab(forward)).toEqual(vector.expectedValues);
    },
  );

  it("deduplicates retried op ids without changing state", () => {
    const op = createLocalOp("alice", 1, "positions.segment:r", { x: 1, y: 2 }, "op-dupe");
    const first = applyCollabOp(emptyCollabState(), op);
    const second = applyCollabOp(first.state, { ...op, value: { x: 999, y: 999 } });
    expect(second.applied).toBe(false);
    expect(canonicalStringify(second.state)).toBe(canonicalStringify(first.state));
  });

  it("uses deterministic order ties and tombstones", () => {
    const a = createLocalOp("alice", 5, "positions.segment:r", { x: 1, y: 1 }, "op-a");
    const b = createLocalOp("bob", 5, "positions.segment:r", { x: 2, y: 2 }, "op-b");
    const ab = applyCollabOps(emptyCollabState(), [a, b]).state;
    const ba = applyCollabOps(emptyCollabState(), [b, a]).state;
    expect(canonicalStringify(ab)).toBe(canonicalStringify(ba));
    expect(materializeCollab(ab)["positions.segment:r"]).toEqual({ x: 2, y: 2 });
    const tombstone = createLocalDeleteOp("carol", 6, "positions.segment:r", "op-del");
    const deleted = applyCollabOps(ab, [tombstone]).state;
    expect(materializeCollab(deleted)["positions.segment:r"]).toBeUndefined();
  });

  it("rejects malformed ops", () => {
    expect(() => normalizeCollabOp({ opId: "", actorId: "a", clock: 1, field: "x" })).toThrow();
    expect(() =>
      normalizeCollabOp({ opId: "o", actorId: "a", clock: -1, field: "x", type: "set" }),
    ).toThrow();
    expect(() =>
      normalizeCollabOp({ opId: "o", actorId: "a", clock: 1, field: "x", type: "move" }),
    ).toThrow();
  });
});
