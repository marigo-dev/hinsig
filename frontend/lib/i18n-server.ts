import { cookies } from "next/headers";
import type { Locale } from "./i18n";

export function getLocale(): Locale {
  const value = cookies().get("hinsig_locale")?.value;
  return value === "tr" ? "tr" : "en";
}
