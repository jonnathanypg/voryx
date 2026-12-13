"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Navbar } from "@/components/Navbar";
import { useI18n } from "@/i18n/I18nContext";
import { apiFetch, setStoredToken } from "@/lib/api";

export default function RegisterPage() {
  const { t, locale } = useI18n();
  const router = useRouter();
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const data = await apiFetch("/v1/auth/register", {
        method: "POST",
        body: JSON.stringify({ full_name: fullName, email, password, locale }),
      });
      setStoredToken(data.access_token);
      router.push("/dashboard");
    } catch (err: any) {
      setError(err.message || "Registration failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen flex flex-col">
      <Navbar />
      <main className="flex-1 flex items-center justify-center px-4">
        <form onSubmit={handleSubmit} className="w-full max-w-md p-8 rounded-2xl bg-[#0f1420] border border-slate-800 space-y-5">
          <h1 className="text-2xl font-bold text-white">{t.registerTitle}</h1>
          {error && <p className="text-sm text-rose-400 bg-rose-500/10 p-3 rounded-lg">{error}</p>}
          <div>
            <label className="block text-xs text-slate-400 mb-1.5">{t.fullName}</label>
            <input
              type="text"
              required
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="w-full px-3.5 py-2.5 rounded-lg bg-slate-900 border border-slate-700 text-white text-sm focus:border-emerald-500 outline-none"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1.5">{t.email}</label>
            <input
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="w-full px-3.5 py-2.5 rounded-lg bg-slate-900 border border-slate-700 text-white text-sm focus:border-emerald-500 outline-none"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1.5">{t.password}</label>
            <input
              type="password"
              required
              minLength={6}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="w-full px-3.5 py-2.5 rounded-lg bg-slate-900 border border-slate-700 text-white text-sm focus:border-emerald-500 outline-none"
            />
          </div>
          <button
            disabled={loading}
            className="w-full py-2.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold text-sm transition cursor-pointer disabled:opacity-50"
          >
            {loading ? "..." : t.createAccount}
          </button>
          <p className="text-xs text-slate-400 text-center">
            {t.haveAccount}{" "}
            <Link href="/login" className="text-emerald-400 hover:underline">
              {t.signIn}
            </Link>
          </p>
        </form>
      </main>
    </div>
  );
}
