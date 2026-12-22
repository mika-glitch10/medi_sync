import { useState } from "react";
import { Bot, Send, Sparkles, X } from "lucide-react";
import { api } from "../api";
import type { AssistantMessage, DatasetKey, ExplanationCitation } from "../types";
import { badgeClassForStatus } from "../utils";

interface Props {
  open: boolean;
  onClose: () => void;
  dataset: DatasetKey;
  demandMultiplier: number;
  onNavigatePair: (facilityId: string, medicineId: string) => void;
  onNavigateRecommendations: () => void;
}

const STARTER_QUESTIONS = [
  "What will stock out soon?",
  "Which batches are at risk of expiring?",
  "Why decision #1?",
  "Which transfers were rejected and why?",
  "What should we order from suppliers?",
];

export function AssistantDrawer({
  open,
  onClose,
  dataset,
  demandMultiplier,
  onNavigatePair,
  onNavigateRecommendations,
}: Props) {
  const [messages, setMessages] = useState<AssistantMessage[]>([
    {
      role: "assistant",
      content:
        "Ask about imminent stockouts, FEFO expiry risks, transfer decisions, rejected alternatives, or supplier orders. All answers are grounded in live MediSync forecasts and optimizer output.",
      suggested_followups: STARTER_QUESTIONS.slice(0, 3),
    },
  ]);
  const [input, setInput] = useState("");
  const [useLlm, setUseLlm] = useState(false);
  const [sending, setSending] = useState(false);

  if (!open) return null;

  const ask = async (questionText: string) => {
    const trimmed = questionText.trim();
    if (!trimmed || sending) return;

    const history = messages
      .filter((m) => m.role === "user" || m.role === "assistant")
      .slice(-6)
      .map((m) => ({ role: m.role, content: m.content }));

    setMessages((prev) => [...prev, { role: "user", content: trimmed }]);
    setInput("");
    setSending(true);

    try {
      const resp = await api.askAssistant({
        question: trimmed,
        dataset,
        demand_multiplier: demandMultiplier,
        use_llm: useLlm,
        history,
      });
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: resp.answer,
          intent: resp.intent,
          confidence: resp.confidence,
          citations: resp.citations,
          suggested_followups: resp.suggested_followups,
          llm_enhanced: resp.llm_enhanced,
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: `Assistant request failed: ${err instanceof Error ? err.message : String(err)}`,
        },
      ]);
    } finally {
      setSending(false);
    }
  };

  const handleCitationClick = (cit: ExplanationCitation) => {
    if (cit.id.includes("::")) {
      const [facId, medId] = cit.id.split("::");
      if (facId && medId) {
        onNavigatePair(facId, medId);
        onClose();
        return;
      }
    }
    onNavigateRecommendations();
    onClose();
  };

  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <aside
        className="assistant-drawer"
        aria-label="MediSync AI Supply Chain Assistant"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="card-header">
          <div>
            <div className="card-title">
              <Bot size={18} color="#0f766e" /> Supply-Chain Assistant
            </div>
            <div className="card-subtitle">
              Dataset: {dataset} · Demand: {demandMultiplier}×
            </div>
          </div>
          <div className="filter-row">
            <label style={{ display: "inline-flex", alignItems: "center", gap: 5, fontSize: "0.78rem", cursor: "pointer" }}>
              <input
                type="checkbox"
                checked={useLlm}
                onChange={(e) => setUseLlm(e.target.checked)}
              />
              <Sparkles size={13} color="#0f766e" /> LLM polish
            </label>
            <button type="button" className="btn btn-sm" onClick={onClose} aria-label="Close assistant">
              <X size={15} />
            </button>
          </div>
        </div>

        <div className="assistant-messages">
          {messages.map((msg, idx) => (
            <div key={idx} className={`msg-bubble ${msg.role}`}>
              {msg.role === "assistant" && msg.intent && (
                <div className="meta-strip" style={{ marginBottom: 6 }}>
                  <span className="badge badge-info">{msg.intent}</span>
                  {msg.confidence && (
                    <span className={badgeClassForStatus(msg.confidence === "High" ? "positive" : "warning")}>
                      {msg.confidence} confidence
                    </span>
                  )}
                  {msg.llm_enhanced && <span className="badge badge-surplus">LLM polished</span>}
                </div>
              )}

              <div>{msg.content}</div>

              {msg.citations && msg.citations.length > 0 && (
                <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 8 }}>
                  {msg.citations.slice(0, 5).map((cit, ci) => (
                    <button
                      key={`${cit.id}-${ci}`}
                      type="button"
                      className="chip-btn"
                      title={cit.detail}
                      onClick={() => handleCitationClick(cit)}
                    >
                      {cit.label}
                    </button>
                  ))}
                </div>
              )}

              {msg.suggested_followups && msg.suggested_followups.length > 0 && (
                <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 8 }}>
                  {msg.suggested_followups.map((q) => (
                    <button
                      key={q}
                      type="button"
                      className="btn btn-sm"
                      onClick={() => ask(q)}
                      disabled={sending}
                    >
                      {q}
                    </button>
                  ))}
                </div>
              )}
            </div>
          ))}

          {sending && (
            <div className="msg-bubble assistant" style={{ opacity: 0.75 }}>
              Analyzing forecasts, expiry risk, and optimizer constraints…
            </div>
          )}
        </div>

        <form
          className="assistant-input-bar"
          onSubmit={(e) => {
            e.preventDefault();
            ask(input);
          }}
        >
          <input
            type="text"
            className="input"
            style={{ flex: 1 }}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask about stockouts, expiry, or transfer #1…"
            aria-label="Ask supply-chain assistant"
          />
          <button type="submit" className="btn btn-primary" disabled={sending || !input.trim()}>
            <Send size={15} />
          </button>
        </form>
      </aside>
    </div>
  );
}
