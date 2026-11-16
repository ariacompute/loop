/** A2UI v0.9 loop-profile wire types, whitelist mirror and per-surface keyed patch. */

import { upsert } from "./binding";

export type ComponentKind =
  | "Card"
  | "Text"
  | "Button"
  | "TextField"
  | "Input"
  | "List"
  | "Table"
  | "Progress"
  | "Badge"
  | "Tabs"
  | "Form"
  | "Column"
  | "Divider";

export interface A2UIComponent {
  id: string;
  component: ComponentKind;
  children?: unknown[];
  visible?: unknown;
  [prop: string]: unknown;
}

export interface CreateSurfaceOp {
  surfaceId: string;
  catalogId?: string;
  sendDataModel?: boolean;
}
export interface UpdateComponentsOp {
  surfaceId: string;
  components: A2UIComponent[];
  remove?: string[];
}
export interface UpdateDataModelOp {
  surfaceId: string;
  path: string;
  value?: unknown;
}
export interface DeleteSurfaceOp {
  surfaceId: string;
}
export interface ActionOp {
  name: string;
  surfaceId: string;
  sourceComponentId?: string;
  context?: Record<string, unknown>;
  timestamp?: string;
}

export interface A2UIMessage {
  version: "v0.9";
  seq: number;
  createSurface?: CreateSurfaceOp;
  updateComponents?: UpdateComponentsOp;
  updateDataModel?: UpdateDataModelOp;
  deleteSurface?: DeleteSurfaceOp;
  action?: ActionOp;
}

export interface ApplyResult {
  ok: boolean;
  reason?: string;
}

export interface SurfaceState {
  surfaceId: string;
  components: Map<string, A2UIComponent>;
  dataModel: Record<string, unknown>;
  seq: number;
}

export const OPERATIONS = [
  "createSurface",
  "updateComponents",
  "updateDataModel",
  "deleteSurface",
  "action",
] as const;

export type OperationKind = (typeof OPERATIONS)[number];

export const ALLOWED_KINDS: readonly ComponentKind[] = [
  "Card", "Text", "Button", "TextField", "Input", "List",
  "Table", "Progress", "Badge", "Tabs", "Form", "Column", "Divider",
];

export const ALLOWED_PROPS: Record<ComponentKind, readonly string[]> = {
  Card: ["title", "subtitle", "tone", "children", "visible"],
  Text: ["text", "variant", "tone", "visible"],
  Button: ["label", "action", "disabled", "tone", "visible"],
  TextField: ["label", "placeholder", "value", "name", "inputType", "tone", "visible"],
  Input: ["label", "placeholder", "value", "name", "inputType", "tone", "visible"],
  List: ["items", "ordered", "tone", "visible"],
  Table: ["columns", "rows", "caption", "tone", "visible"],
  Progress: ["value", "label", "max", "tone", "visible"],
  Badge: ["text", "tone", "visible"],
  Tabs: ["tabs", "active", "tone", "visible"],
  Form: ["title", "submitLabel", "action", "tone", "children", "visible"],
  Column: ["children", "tone", "visible"],
  Divider: ["tone", "visible"],
};

const STRUCTURAL = new Set(["id", "component", "children", "visible"]);
const ID_PATTERN = /^[A-Za-z][A-Za-z0-9_-]{0,63}$/;
const ACTION_PATTERN = /^[a-z][a-z0-9_:.-]{0,63}$/;
const TONES = new Set(["neutral", "info", "success", "warning", "danger"]);
const VARIANTS = new Set(["body", "caption", "heading"]);
const INPUT_TYPES = new Set(["text", "number", "password", "email"]);
const REQUIRED: Partial<Record<ComponentKind, string[]>> = {
  Text: ["text"], Button: ["label"], List: ["items"],
  Table: ["columns", "rows"], Badge: ["text"], Tabs: ["tabs"],
};

function isBindingShape(value: unknown): boolean {
  return (
    typeof value === "object" && value !== null && !Array.isArray(value) &&
    Object.keys(value).length === 1 && typeof (value as { path?: unknown }).path === "string"
  );
}

