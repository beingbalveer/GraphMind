/**
 * Deterministic LWW-register CRDT matching apps/api/src/services/collab_crdt.py.
 * Canonical state serialization is byte-for-byte comparable across runtimes.
 */

export type CollabOpType = "set" | "delete";

export interface CollaborationOp {
  opId: string;
  actorId: string;
  clock: number;
  type: CollabOpType;
  field: string;
  value: unknown;
}

export interface CollaborationFieldEntry {
  actorId: string;
  clock: number;
  deleted: boolean;
  opId: string;
  value: unknown;
}

export interface CollaborationState {
  clock: number;
  fields: Record<string, CollaborationFieldEntry>;
  seenOpIds: string[];
}

export function emptyCollabState(): CollaborationState {
  return { clock: 0, fields: {}, seenOpIds: [] };
}

export function collabOrderKey(clock: number, actorId: string, opId: string): [number, string, string] {
  return [Number.isFinite(clock) ? Math.max(0, Math.trunc(clock)) : 0, actorId || "", opId || ""];
}

export function compareOrderKeys(a: [number, string, string], b: [number, string, string]): number {
  if (a[0] !== b[0]) return a[0] - b[0];
  if (a[1] !== b[1]) return a[1] < b[1] ? -1 : 1;
  if (a[2] !== b[2]) return a[2] < b[2] ? -1 : 1;
  return 0;
}

function cloneValue(value: unknown): unknown {
  if (value === undefined) return null;
  return JSON.parse(JSON.stringify(value));
}

export function normalizeCollabState(raw: unknown): CollaborationState {
  if (!raw || typeof raw !== "object") return emptyCollabState();
  const source = raw as Record<string, unknown>;
  const fields: Record<string, CollaborationFieldEntry> = {};
  if (source.fields && typeof source.fields === "object") {
    for (const [field, entryRaw] of Object.entries(source.fields as Record<string, unknown>)) {
      if (!field || !entryRaw || typeof entryRaw !== "object") continue;
      const entry = entryRaw as Record<string, unknown>;
      fields[field] = {
        actorId: String(entry.actorId ?? ""),
        clock: Number.isFinite(Number(entry.clock)) ? Math.max(0, Math.trunc(Number(entry.clock))) : 0,
        deleted: Boolean(entry.deleted ?? entry.type === "delete"),
        opId: String(entry.opId ?? ""),
        value: entry.value === undefined ? null : cloneValue(entry.value),
      };
    }
  }
  const seen = Array.isArray(source.seenOpIds)
    ? Array.from(new Set(source.seenOpIds.filter((id): id is string => typeof id === "string" && id.length > 0))).sort()
    : [];
  const clock = Number(source.clock);
  return { clock: Number.isFinite(clock) ? Math.max(0, Math.trunc(clock)) : 0, fields, seenOpIds: seen };
}

export function normalizeCollabOp(raw: unknown): CollaborationOp {
  if (!raw || typeof raw !== "object") throw new Error("Invalid collaboration op");
  const source = raw as Record<string, unknown>;
  const type = (source.type ?? "set") as CollabOpType;
  if (type !== "set" && type !== "delete") throw new Error("Invalid collaboration op type");
  const opId = String(source.opId ?? "").trim();
  const field = String(source.field ?? "").trim();
  if (!opId || opId.length > 128) throw new Error("Invalid collaboration op id");
  if (!field || field.length > 256) throw new Error("Invalid collaboration field");
  const actorId = String(source.actorId ?? "");
  if (!actorId || actorId.length > 128) throw new Error("Invalid collaboration actor id");
  const clock = Number(source.clock);
  if (!Number.isInteger(clock) || clock < 0 || clock > Number.MAX_SAFE_INTEGER) {
    throw new Error("Invalid collaboration clock");
  }
  return {
    opId,
    actorId,
    clock,
    type,
    field,
    value: type === "delete" ? null : cloneValue(source.value),
  };
}

export function applyCollabOp(
  state: CollaborationState,
  op: CollaborationOp,
): { state: CollaborationState; applied: boolean } {
  const current = normalizeCollabState(state);
  if (current.seenOpIds.includes(op.opId)) return { state: current, applied: false };
  const fields = { ...current.fields };
  const existing = fields[op.field];
  const candidate = collabOrderKey(op.clock, op.actorId, op.opId);
  const existingKey = existing ? collabOrderKey(existing.clock, existing.actorId, existing.opId) : null;
  if (existingKey === null || compareOrderKeys(candidate, existingKey) > 0) {
    fields[op.field] = {
      actorId: op.actorId,
      clock: op.clock,
      deleted: op.type === "delete",
      opId: op.opId,
      value: op.type === "delete" ? null : cloneValue(op.value),
    };
  }
  const seen = Array.from(new Set([...current.seenOpIds, op.opId])).sort();
  return {
    state: normalizeCollabState({
      clock: Math.max(current.clock, op.clock),
      fields,
      seenOpIds: seen,
    }),
    applied: true,
  };
}

export function applyCollabOps(
  state: CollaborationState,
  ops: CollaborationOp[],
): { state: CollaborationState; applied: CollaborationOp[] } {
  let current = normalizeCollabState(state);
  const applied: CollaborationOp[] = [];
  for (const op of ops) {
    const next = applyCollabOp(current, op);
    current = next.state;
    if (next.applied) applied.push(op);
  }
  return { state: current, applied };
}

export function materializeCollab(state: CollaborationState): Record<string, unknown> {
  const current = normalizeCollabState(state);
  const visible: Record<string, unknown> = {};
  for (const field of Object.keys(current.fields).sort()) {
    const entry = current.fields[field];
    if (!entry.deleted) visible[field] = cloneValue(entry.value);
  }
  return visible;
}

function sortedValue(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(sortedValue);
  if (value && typeof value === "object") {
    const source = value as Record<string, unknown>;
    const sorted: Record<string, unknown> = {};
    for (const key of Object.keys(source).sort()) sorted[key] = sortedValue(source[key]);
    return sorted;
  }
  return value;
}

export function canonicalStringify(value: unknown): string {
  return JSON.stringify(sortedValue(value));
}

export function createLocalOp(
  actorId: string,
  clock: number,
  field: string,
  value: unknown,
  opId?: string,
): CollaborationOp {
  const generated = opId ?? `op_${actorId}_${clock}_${Math.random().toString(36).slice(2, 10)}`;
  return normalizeCollabOp({
    opId: generated,
    actorId,
    clock,
    type: "set",
    field,
    value,
  });
}

export function createLocalDeleteOp(
  actorId: string,
  clock: number,
  field: string,
  opId?: string,
): CollaborationOp {
  const generated = opId ?? `op_${actorId}_${clock}_${Math.random().toString(36).slice(2, 10)}`;
  return normalizeCollabOp({
    opId: generated,
    actorId,
    clock,
    type: "delete",
    field,
    value: null,
  });
}
