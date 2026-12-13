"use client";

import { useState } from "react";
import Link from "next/link";
import { Navbar } from "@/components/Navbar";
import { useI18n } from "@/i18n/I18nContext";
import { apiFetch } from "@/lib/api";

export default function ForgotPasswordPage() {
  const { locale } = useI18n();
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [devLink, setDevLink] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setLoading(true);
    try {
      const res = await apiFetch("/v1/auth/forgot-password", {
        method: "POST",
        body: JSON.stringify({ email }),
      });
      setSent(true);
      if (res.dev_reset_link) setDevLink(res.dev_reset_link);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen flex flex-col">
      <Navbar />
      <main className="flex-1 flex items-center justify-center px-4">
        <form onSubmit={handleSubmit} className="w-full max-w-md p-8 rounded-2xl bg-[#0f1420] border border-slate-800 space-y-5">
          <h1 className="text-2xl font-bold text-white">
            {locale === "es" ? "Restablecer contraseña" : "Reset password"}
          </h1>
          {sent ? (
            <div className="space-y-3 text-sm text-emerald-400 bg-emerald-500/10 p-4 rounded-lg">
              <p>
                {locale === "es"
                  ? "Si el correo existe, enviamos un enlace de recuperación desde voryx@weblifetech.com (válido por 30 min)."
                  : "If the email exists, we sent a recovery link from voryx@weblifetech.com (valid for 30 min)."}
              </p>
              {devLink && (
                <a href={devLink} className="block text-xs text-cyan-300 underline break-all">
                  [Modo Local sin SMTP_PASSWORD] Abrir enlace directo →
                </a>
              )}
            </div>
          ) : (
            <>
              <p className="text-xs text-slate-400">
                {locale === "es"
                  ? "Ingresa tu correo registrado y te enviaremos un enlace seguro para crear una nueva contraseña."
                  : "Enter your registered email and we will send you a secure link to set a new password."}
              </p>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="email@empresa.com"
                className="w-full px-3.5 py-2.5 rounded-lg bg-slate-900 border border-slate-700 text-white text-sm focus:border-emerald-500 outline-none"
              />
              <button
                disabled={loading}
                className="w-full py-2.5 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold text-sm cursor-pointer disabled:opacity-50"
              >
                {loading ? "..." : locale === "es" ? "Enviar enlace" : "Send reset link"}
              </button>
            </>
          )}
          <div className="text-center">
            <Link href="/login" className="text-xs text-slate-400 hover:text-emerald-400 hover:underline">
              {locale === "es" ? "← Volver a iniciar sesión" : "← Back to sign in"}
            </Link>
          </div>
        </form>
      </main>
    </div>
  );
}
