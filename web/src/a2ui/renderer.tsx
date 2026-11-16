import { useState } from "react";
import clsx from "clsx";
import { isBinding, isVisible, resolveText, resolveValue } from "./binding";
import { A2UIComponent, SurfaceState, rootComponents } from "./transport";

export type ActionHandler = (
  action: string,
  value?: string,
  context?: Record<string, unknown>,
  surfaceId?: string
) => void;

export interface DataChangeHandler {
  (surfaceId: string, path: string, value: unknown): void;
}

interface NodeProps {
  component: A2UIComponent;
  lookup: Map<string, A2UIComponent>;
  data: Record<string, unknown>;
  surfaceId: string;
  onAction: ActionHandler;
  onDataChange: DataChangeHandler;
}

const TONE_BORDER: Record<string, string> = {
  neutral: "border-white/10",
  info: "border-brand-cyan/35",
  success: "border-state-ok/35",
  warning: "border-state-warn/35",
  danger: "border-state-deny/35",
};
const TONE_TEXT: Record<string, string> = {
  neutral: "text-slate-200",
  info: "text-brand-cyan",
  success: "text-state-ok",
  warning: "text-state-warn",
  danger: "text-state-deny",
};
const TONE_BADGE: Record<string, string> = {
  neutral: "border-white/15 text-slate-300",
  info: "border-brand-cyan/40 bg-brand-cyan/10 text-brand-cyan",
  success: "border-state-ok/40 bg-state-ok/10 text-state-ok",
  warning: "border-state-warn/40 bg-state-warn/10 text-state-warn",
  danger: "border-state-deny/40 bg-state-deny/10 text-state-deny",
};
const TEXT_SIZE: Record<string, string> = {
  heading: "text-[16px] font-semibold",
  body: "text-[13px] leading-relaxed",
  caption: "text-[11px] leading-relaxed text-slate-400",
};
const INPUT_TYPE: Record<string, string> = {
  text: "text",
  number: "number",
  password: "password",
  email: "email",
};

function childNodes(component: A2UIComponent, lookup: Map<string, A2UIComponent>): A2UIComponent[] {
  return (component.children ?? [])
    .map((id) => (typeof id === "string" ? lookup.get(id) : undefined))
    .filter((child): child is A2UIComponent => Boolean(child));
}

function ButtonNode({ component, data, surfaceId, onAction }: NodeProps) {
  const label = resolveText(component.label, data);
  const action = String(component.action ?? "submit");
  const disabled = Boolean(component.disabled);
  return (
    <button
      type="button"
      className="btn-ghost w-fit"
      disabled={disabled}
      onClick={() => onAction(action, undefined, undefined, surfaceId)}
    >
      {label || "Run"}
    </button>
  );
}

function TextFieldNode({ component, data, surfaceId, onAction, onDataChange }: NodeProps) {
  const [draft, setDraft] = useState<string | null>(null);
  const binding = component.value;
  const resolved = resolveValue(binding, data);
  const value = draft ?? (resolved === null || resolved === undefined ? "" : String(resolved));
  const label = resolveText(component.label ?? component.name, data) || component.id;
  const placeholder = resolveText(component.placeholder, data) || "Type a value";
  const type = INPUT_TYPE[String(component.inputType ?? "text")] ?? "text";

  const commit = (next: string) => {
    if (isBinding(binding)) onDataChange(surfaceId, binding.path, next);
  };

  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={component.id} className="text-[11px] uppercase tracking-[0.14em] text-slate-400">
        {label}
      </label>
      {/* Implicit form submission keeps Enter IME-safe. */}
      <form
        className="flex items-center gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (value.trim()) {
            commit(value.trim());
            onAction("submit", value.trim(), undefined, surfaceId);
            setDraft(null);
          }
        }}
      >
        <input
          id={component.id}
          className="field"
          type={type}
          value={value}
          placeholder={placeholder}
          enterKeyHint="send"
          autoComplete="off"
          spellCheck={false}
          onChange={(event) => {
            setDraft(event.target.value);
            commit(event.target.value);
          }}
        />
        <button type="submit" className="btn-primary shrink-0" disabled={!value.trim()}>
          Send
        </button>
      </form>
    </div>
  );
}

