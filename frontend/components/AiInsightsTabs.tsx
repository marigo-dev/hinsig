"use client";

import { CalendarRange, Sparkles } from "lucide-react";
import { ReactNode, useState } from "react";
import type { Locale } from "../lib/i18n";
import { FutureAiPricing } from "./FutureAiPricing";

export function AiInsightsTabs({ locale, children }: { locale: Locale; children: ReactNode }) {
  const [active, setActive] = useState<"today" | "future">("today");
  const tr = locale === "tr";

  return (
    <div className={`ai-insights-tabs active-${active}`}>
      <div className="ai-subnav" role="tablist" aria-label={tr ? "AI analiz görünümü" : "AI insight view"}>
        <button
          type="button"
          role="tab"
          aria-selected={active === "today"}
          className={active === "today" ? "active" : ""}
          onClick={() => setActive("today")}
        >
          <Sparkles size={17} />
          {tr ? "Bugünkü Öneri" : "Today"}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={active === "future"}
          className={active === "future" ? "active" : ""}
          onClick={() => setActive("future")}
        >
          <CalendarRange size={17} />
          {tr ? "Gelecek Fiyat Önerileri" : "Future Pricing"}
        </button>
      </div>

      <div className="ai-tab-panel today-panel" role="tabpanel" hidden={active !== "today"}>
        {children}
      </div>
      <div className="ai-tab-panel future-panel" role="tabpanel" hidden={active !== "future"}>
        <FutureAiPricing locale={locale} />
      </div>
    </div>
  );
}
