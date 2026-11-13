export type ComponentKind = "Card" | "Text" | "Button" | "Input" | "List";
export type MessageOp = "create" | "update" | "delete";

export interface A2UIComponent {
  id: string;
  kind: ComponentKind;
  props: Record<string, unknown>;
  children?: string[];
}

export interface A2UIMessage {
  version: "0.1";
  seq: number;
  op: MessageOp;
  components: A2UIComponent[];
  data?: Record<string, unknown>;
}

export interface ApplyResult {
  ok: boolean;
  reason?: string;
}

export const ALLOWED_KINDS: readonly ComponentKind[] = ["Card", "Text", "Button", "Input", "List"];

export const ALLOWED_PROPS: Record<ComponentKind, readonly string[]> = {
  Card: ["title", "subtitle", "tone"],
  Text: ["text", "variant", "tone"],
  Button: ["label", "action", "disabled"],
  Input: ["label", "placeholder", "value", "name", "inputType"],
  List: ["items", "ordered"],
};

const ID_PATTERN = /^[A-Za-z][A-Za-z0-9_-]{0,63}$/;

/**
 * Apply one UI message to the component state.
 * Aligned with the backend schema: unknown components, illegal properties, dangling references,
 * and duplicate/missing targets are all rejected.
 */
export function applyMessage(
  state: Map<string, A2UIComponent>,
  message: A2UIMessage
): ApplyResult {
  if (!message || message.version !== "0.1") {
    return { ok: false, reason: "Unsupported UI protocol version" };
  }
  if (!["create", "update", "delete"].includes(message.op)) {
    return { ok: false, reason: `Unknown operation ${String(message.op)}` };
  }
  if (!Array.isArray(message.components) || message.components.length === 0) {
    return { ok: false, reason: "Message contains no components" };
  }

  const incoming = new Set(message.components.map((item) => item.id));
  const known = new Set(state.keys());

  for (const component of message.components) {
    if (!ID_PATTERN.test(component.id)) {
      return { ok: false, reason: `Illegal component id: ${component.id}` };
    }
    if (!ALLOWED_KINDS.includes(component.kind)) {
      return { ok: false, reason: `Unknown component: ${String(component.kind)}` };
    }
    const allowed = ALLOWED_PROPS[component.kind];
    const extra = Object.keys(component.props ?? {}).filter((key) => !allowed.includes(key));
    if (extra.length > 0) {
      return { ok: false, reason: `${component.kind} has illegal property: ${extra.join(", ")}` };
    }
    for (const child of component.children ?? []) {
      if (!known.has(child) && !incoming.has(child)) {
        return { ok: false, reason: `Dangling child component reference: ${child}` };
      }
    }
  }

  if (message.op === "create") {
    for (const component of message.components) {
      if (state.has(component.id)) {
        return { ok: false, reason: `Component already exists: ${component.id}` };
      }
      state.set(component.id, component);
    }
  } else if (message.op === "update") {
    for (const component of message.components) {
      if (!state.has(component.id)) {
        return { ok: false, reason: `Component to update does not exist: ${component.id}` };
      }
      state.set(component.id, component);
    }
  } else {
    for (const component of message.components) {
      state.delete(component.id);
    }
  }

  return { ok: true };
}

/** Render only the root nodes that are not referenced by any component. */
export function rootComponents(components: A2UIComponent[]): A2UIComponent[] {
  const referenced = new Set<string>();
  for (const component of components) {
    for (const child of component.children ?? []) {
      referenced.add(child);
    }
  }
  return components.filter((component) => !referenced.has(component.id));
}