/** Validate a single flat component against the mirrored catalog. */
export function validateComponent(component: A2UIComponent): string | null {
  if (!component || typeof component !== "object") return "Invalid component";
  if (typeof component.id !== "string" || !ID_PATTERN.test(component.id)) {
    return `Illegal component id: ${String(component?.id)}`;
  }
  if (!ALLOWED_KINDS.includes(component.component)) {
    return `Unknown component: ${String(component.component)}`;
  }
  if (Object.prototype.hasOwnProperty.call(component, "props")) {
    return "Nested props are not allowed in v0.9";
  }
  for (const [key, value] of Object.entries(component)) {
    if (STRUCTURAL.has(key)) continue;
    if (!ALLOWED_PROPS[component.component].includes(key)) {
      return `${component.component} has illegal property: ${key}`;
    }
    if (key === "tone" && typeof value === "string" && !TONES.has(value)) {
      return `Invalid tone: ${value}`;
    }
    if (key === "variant" && typeof value === "string" && !VARIANTS.has(value)) {
      return `Invalid variant: ${value}`;
    }
    if (key === "inputType" && typeof value === "string" && !INPUT_TYPES.has(value)) {
      return `Invalid inputType: ${value}`;
    }
    if (key === "action" && typeof value === "string" && !ACTION_PATTERN.test(value)) {
      return `Invalid action: ${value}`;
    }
  }
  for (const key of REQUIRED[component.component] ?? []) {
    if (Object.prototype.hasOwnProperty.call(component, key) === false) {
      return `${component.component} is missing ${key}`;
    }
  }
  if (component.visible !== undefined) {
    if (typeof component.visible !== "boolean" && component.visible !== null) {
      if (
        !isBindingShape(component.visible) &&
        !(
          typeof component.visible === "object" &&
          component.visible !== null &&
          Object.keys(component.visible as object).every((k) => k === "path" || k === "equals")
        )
      ) {
        return "Invalid visibility condition";
      }
    }
  }
  if (component.children !== undefined) {
    if (!Array.isArray(component.children) || component.children.length > 50) {
      return "Invalid children list";
    }
  }
  return null;
}

/** Apply one envelope message to per-surface state; reject the whole message on any error. */
export function applyMessage(
  surfaces: Map<string, SurfaceState>,
  message: A2UIMessage
): ApplyResult {
  if (!message || message.version !== "v0.9") {
    return { ok: false, reason: "Unsupported UI protocol version" };
  }
  const record = message as unknown as Record<string, unknown>;
  const kinds = OPERATIONS.filter((key) => record[key] !== undefined);
  if (kinds.length !== 1) {
    return { ok: false, reason: "Message must contain exactly one operation" };
  }
  const kind = kinds[0];
  const op = record[kind] as Record<string, unknown>;
  const surfaceId = op?.surfaceId;
  if (typeof surfaceId !== "string" || !ID_PATTERN.test(surfaceId)) {
    return { ok: false, reason: `Illegal surface id: ${String(surfaceId)}` };
  }

  if (kind === "createSurface") {
    if (surfaces.has(surfaceId)) {
      return { ok: false, reason: `Surface already exists: ${surfaceId}` };
    }
    surfaces.set(surfaceId, {
      surfaceId,
      components: new Map(),
      dataModel: {},
      seq: message.seq,
    });
    return { ok: true };
  }

  const surface = surfaces.get(surfaceId);
  if (!surface) return { ok: false, reason: `Unknown surface: ${surfaceId}` };

  if (kind === "deleteSurface") {
    surfaces.delete(surfaceId);
    return { ok: true };
  }
  if (kind === "updateDataModel") {
    const { path, value } = op as unknown as UpdateDataModelOp;
    if (typeof path !== "string") return { ok: false, reason: "Invalid data path" };
    try {
      upsert(surface.dataModel, path, value, !("value" in op));
    } catch {
      return { ok: false, reason: "Invalid data path" };
    }
    return { ok: true };
  }

  // updateComponents: validate every component before applying any.
  const payload = op as unknown as UpdateComponentsOp;
  const components = payload.components;
  const remove = payload.remove ?? [];
  if (!Array.isArray(components) && !Array.isArray(remove)) {
    return { ok: false, reason: "updateComponents needs components or remove" };
  }
  const incoming = new Map<string, A2UIComponent>();
  for (const component of components ?? []) {
    const error = validateComponent(component);
    if (error) return { ok: false, reason: error };
    if (incoming.has(component.id)) return { ok: false, reason: `Duplicate id in message: ${component.id}` };
    incoming.set(component.id, component);
  }
  const known = new Set(surface.components.keys());
  for (const component of incoming.values()) {
    for (const child of component.children ?? []) {
      const childId = typeof child === "string" ? child : (child as { componentId?: string })?.componentId;
      if (childId && !known.has(childId) && !incoming.has(childId)) {
        return { ok: false, reason: `Dangling child reference: ${childId}` };
      }
    }
  }
  for (const id of remove) {
    if (!known.has(id)) return { ok: false, reason: `Component to remove does not exist: ${id}` };
  }
  for (const id of remove) surface.components.delete(id);
  // Keyed patch: replace by id, preserving unrelated entries (no whole-table rebuild).
  for (const [id, component] of incoming) surface.components.set(id, component);
  return { ok: true };
}

/** Roots are components not referenced by any parent's children list. */
export function rootComponents(components: A2UIComponent[]): A2UIComponent[] {
  const referenced = new Set<string>();
  for (const component of components) {
    for (const child of component.children ?? []) {
      if (typeof child === "string") referenced.add(child);
      else if (child && typeof child === "object" && "componentId" in child) {
        referenced.add(String((child as { componentId: unknown }).componentId));
      }
    }
  }
  return components.filter((component) => !referenced.has(component.id));
}
