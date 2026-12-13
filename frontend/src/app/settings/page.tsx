"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Navbar } from "@/components/Navbar";
import { useI18n } from "@/i18n/I18nContext";
import { API_URL, apiFetch, setStoredToken } from "@/lib/api";

export default function SettingsPage() {
  const { t } = useI18n();
  const router = useRouter();
  const [apiKey, setApiKey] = useState("");
  const [aikrofyUrl, setAikrofyUrl] = useState("https://api.aikrofy.com");
  const [aikrofyKey, setAikrofyKey] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    apiFetch("/v1/auth/me")
      .then((u) => {
        setApiKey(u.api_key || "");
        if (u.aikrofy_api_url) setAikrofyUrl(u.aikrofy_api_url);
      })
      .catch(() => router.push("/login"));
  }, [router]);

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setSaved(false);
    await apiFetch("/v1/auth/settings", {
      method: "PUT",
      body: JSON.stringify({ aikrofy_api_url: aikrofyUrl, aikrofy_api_key: aikrofyKey || undefined }),
    });
    setSaved(true);
  }

  function handleLogout() {
    setStoredToken(null);
    router.push("/login");
  }

  const mcpSnippet = JSON.stringify(
    {
      name: "voryx_leads",
      label: "Voryx Global B2B Leads",
      url: `${API_URL}/mcp`,
      headers: { "X-API-Key": apiKey || "<YOUR_VORYX_API_KEY>" },
      is_active: true,
    },
    null,
    2
  );

  return (
    <div className="min-h-screen flex flex-col">
      <Navbar authenticated onLogout={handleLogout} />
      <main className="max-w-3xl w-full mx-auto px-4 py-10 space-y-8">
        <section className="p-6 rounded-2xl bg-[#0f1420] border border-slate-800 space-y-3">
          <h2 className="text-lg font-semibold text-white">{t.apiKeyTitle}</h2>
          <code className="block p-3 rounded-lg bg-slate-950 border border-slate-800 text-emerald-400 text-xs break-all">
            {apiKey}
          </code>
          <p className="text-xs text-slate-400">
            Register in Aikrofy via <code className="text-slate-200">POST /api/companies/&#123;id&#125;/mcp</code>:
          </p>
          <pre className="p-3 rounded-lg bg-slate-950 border border-slate-800 text-slate-300 text-xs overflow-x-auto">
            {mcpSnippet}
          </pre>
        </section>

        <form onSubmit={handleSave} className="p-6 rounded-2xl bg-[#0f1420] border border-slate-800 space-y-4">
          <h2 className="text-lg font-semibold text-white">{t.aikrofyConfigTitle}</h2>
          {saved && <p className="text-xs text-emerald-400">{t.savedOk}</p>}
          <div>
            <label className="block text-xs text-slate-400 mb-1">Aikrofy API URL</label>
            <input
              value={aikrofyUrl}
              onChange={(e) => setAikrofyUrl(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-sm text-white"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Aikrofy Public API Key (X-API-Key)</label>
            <input
              type="password"
              value={aikrofyKey}
              onChange={(e) => setAikrofyKey(e.target.value)}
              placeholder="ak_..."
              className="w-full px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-sm text-white"
            />
          </div>
          <button className="px-4 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold text-sm cursor-pointer">
            {t.saveSettings}
          </button>
        </form>
      </main>
    </div>
  );
}
