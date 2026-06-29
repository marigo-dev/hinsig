"use client";

import { ArrowUp, Bot, Loader2, Sparkles, User } from "lucide-react";
import { FormEvent, KeyboardEvent, useState } from "react";
import { authHeaders } from "../lib/client-auth";
import { readJsonResponse } from "../lib/http";
import type { Locale } from "../lib/i18n";

const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL ?? "/api";

type ExplainResponse = {
  ok: boolean;
  answer?: string;
};

type ChatMessage = {
  id: number;
  role: "user" | "assistant";
  text: string;
};

export function AiQuestionBox({ locale, dateOfStay }: { locale: Locale; dateOfStay: string }) {
  const tr = locale === "tr";
  const suggestions = tr
    ? ["Neden bu fiyatı öneriyorsun?", "Fiyatı artırmanın riski ne?", "Doluluk bu kararı nasıl etkiliyor?"]
    : ["Why do you recommend this price?", "What is the risk of increasing it?", "How does occupancy affect this decision?"];
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loading, setLoading] = useState(false);
  const [messageId, setMessageId] = useState(1);

  async function submitQuestion(value: string) {
    const cleanQuestion = value.trim();
    if (cleanQuestion.length < 3 || loading) return;
    const userMessage: ChatMessage = { id: messageId, role: "user", text: cleanQuestion };
    setMessages((current) => [...current, userMessage]);
    setMessageId((current) => current + 1);
    setQuestion("");
    setLoading(true);

    try {
      const response = await fetch(`${API_BASE}/ai/explain`, {
        method: "POST",
        headers: authHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          question: cleanQuestion,
          date_of_stay: dateOfStay,
          language: locale,
          history: messages.map((message) => ({
            role: message.role,
            content: message.text,
          })),
        }),
      });
      const data = await readJsonResponse<ExplainResponse>(response);
      if (!response.ok || !data.answer) throw new Error(`HTTP ${response.status}`);
      setMessages((current) => [
        ...current,
        { id: messageId + 1, role: "assistant", text: data.answer as string },
      ]);
      setMessageId((current) => current + 1);
    } catch {
      setMessages((current) => [
        ...current,
        {
          id: messageId + 1,
          role: "assistant",
          text: tr ? "Şu anda yanıt üretemedim. Biraz sonra tekrar deneyin." : "I could not answer right now. Please try again shortly.",
        },
      ]);
      setMessageId((current) => current + 1);
    } finally {
      setLoading(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void submitQuestion(question);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void submitQuestion(question);
    }
  }

  return (
    <section className="section ai-chat">
      <header className="ai-chat-header">
        <div className="ai-chat-avatar"><Bot size={20} /></div>
        <div>
          <strong>Hinsig AI</strong>
          <span><i /> {tr ? "Fiyat asistanı" : "Pricing assistant"}</span>
        </div>
      </header>

      <div className="ai-chat-thread" aria-live="polite">
        {messages.length === 0 ? (
          <div className="ai-chat-empty">
            <Sparkles size={24} />
            <strong>{tr ? "Fiyat tavsiyesini birlikte inceleyelim" : "Let’s review the price recommendation"}</strong>
            <p>
              {tr
                ? "Tavsiyenin nedenini, risklerini veya doluluğun etkisini sorun."
                : "Ask about the reasoning, risks or how occupancy affects the recommendation."}
            </p>
            <div className="ai-chat-starters">
              {suggestions.map((suggestion) => (
                <button key={suggestion} type="button" onClick={() => void submitQuestion(suggestion)}>
                  {suggestion}
                </button>
              ))}
            </div>
          </div>
        ) : null}

        {messages.map((message) => (
          <div className={`ai-chat-message ${message.role}`} key={message.id}>
            <div className="ai-message-avatar">
              {message.role === "assistant" ? <Bot size={16} /> : <User size={16} />}
            </div>
            <div>{message.text}</div>
          </div>
        ))}

        {loading ? (
          <div className="ai-chat-message assistant">
            <div className="ai-message-avatar"><Bot size={16} /></div>
            <div className="ai-typing">
              <Loader2 size={15} className="spin" />
              {tr ? "Verileri inceliyor" : "Reviewing the data"}
            </div>
          </div>
        ) : null}
      </div>

      <form className="ai-chat-composer" onSubmit={submit}>
        <textarea
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={tr ? "Fiyat tavsiyesi hakkında sorun..." : "Ask about the price recommendation..."}
          maxLength={500}
          rows={1}
        />
        <button
          type="submit"
          disabled={loading || question.trim().length < 3}
          title={tr ? "Gönder" : "Send"}
          aria-label={tr ? "Gönder" : "Send"}
        >
          <ArrowUp size={19} />
        </button>
      </form>
      <p className="ai-chat-footnote">
        {tr ? "Hinsig AI mevcut otel ve piyasa verilerini kullanır." : "Hinsig AI uses the current hotel and market data."}
      </p>
    </section>
  );
}
