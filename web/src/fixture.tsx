import React from "react";
import ReactDOM from "react-dom/client";
import type { AnswerEnvelope } from "./agui/events";
import { FourElementCard } from "./components/FourElementCard";
import "./index.css";

// Fixed Impeccable render target: the four-element card only appears in the
// console after a streamed AI answer, so the default render scan cannot see it.
// This page renders it deterministically, including the source-label text node.
const answer: AnswerEnvelope = {
  answer_id: "ans-fixture-0001",
  conclusion: {
    text: "Metrics read was authorized and the two gates passed.",
    severity: "info",
    category: "resource-access",
  },
  reasoning_chain: [
    { step: 1, claim: "AgentCard declares the read capability", source: "card:loop.read_metrics" },
    { step: 2, claim: "Network and authorization gates allowed the request", source: "guard:allow" },
  ],
  evidence: [
    { ref: "metrics://snapshot/1", snippet: "cpu=12%", source: "mcp.guard" },
  ],
  confidence: 0.92,
  generated: true,
  generated_by: "fixture",
  degraded: false,
  created_at: "2026-11-29T00:00:00.000Z",
};

ReactDOM.createRoot(document.getElementById("root") as HTMLElement).render(
  <React.StrictMode>
    <main className="mx-auto max-w-3xl p-6">
      <h1 className="text-2xl text-slate-100">Four-element card fixture</h1>
      <h2 className="mb-4 text-lg text-slate-200">Static render target</h2>
      {/* A solid ink-700 backing makes the card's effective text background
          resolvable by render scanners (the console's glass layer is translucent). */}
      <div className="bg-ink-700 p-2">
        <FourElementCard answer={answer} />
      </div>
    </main>
  </React.StrictMode>
);
