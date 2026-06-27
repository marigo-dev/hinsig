"use client";

import {
  BarChart3,
  Bot,
  Building2,
  FileText,
  LayoutDashboard,
  Shield,
  Settings,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { LanguageToggle } from "./LanguageToggle";
import { copy, type Locale } from "../lib/i18n";

export function AppShell({ children, locale }: { children: React.ReactNode; locale: Locale }) {
  const pathname = usePathname();
  const t = copy[locale];
  const navItems = [
    { href: "/", label: t.nav.dashboard, icon: LayoutDashboard },
    { href: "/prices", label: t.nav.prices, icon: BarChart3 },
    { href: "/hotels", label: t.nav.hotels, icon: Building2 },
    { href: "/analysis", label: t.nav.ai, icon: Bot },
    { href: "/reports", label: t.nav.reports, icon: FileText },
    { href: "/settings", label: t.nav.settings, icon: Settings },
    { href: "/admin", label: t.nav.admin, icon: Shield },
  ];

  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="brand-block">
          <div className="brand-mark">H</div>
          <div>
            <div className="brand">Hinsig</div>
            <div className="brand-subtitle">Revenue Intelligence</div>
          </div>
        </div>
        <nav className="nav">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = item.href === "/" ? pathname === "/" : pathname.startsWith(item.href);
            return (
              <Link key={item.href} href={item.href} className={active ? "active" : ""}>
                <Icon size={18} />
                <span>{item.label}</span>
              </Link>
            );
          })}
        </nav>
        <div className="sidebar-foot">
          <Building2 size={16} />
          <div>
            <strong>Ibis Styles Ankara</strong>
            <span>Tenant #1</span>
          </div>
        </div>
      </aside>
      <main className="main">
        <div className="mobile-appbar">
          <div className="mobile-brand">
            <div className="brand-mark">H</div>
            <div>
              <div className="brand">Hinsig</div>
              <div className="brand-subtitle">Revenue Intelligence</div>
            </div>
          </div>
          <LanguageToggle locale={locale} />
        </div>
        <div className="desktop-language">
          <LanguageToggle locale={locale} />
        </div>
        {children}
      </main>
    </div>
  );
}