function TableNode({ component, data }: NodeProps) {
  const columns = Array.isArray(component.columns)
    ? (component.columns as Array<{ key: string; label: string }>)
    : [];
  const rawRows = resolveValue(component.rows, data);
  const rows = Array.isArray(rawRows)
    ? (rawRows as Array<Record<string, unknown>>).slice(0, 50)
    : [];
  return (
    <div className="overflow-x-auto rounded-lg border border-white/[0.06]">
      <table className="w-full border-collapse text-[12px]">
        <thead>
          <tr className="bg-white/[0.04] text-left text-[10.5px] uppercase tracking-wider text-slate-400">
            {columns.map((column) => (
              <th key={column.key} className="px-3 py-2 font-medium">{column.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr key={`${component.id}-${index}`} className="border-t border-white/[0.05] text-slate-300">
              {columns.map((column) => (
                <td key={column.key} className="px-3 py-1.5 font-mono text-[11.5px]">
                  {row[column.key] === undefined || row[column.key] === null
                    ? "—"
                    : String(row[column.key])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      {component.caption ? (
        <p className="border-t border-white/[0.05] px-3 py-1.5 text-[10px] text-slate-400">
          {resolveText(component.caption, data)}
        </p>
      ) : null}
    </div>
  );
}

function TabsNode(props: NodeProps) {
  const { component, data, lookup } = props;
  const tabs = Array.isArray(component.tabs)
    ? (component.tabs as Array<{ id: string; label: string; content: string }>)
    : [];
  const initial = tabs.findIndex((tab) => tab.id === component.active);
  const [active, setActive] = useState(initial >= 0 ? initial : 0);
  const current = tabs[active];
  const content = current ? lookup.get(current.content) : undefined;
  return (
    <div className="flex flex-col gap-2">
      <div role="tablist" className="flex gap-1 border-b border-white/[0.08]">
        {tabs.map((tab, index) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={index === active}
            className={clsx(
              "px-3 py-1.5 text-[11px] transition-colors",
              index === active
                ? "border-b-2 border-brand-cyan text-brand-cyan"
                : "text-slate-400 hover:text-slate-200"
            )}
            onClick={() => setActive(index)}
          >
            {resolveText(tab.label, data)}
          </button>
        ))}
      </div>
      {content ? <ComponentNode {...props} component={content} /> : null}
    </div>
  );
}

function ComponentNode(props: NodeProps) {
  const { component, data, lookup, surfaceId, onAction } = props;
  if (!isVisible(component.visible, data)) return null;
  const tone = String(component.tone ?? "neutral");
  const children = childNodes(component, lookup);

  if (component.component === "Card") {
    return (
      <section className={clsx("animate-fadeUp rounded-2xl border bg-white/[0.05] p-4 backdrop-blur-xl", TONE_BORDER[tone] ?? TONE_BORDER.neutral)}>
        <header className="mb-3 flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 className="truncate text-[15px] font-semibold text-slate-100">
              {resolveText(component.title, data) || "Result card"}
            </h3>
            {component.subtitle ? (
              <p className="mt-0.5 truncate text-[12px] text-slate-400">
                {resolveText(component.subtitle, data)}
              </p>
            ) : null}
          </div>
          <span className="chip shrink-0 font-mono">{component.id}</span>
        </header>
        <div className="flex flex-col gap-3">
          {children.map((child) => <ComponentNode key={child.id} {...props} component={child} />)}
        </div>
      </section>
    );
  }
  if (component.component === "Text") {
    const variant = String(component.variant ?? "body");
    return (
      <p className={clsx(TEXT_SIZE[variant] ?? TEXT_SIZE.body, TONE_TEXT[tone] ?? TONE_TEXT.neutral)}>
        {resolveText(component.text, data)}
      </p>
    );
  }
  if (component.component === "Button") return <ButtonNode {...props} />;
  if (component.component === "TextField" || component.component === "Input") {
    return <TextFieldNode {...props} />;
  }
  if (component.component === "List") {
    const raw = resolveValue(component.items, data);
    const items = Array.isArray(raw) ? raw.map((item) => String(item)) : [];
    const ordered = Boolean(component.ordered);
    const ListTag = ordered ? "ol" : "ul";
    return (
      <ListTag className="flex flex-col gap-1.5">
        {items.map((item, index) => (
          <li key={`${component.id}-${index}`} className="flex items-start gap-2 rounded-lg border border-white/[0.06] bg-ink-950/40 px-3 py-2 text-[12px] text-slate-300">
            <span className="mt-0.5 font-mono text-[10px] text-brand-cyan">{ordered ? `${index + 1}.` : "•"}</span>
            <span className="min-w-0 break-words">{item}</span>
          </li>
        ))}
      </ListTag>
    );
  }
  if (component.component === "Table") return <TableNode {...props} />;
  if (component.component === "Progress") {
    const value = Number(resolveValue(component.value, data) ?? 0);
    const max = Number(component.max ?? 100) || 100;
    const percent = Math.max(0, Math.min(100, (value / max) * 100));
    return (
      <div className="flex flex-col gap-1.5" role="progressbar" aria-valuenow={value} aria-valuemin={0} aria-valuemax={max}>
        <div className="flex items-center justify-between text-[11px] text-slate-400">
          <span>{resolveText(component.label, data) || "Progress"}</span>
          <span className="font-mono text-brand-cyan">{Math.round(percent)}%</span>
        </div>
        <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/[0.07]">
          <div className={clsx("h-full rounded-full bg-gradient-to-r from-brand-cyan to-brand-violet transition-[width]", TONE_TEXT[tone] ?? "text-brand-cyan")} style={{ width: `${percent}%` }} />
        </div>
      </div>
    );
  }
  if (component.component === "Badge") {
    return (
      <span className={clsx("inline-flex w-fit items-center rounded-full border px-2.5 py-1 font-mono text-[10.5px] tracking-wide", TONE_BADGE[tone] ?? TONE_BADGE.neutral)}>
        {resolveText(component.text, data)}
      </span>
    );
  }
  if (component.component === "Tabs") return <TabsNode {...props} />;
  if (component.component === "Form") {
    return (
      <form
        className="flex flex-col gap-3 rounded-xl border border-white/[0.08] bg-white/[0.03] p-3"
        onSubmit={(event) => {
          event.preventDefault();
          onAction(String(component.action ?? "submit"), undefined, undefined, surfaceId);
        }}
      >
        {component.title ? <h4 className="text-[13px] font-semibold text-slate-100">{resolveText(component.title, data)}</h4> : null}
        {children.map((child) => <ComponentNode key={child.id} {...props} component={child} />)}
        <button type="submit" className="btn-primary w-fit">{resolveText(component.submitLabel, data) || "Submit"}</button>
      </form>
    );
  }
  if (component.component === "Column") {
    return <div className="flex flex-col gap-2">{children.map((child) => <ComponentNode key={child.id} {...props} component={child} />)}</div>;
  }
  // Divider
  return <hr className="border-0 border-t border-white/[0.08]" />;
}

export function A2UIRenderer({
  surfaces,
  onAction,
  onDataChange,
}: {
  surfaces: SurfaceState[];
  onAction: ActionHandler;
  onDataChange: DataChangeHandler;
}) {
  if (surfaces.length === 0) {
    return (
      <div className="flex h-full min-h-[220px] flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-white/10 text-center">
        <p className="text-[13px] text-slate-400">No UI surface received yet</p>
        <p className="text-[11px] text-slate-400">Submit an intent and the agent streams surfaces down as data</p>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-5">
      {surfaces.map((surface) => {
        const list = Array.from(surface.components.values());
        const roots = rootComponents(list);
        const lookup = new Map(list.map((component) => [component.id, component]));
        return (
          <section key={surface.surfaceId} className="flex flex-col gap-2">
            <div className="flex items-center gap-2">
              <span className="chip font-mono text-brand-cyan">surface:{surface.surfaceId}</span>
              <span className="text-[10px] text-slate-400">{list.length} components · bound data model</span>
            </div>
            {roots.map((component) => (
              <ComponentNode
                key={component.id}
                component={component}
                lookup={lookup}
                data={surface.dataModel}
                surfaceId={surface.surfaceId}
                onAction={onAction}
                onDataChange={onDataChange}
              />
            ))}
          </section>
        );
      })}
    </div>
  );
}
