"use client";

import { useRouter } from "next/navigation";
import type { Locale } from "../lib/i18n";

export function LanguageToggle({ locale }: { locale: Locale }) {
  const router = useRouter();

  function setLocale(next: Locale) {
    document.cookie = `hinsig_locale=${next}; path=/; max-age=31536000; SameSite=Lax`;
    router.refresh();
  }

  return (
    <div className="language-toggle" aria-label="Language">
      <button type="button" className={locale === "en" ? "active" : ""} onClick={() => setLocale("en")}>
        EN
      </button>
      <button type="button" className={locale === "tr" ? "active" : ""} onClick={() => setLocale("tr")}>
        TR
      </button>
    </div>
  );
}
