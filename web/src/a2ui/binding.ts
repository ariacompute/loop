/**
 * Restricted JSON Pointer binding evaluation for the A2UI v0.9 loop profile.
 * Pure data lookup only — no eval, no dynamic property access on host objects.
 */

export type Scalar = string | number | boolean | null;

const SEGMENT = /^[A-Za-z_][A-Za-z0-9_-]{0,63}$/;
const INDEX = /^\d{1,4}$/;
const FORBIDDEN = new Set(["__proto__", "constructor", "prototype", "__class__", "__dict__"]);
const MAX_DEPTH = 12;

export const MISSING: unique symbol = Symbol("a2ui-missing");

export function isBinding(value: unknown): value is { path: string } {
  return (
    typeof value === "object" &&
    value !== null &&
    !Array.isArray(value) &&
    Object.keys(value).length === 1 &&
    typeof (value as { path?: unknown }).path === "string"
  );
}

export function parsePointer(pointer: unknown): string[] {
  if (typeof pointer !== "string" || pointer.length > 512) {
    throw new Error("Binding path must be a short string");
  }
  if (pointer === "" || pointer === "/") return [];
  const body = pointer.startsWith("/") ? pointer.slice(1) : pointer;
  if (body === "") return [];
  const parts = body.split("/");
  if (parts.length > MAX_DEPTH) throw new Error("Binding path is too deep");
  for (const part of parts) {
    if (!part || FORBIDDEN.has(part) || !SEGMENT.test(part)) {
      throw new Error("Binding path has an unsafe segment");
    }
  }
  return parts;
}

export function resolvePath(
  data: unknown,
  pointer: string,
  item?: unknown
): unknown {
  const parts = parsePointer(pointer);
  if (parts.length === 0) return data;
  let current: unknown = pointer.startsWith("/") || item === undefined ? data : item;
  for (const part of parts) {
    if (typeof current === "object" && current !== null && !Array.isArray(current)) {
      const record = current as Record<string, unknown>;
      if (!Object.prototype.hasOwnProperty.call(record, part)) return MISSING;
      current = record[part];
    } else if (Array.isArray(current)) {
      if (!INDEX.test(part) || Number(part) >= current.length) return MISSING;
      current = current[Number(part)];
    } else {
      return MISSING;
    }
  }
  return current;
}

export function resolveValue(value: unknown, data: unknown, item?: unknown): unknown {
  if (isBinding(value)) {
    const found = resolvePath(data, value.path, item);
    return found === MISSING ? null : found;
  }
  return value;
}

export function resolveText(value: unknown, data: unknown, item?: unknown): string {
  const resolved = resolveValue(value, data, item);
  if (resolved === null || resolved === undefined) return "";
  if (typeof resolved === "object") return JSON.stringify(resolved);
  return String(resolved);
}

export function isVisible(condition: unknown, data: unknown, item?: unknown): boolean {
  if (condition === undefined || condition === null) return true;
  if (typeof condition === "boolean") return condition;
  if (
    typeof condition === "object" &&
    condition !== null &&
    Object.keys(condition).every((key) => key === "path" || key === "equals") &&
    Object.prototype.hasOwnProperty.call(condition, "path")
  ) {
    const descriptor = condition as { path: unknown; equals?: unknown };
    if (typeof descriptor.path !== "string") return false;
    const found = resolvePath(data, descriptor.path, item);
    if (found === MISSING) return false;
    if ("equals" in descriptor) {
      const expected = descriptor.equals;
      if (!["string", "number", "boolean"].includes(typeof expected) && expected !== null) {
        return false;
      }
      return found === expected;
    }
    return Boolean(found);
  }
  return false;
}

export function upsert(
  data: Record<string, unknown>,
  pointer: string,
  value: unknown,
  remove = false
): void {
  const parts = parsePointer(pointer);
  if (parts.length === 0) {
    for (const key of Object.keys(data)) delete data[key];
    if (!remove && value && typeof value === "object" && !Array.isArray(value)) {
      Object.assign(data, value);
    }
    return;
  }
  let current = data;
  for (const part of parts.slice(0, -1)) {
    const child = current[part];
    if (!child || typeof child !== "object" || Array.isArray(child)) {
      current[part] = {};
    }
    current = current[part] as Record<string, unknown>;
  }
  const leaf = parts[parts.length - 1];
  if (remove) delete current[leaf];
  else current[leaf] = value;
}
