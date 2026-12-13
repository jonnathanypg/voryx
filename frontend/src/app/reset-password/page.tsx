"use client";

import { Suspense, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Navbar } from "@/components/Navbar";
import { useI18n } from "@/i18n/I18nContext";
import { apiFetch } from "@/lib/api";

function ResetForm() {
  const { locale } = useI18n();
  const router = useRouter();
  const searchParams = useSearchParams();
  const token = searchParams.get("token") || "";
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await apiFetch("/v1/auth/reset-password", {
        method: "POST",
        body: JSON.stringify({ token, new_password: password }),
      });
      setDone(true);
      setTimeout(() => router.push("/login"), 1500);
    } catch (err: any) {
      setError(err.message || "Reset failed");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="w-full max-w-md p-8 rounded-2xl bg-[#0f1420] border border-slate-800 space-y-5">
      <h1 className="text-2xl font-bold text-white">
        {locale === "es" ? "Nueva contraseña" : "Set new password"}
      </h1>
      {error && <p className="text-sm text-rose-400 bg-rose-500/10 p-3 rounded-lg">{error}</p>}
      {done ? (
        <p className="text-sm text-emerald-400 bg-emerald-500/10 p-4 rounded-lg">
          {locale === "es" ? "¡Contraseña actualizada! Redirigiendo al login..." : "Password updated! Redirecting to login..."}
        </p>
      ) : (
        <>
          <input
            type="password"
            required
            minLength={6}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder={locale === "es" ? "Nueva contraseña (mín. 6 caracteres)" : "New password (min 6 chars)"}
            className="w-full px-3.5 py-2.5 rounded-lg bg-slate-900 border border-slate-700 text-white text-sm focus:border-emerald-500 outline-none"
          />
          <button
            disabled={loading || !token}
            className="w-full py-2.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold text-sm cursor-pointer disabled:opacity-50"
          >
            {loading ? "..." : locale === "es" ? "Guardar contraseña" : "Save password"}
          </button>
        </>
      )}
      <div className="text-center">
        <Link href="/login" className="text-xs text-slate-400 hover:text-emerald-400 hover:underline">
          {locale === "es" ? "← Volver al login" : "← Back to login"}
        </Link>
      </div>
    </form>
  );
}

export default function ResetPasswordPage() {
  return (
    <div className="min-h-screen flex flex-col">
      <Navbar />
      <main className="flex-1 flex items-center justify-center px-4">
        <Suspense fallback={<div className="text-slate-400 text-sm">Loading...</div>}>
          <ResetForm />
        </Suspense>
      </main>
    </div>
  );
}
