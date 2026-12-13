"use client";

import Link from "next/link";
import { useI18n } from "@/i18n/I18nContext";
import { Globe, Layers } from "lucide-react";

export function Navbar({
  authenticated = false,
  isSuperAdmin = false,
  onLogout,
}: {
  authenticated?: boolean;
  isSuperAdmin?: boolean;
  onLogout?: () => void;
}) {
  const { locale, setLocale, t } = useI18n();

  return (
    <header className="border-b border-slate-800/80 bg-[#07090e]/90 backdrop-blur sticky top-0 z-40">
      <div className="max-w-7xl mx-auto px-4 h-16 flex items-center justify-between">
        <Link href={authenticated ? "/dashboard" : "/"} className="flex items-center gap-2.5 font-bold text-lg tracking-tight">
          <span className="w-8 h-8 rounded-lg bg-emerald-500/15 border border-emerald-500/40 flex items-center justify-center text-emerald-400">
            <Layers className="w-4 h-4" />
          </span>
          <span className="text-white">VORYX</span>
        </Link>

        <nav className="flex items-center gap-4 text-sm">
          {authenticated ? (
            <>
              <Link href="/dashboard" className="text-slate-300 hover:text-white transition">
                {t.dashboard}
              </Link>
              {isSuperAdmin && (
                <Link href="/admin" className="text-amber-400 hover:text-amber-300 font-semibold transition">
                  Super Admin
                </Link>
              )}
              <Link href="/settings" className="text-slate-300 hover:text-white transition">
                {t.settings}
              </Link>
              <button
                onClick={onLogout}
                className="text-slate-400 hover:text-rose-400 transition cursor-pointer"
              >
                {t.signOut}
              </button>
            </>
          ) : (
            <>
              <Link href="/login" className="text-slate-300 hover:text-white transition">
                {t.signIn}
              </Link>
              <Link
                href="/register"
                className="px-3.5 py-1.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold transition"
              >
                {t.getStarted}
              </Link>
            </>
          )}

          <button
            onClick={() => setLocale(locale === "es" ? "en" : "es")}
            className="flex items-center gap-1.5 px-2.5 py-1 rounded-md border border-slate-700 text-xs text-slate-300 hover:border-emerald-500/50 cursor-pointer"
            title="Switch Language"
          >
            <Globe className="w-3.5 h-3.5 text-emerald-400" />
            {locale.toUpperCase()}
          </button>
        </nav>
      </div>
    </header>
  );
}
