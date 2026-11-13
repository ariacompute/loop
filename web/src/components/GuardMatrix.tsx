import clsx from "clsx";
import { KeyRound, Network, ShieldCheck, ShieldX } from "lucide-react";
import { StatusPayload } from "../api/client";

interface GuardMatrixProps {
  status: StatusPayload | null;
  rejected: boolean;
}

interface Row {
  key: string;
  label: string;
  detail: string;
  ok: boolean;
}

const ROW_ICON: Record<string, typeof Network> = {
  peer: Network,
  token: KeyRound,
  scope: ShieldCheck,
};

export function GuardMatrix({ status, rejected }: GuardMatrixProps) {
  const auth = status?.auth;
  const authenticated = Boolean(auth?.authenticated) && !auth?.revoked;
  const scopes = auth?.scopes ?? [];
  const required = auth?.required_scope ?? "mcp:read";
  const scopeOk = authenticated && scopes.includes(required);
  const peerOk = Boolean(status?.network?.ready) && Boolean(status?.layers?.mcp?.ok);

  const rows: Row[] = [
    {
      key: "peer",
      label: "Network gate · peer-proof",
      detail: peerOk ? "HMAC proof via tunnel with PSK" : "missing a valid tunnel identity",
      ok: peerOk,
    },
    {
      key: "token",
      label: "Auth gate · JWT verification",
      detail: authenticated ? "iss / aud / exp / kid all pass" : "no valid token or revoked",
      ok: authenticated,
    },
    {
      key: "scope",
      label: "Scope gate · scope",
      detail: scopes.includes(required) ? `included: ${required}` : `missing ${required}`,
      ok: scopeOk,
    },
  ];

  const passed = rows.every((row) => row.ok) && !rejected;

  return (
    <section className="glass p-4">
      <div className="flex items-center justify-between">
        <div className="panel-title">
          <ShieldCheck className="h-3.5 w-3.5 text-state-ok" />
          Two-gate check
        </div>
        <span
          className={clsx(
            "rounded-full border px-2 py-0.5 text-[10px] uppercase tracking-[0.14em]",
            passed
              ? "border-state-ok/40 bg-state-ok/10 text-state-ok"
              : "border-state-deny/40 bg-state-deny/10 text-state-deny"
          )}
        >
          {passed ? "allow" : "deny"}
        </span>
      </div>

      <ul className="mt-3 flex flex-col gap-2">
        {rows.map((row) => {
          const Icon = row.ok ? ROW_ICON[row.key] ?? ShieldCheck : ShieldX;
          return (
            <li
              key={row.key}
              className="flex items-start gap-2.5 rounded-lg border border-white/[0.07] bg-white/[0.03] px-3 py-2"
            >
              <span
                className={clsx(
                  "mt-0.5 rounded-md border p-1",
                  row.ok
                    ? "border-state-ok/40 bg-state-ok/10 text-state-ok"
                    : "border-state-deny/40 bg-state-deny/10 text-state-deny"
                )}
              >
                <Icon className="h-3.5 w-3.5" />
              </span>
              <div className="min-w-0 flex-1">
                <div className="text-[11.5px] text-slate-200">{row.label}</div>
                <div className="truncate text-[10.5px] text-slate-500">{row.detail}</div>
              </div>
              <span
                className={clsx(
                  "mt-1 h-1.5 w-1.5 shrink-0 rounded-full",
                  row.ok ? "bg-state-ok" : "bg-state-deny",
                  row.ok && "animate-pulseDot"
                )}
              />
            </li>
          );
        })}
      </ul>

      <p className="mt-3 rounded-lg border border-white/[0.06] bg-ink-950/40 px-3 py-2 text-[10.5px] leading-relaxed text-slate-500">
        The decision semantics are <span className="font-mono text-slate-300">peer ∧ token ∧ scope</span>.
        Any single condition failing must reject — a leaked token not on the allow-list, or a public key on the allow-list without a valid token, neither may gain access.
      </p>
    </section>
  );
}
