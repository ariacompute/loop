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
      label: "网络门 · peer-proof",
      detail: peerOk ? "HMAC 证明经隧道且持 PSK" : "缺少有效隧道身份",
      ok: peerOk,
    },
    {
      key: "token",
      label: "授权门 · JWT 验签",
      detail: authenticated ? "iss / aud / exp / kid 全部通过" : "无有效令牌或被撤销",
      ok: authenticated,
    },
    {
      key: "scope",
      label: "范围门 · scope",
      detail: scopes.includes(required) ? `已包含 ${required}` : `缺少 ${required}`,
      ok: scopeOk,
    },
  ];

  const passed = rows.every((row) => row.ok) && !rejected;

  return (
    <section className="glass p-4">
      <div className="flex items-center justify-between">
        <div className="panel-title">
          <ShieldCheck className="h-3.5 w-3.5 text-state-ok" />
          双门校验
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
        判定语义为 <span className="font-mono text-slate-300">peer ∧ token ∧ scope</span>。
        任一条件单独失效都必须拒绝——令牌泄露但不在白名单、公钥在白名单但无合法令牌，均不得越权。
      </p>
    </section>
  );
}
