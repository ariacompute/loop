import { Bot, Boxes } from "lucide-react";
import { StatusPayload } from "../api/client";
import { LayerLight } from "./StatusBadge";

interface Skill {
  id: string;
  name: string;
  required_scope?: string;
}

interface CardShape {
  name?: string;
  endpoint?: string;
  skills?: Skill[];
}

function readCard(raw: unknown): CardShape | null {
  if (!raw || typeof raw !== "object") return null;
  return raw as CardShape;
}

const LAYER_LABEL: Record<string, string> = {
  auth: "Auth",
  network: "Tunnel",
  orchestration: "Orchestration",
  a2ui: "Presentation",
  mcp: "Resource",
};

interface AgentCardsProps {
  status: StatusPayload | null;
}

export function AgentCards({ status }: AgentCardsProps) {
  const cards = status?.cards ?? {};
  const orchestrator = readCard(cards.orchestrator);
  const specialist = readCard(cards.specialist);
  const layers = status?.layers ?? {};

  return (
    <div className="flex flex-col gap-3">
      <section className="glass p-4">
        <div className="panel-title mb-3">
          <Boxes className="h-3.5 w-3.5 text-brand-cyan" />
          Four-layer health
        </div>
        <div className="grid grid-cols-2 gap-1.5">
          {Object.entries(layers).map(([key, value]) => (
            <LayerLight
              key={key}
              name={LAYER_LABEL[key] ?? key}
              ok={Boolean(value?.ok)}
              detail={String((value as Record<string, unknown>).mode ?? (value as Record<string, unknown>).agent ?? key)}
            />
          ))}
        </div>
      </section>

      <section className="glass p-4">
        <div className="panel-title mb-3">
          <Bot className="h-3.5 w-3.5 text-brand-violet" />
          AgentCard capabilities
        </div>
        {[orchestrator, specialist].filter((card): card is CardShape => Boolean(card)).length === 0 ? (
          <p className="text-[11px] text-slate-400">No agent capability declaration discovered yet.</p>
        ) : (
          <div className="flex flex-col gap-2.5">
            {[orchestrator, specialist].map((card, index) =>
              card ? (
                <div key={card.name ?? index} className="rounded-lg border border-white/[0.07] bg-ink-950/40 p-2.5">
                  <div className="flex items-center justify-between">
                    <span className="truncate font-mono text-[11px] text-slate-200">{card.name}</span>
                    <span className="text-[9.5px] uppercase tracking-[0.14em] text-slate-400">
                      {index === 0 ? "orchestrator" : "specialist"}
                    </span>
                  </div>
                  <div className="mt-1 flex flex-wrap gap-1">
                    {(card.skills ?? []).map((skill) => (
                      <span
                        key={skill.id}
                        title={skill.required_scope ? `requires ${skill.required_scope}` : undefined}
                        className="rounded border border-white/10 bg-white/[0.04] px-1.5 py-px font-mono text-[9.5px] text-slate-400"
                      >
                        {skill.id}
                      </span>
                    ))}
                  </div>
                </div>
              ) : null
            )}
          </div>
        )}
      </section>
    </div>
  );
}
