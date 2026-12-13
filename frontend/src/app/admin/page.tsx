"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Navbar } from "@/components/Navbar";
import { useI18n } from "@/i18n/I18nContext";
import { apiFetch, setStoredToken } from "@/lib/api";

interface AdminUserRow {
  id: string;
  email: string;
  full_name: string;
  role: string;
  leads_unlocked: number;
  contributions: number;
  created_at: string | null;
}

export default function SuperAdminPage() {
  const { locale } = useI18n();
  const router = useRouter();
  const [overview, setOverview] = useState<{
    total_matrix_companies: number;
    total_users: number;
    total_unlocked_links: number;
    total_contributions: number;
    users: AdminUserRow[];
  } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    apiFetch("/v1/leads/admin/overview")
      .then(setOverview)
      .catch((err) => setError(err.message || "Access denied"));
  }, []);

  function handleLogout() {
    setStoredToken(null);
    router.push("/login");
  }

  return (
    <div className="min-h-screen flex flex-col">
      <Navbar authenticated isSuperAdmin onLogout={handleLogout} />
      <main className="max-w-7xl w-full mx-auto px-4 py-8 space-y-6">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold text-white">
            {locale === "es" ? "Super Admin — Matriz Global Voryx" : "Super Admin — Voryx Global Matrix"}
          </h1>
          <span className="px-3 py-1 rounded-full text-xs font-semibold bg-amber-500/15 text-amber-400 border border-amber-500/30">
            jonnathanp@weblifetech.com
          </span>
        </div>

        {error && <p className="p-4 rounded-xl bg-rose-500/10 text-rose-400 text-sm">{error}</p>}

        {overview && (
          <>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
              {[
                { label: locale === "es" ? "Matriz Global (Empresas Únicas)" : "Global Matrix (Unique)", value: overview.total_matrix_companies },
                { label: locale === "es" ? "Usuarios Registrados" : "Registered Users", value: overview.total_users },
                { label: locale === "es" ? "Leads Desbloqueados (Total)" : "Total Unlocked Links", value: overview.total_unlocked_links },
                { label: locale === "es" ? "Aportes a la Matriz" : "Matrix Contributions", value: overview.total_contributions },
              ].map((k, i) => (
                <div key={i} className="p-4 rounded-xl bg-[#0f1420] border border-slate-800">
                  <div className="text-xs text-slate-400">{k.label}</div>
                  <div className="text-2xl font-bold text-white mt-1">{k.value}</div>
                </div>
              ))}
            </div>

            <div className="rounded-xl border border-slate-800 bg-[#0f1420] overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-800 text-xs text-slate-400 uppercase">
                  <tr>
                    <th className="p-3">{locale === "es" ? "Usuario" : "User"}</th>
                    <th className="p-3">Email</th>
                    <th className="p-3">{locale === "es" ? "Rol" : "Role"}</th>
                    <th className="p-3">{locale === "es" ? "Leads en Cuenta" : "Unlocked Leads"}</th>
                    <th className="p-3">{locale === "es" ? "Aportes" : "Contributions"}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {overview.users.map((u) => (
                    <tr key={u.id} className="hover:bg-slate-800/30">
                      <td className="p-3 font-medium text-white">{u.full_name}</td>
                      <td className="p-3 text-slate-300">{u.email}</td>
                      <td className="p-3">
                        <span className={`px-2 py-0.5 rounded text-xs font-semibold ${u.role === "superadmin" ? "bg-amber-500/15 text-amber-400" : "bg-slate-800 text-slate-300"}`}>
                          {u.role}
                        </span>
                      </td>
                      <td className="p-3 text-emerald-400 font-semibold">{u.leads_unlocked}</td>
                      <td className="p-3 text-cyan-400">{u.contributions}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </main>
    </div>
  );
}
