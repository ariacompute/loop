import { useState } from "react";
import clsx from "clsx";
import { A2UIComponent, rootComponents } from "./transport";

export type ActionHandler = (action: string, value?: string) => void;

interface NodeProps {
  component: A2UIComponent;
  lookup: Map<string, A2UIComponent>;
  onAction: ActionHandler;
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

function InputNode({ component, onAction }: Omit<NodeProps, "lookup">) {
  const [value, setValue] = useState(String(component.props.value ?? ""));
  const label = String(component.props.label ?? component.props.name ?? component.id);
  const placeholder = String(component.props.placeholder ?? "Type a command and press Enter");
  const type = INPUT_TYPE[String(component.props.inputType ?? "text")] ?? "text";

  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={component.id} className="text-[11px] uppercase tracking-[0.14em] text-slate-400">
        {label}
      </label>
      {/* Implicit form submission lets the browser handle Enter: a Return during IME composition does not trigger send */}
      <form
        className="flex items-center gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (value.trim()) onAction("submit", value.trim());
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
          onChange={(event) => setValue(event.target.value)}
        />
        <button type="submit" className="btn-primary shrink-0" disabled={!value.trim()}>
          Send
        </button>
      </form>
    </div>
  );
}

function ComponentNode({ component, lookup, onAction }: NodeProps) {
  const children = (component.children ?? [])
    .map((id) => lookup.get(id))
    .filter((child): child is A2UIComponent => Boolean(child));

  const tone = String(component.props.tone ?? "neutral");

  if (component.kind === "Card") {
    return (
      <section className={clsx("animate-fadeUp rounded-2xl border bg-white/[0.05] p-4 backdrop-blur-xl", TONE_BORDER[tone] ?? TONE_BORDER.neutral)}>
        <header className="mb-3 flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 className="truncate text-[15px] font-semibold text-slate-100">
              {String(component.props.title ?? "Result card")}
            </h3>
            {component.props.subtitle ? (
              <p className="mt-0.5 truncate text-[12px] text-slate-400">
                {String(component.props.subtitle)}
              </p>
            ) : null}
          </div>
          <span className="chip shrink-0 font-mono">{component.id}</span>
        </header>
        <div className="flex flex-col gap-3">
          {children.map((child) => (
            <ComponentNode key={child.id} component={child} lookup={lookup} onAction={onAction} />
          ))}
        </div>
      </section>
    );
  }

  if (component.kind === "Text") {
    const variant = String(component.props.variant ?? "body");
    return (
      <p className={clsx(TEXT_SIZE[variant] ?? TEXT_SIZE.body, TONE_TEXT[tone] ?? TONE_TEXT.neutral)}>
        {String(component.props.text ?? "")}
      </p>
    );
  }

  if (component.kind === "Button") {
    const disabled = Boolean(component.props.disabled);
    return (
      <button
        type="button"
        className="btn-ghost w-fit"
        disabled={disabled}
        onClick={() => onAction(String(component.props.action ?? "submit"))}
      >
        {String(component.props.label ?? "Run")}
      </button>
    );
  }

  if (component.kind === "Input") {
    return <InputNode component={component} onAction={onAction} />;
  }

  const items = Array.isArray(component.props.items)
    ? (component.props.items as unknown[]).map((item) => String(item))
    : [];
  const ordered = Boolean(component.props.ordered);

  return (
    <ul className="flex flex-col gap-1.5">
      {items.map((item, index) => (
        <li
          key={`${component.id}-${index}`}
          className="flex items-start gap-2 rounded-lg border border-white/[0.06] bg-ink-950/40 px-3 py-2 text-[12px] text-slate-300"
        >
          <span className="mt-0.5 font-mono text-[10px] text-brand-cyan">
            {ordered ? `${index + 1}.` : "•"}
          </span>
          <span className="min-w-0 break-words">{item}</span>
        </li>
      ))}
    </ul>
  );
}

export function A2UIRenderer({
  components,
  onAction,
}: {
  components: A2UIComponent[];
  onAction: ActionHandler;
}) {
  const lookup = new Map(components.map((component) => [component.id, component]));
  const roots = rootComponents(components);

  if (roots.length === 0) {
    return (
      <div className="flex h-full min-h-[220px] flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-white/10 text-center">
        <p className="text-[13px] text-slate-400">No UI message received yet</p>
        <p className="text-[11px] text-slate-400">Submit an intent and the agent streams the UI down as data</p>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      {roots.map((component) => (
        <ComponentNode key={component.id} component={component} lookup={lookup} onAction={onAction} />
      ))}
    </div>
  );
}
