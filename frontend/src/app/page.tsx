"use client";

import Link from "next/link";
import { Navbar } from "@/components/Navbar";
import { useI18n } from "@/i18n/I18nContext";
import { ArrowRight, Database, ShieldCheck, Sparkles, Plug } from "lucide-react";

export default function HomePage() {
  const { t } = useI18n();

  return (
    <div className="min-h-screen flex flex-col">
      <Navbar />
      <main className="flex-1 max-w-6xl mx-auto px-4 py-20">
        <div className="text-center max-w-3xl mx-auto">
          <span className="inline-flex items-center gap-2 px-3 py-1 rounded-full text-xs font-medium bg-emerald-500/10 text-emerald-400 border border-emerald-500/25 mb-6">
            <Sparkles className="w-3.5 h-3.5" />
            {t.brandTagline}
          </span>
          <h1 className="text-4xl md:text-6xl font-bold tracking-tight text-white leading-tight mb-6">
            {t.heroTitle}
          </h1>
          <p className="text-lg text-slate-400 mb-10 leading-relaxed">{t.heroSubtitle}</p>
          <div className="flex items-center justify-center gap-4">
            <Link
              href="/register"
              className="inline-flex items-center gap-2 px-6 py-3 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold transition"
            >
              {t.getStarted}
              <ArrowRight className="w-4 h-4" />
            </Link>
            <Link
              href="/login"
              className="px-6 py-3 rounded-xl border border-slate-700 hover:border-slate-500 text-slate-200 font-medium transition"
            >
              {t.signIn}
            </Link>
          </div>
        </div>

        <div className="grid md:grid-cols-3 gap-6 mt-20">
          {[
            {
              icon: Database,
              title: "Open Data First (258 Countries)",
              desc: "Overture Maps + Official Business Registries + DuckDB streaming with zero API lock-in.",
            },
            {
              icon: Plug,
              title: "Native Aikrofy MCP Engine",
              desc: "Connect Krof, CSO & CMO agents in 1 click via Model Context Protocol & REST API.",
            },
            {
              icon: ShieldCheck,
              title: "LOPDP & GDPR Ready",
              desc: "Built-in legal entity separation, provenance tracking, and mandatory opt-out suppression.",
            },
          ].map((f, idx) => (
            <div key={idx} className="p-6 rounded-2xl bg-[#0f1420] border border-slate-800/80">
              <f.icon className="w-6 h-6 text-emerald-400 mb-4" />
              <h3 className="text-white font-semibold mb-2">{f.title}</h3>
              <p className="text-sm text-slate-400 leading-relaxed">{f.desc}</p>
            </div>
          ))}
        </div>
      </main>
    </div>
  );
}
