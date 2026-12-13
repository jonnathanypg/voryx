"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { Navbar } from "@/components/Navbar";
import { useI18n } from "@/i18n/I18nContext";
import { API_URL, apiFetch, setStoredToken } from "@/lib/api";
import { Download, Search, Send, MessageCircle, Globe, Sparkles } from "lucide-react";

interface Lead {
  id: string;
  country_code: string;
  registry_id: string | null;
  entity_type: string;
  address_normalized: string | null;
  social_profiles: Record<string, string>;
  city: string | null;
  latitude: number | null;
  longitude: number | null;
  legal_name: string;
  trade_name: string | null;
  industry_en: string | null;
  industry_es: string | null;
  summary_en: string | null;
  summary_es: string | null;
  icp_score: number;
  website: string | null;
  primary_email: string | null;
  primary_phone_e164: string | null;
  has_whatsapp: boolean;
  has_active_ads: boolean;
  tech_stack: string[];
  saved_by_me?: boolean;
  user_status?: string;
  private_notes?: string;
}

export default function DashboardPage() {
  const { t, locale } = useI18n();
  const router = useRouter();
  const [isSuperAdmin, setIsSuperAdmin] = useState(false);
  const [loadingLeads, setLoadingLeads] = useState(true);
  const [leads, setLeads] = useState<Lead[]>([]);
  const [totalMatching, setTotalMatching] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [stats, setStats] = useState({ total_companies: 0, with_email: 0, with_phone: 0, with_whatsapp: 0, with_website: 0 });
  const [q, setQ] = useState("");
  const [country, setCountry] = useState("");
  const [region, setRegion] = useState("");
  const [city, setCity] = useState("");
  const [minIcp, setMinIcp] = useState(0);
  const [discoverLimit, setDiscoverLimit] = useState("");
  const [editingIndustryId, setEditingIndustryId] = useState<string | null>(null);
  const [industryDraft, setIndustryDraft] = useState("");
  const [waOnly, setWaOnly] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const [statusMsg, setStatusMsg] = useState("");
  const [discovering, setDiscovering] = useState(false);
  const [enrichingId, setEnrichingId] = useState<string | null>(null);
  const [refiningId, setRefiningId] = useState<string | null>(null);
  const [waterfallId, setWaterfallId] = useState<string | null>(null);
  const [contactsMap, setContactsMap] = useState<Record<string, any[]>>({});
  const [selectedCompany, setSelectedCompany] = useState<Lead | null>(null);

  async function openCompanyDrawer(c: Lead) {
    setSelectedCompany(c);
    try {
      const res = await apiFetch(`/v1/leads/${c.id}/contacts`);
      setContactsMap((prev) => ({ ...prev, [c.id]: res.contacts || [] }));
    } catch {
      // ignore
    }
  }

  async function handleWaterfallTeam(companyId: string) {
    setWaterfallId(companyId);
    setStatusMsg(
      locale === "es"
        ? "Investigando equipo, gerentes y perfiles públicos en cascada..."
        : "Running global Waterfall discovery for team & decision makers..."
    );
    try {
      const res = await apiFetch(`/v1/leads/${companyId}/waterfall-enrich`, { method: "POST" });
      setContactsMap((prev) => ({ ...prev, [companyId]: res.contacts || [] }));
      if (res.company && selectedCompany?.id === companyId) {
        setSelectedCompany(res.company);
      }
      setStatusMsg(
        locale === "es"
          ? `Cascada completada (${(res.providers_executed || []).join(", ")}): ${res.contacts?.length || 0} contactos encontrados.`
          : `Waterfall done (${(res.providers_executed || []).join(", ")}): ${res.contacts?.length || 0} contacts found.`
      );
      await loadData();
    } catch (err: any) {
      setStatusMsg(err.message || "Waterfall failed");
    } finally {
      setWaterfallId(null);
    }
  }

  async function handleEnrichRow(companyId: string) {
    setEnrichingId(companyId);
    setStatusMsg(locale === "es" ? "Generando contexto comercial del negocio..." : "Generating commercial business context...");
    try {
      const res = await apiFetch(`/v1/leads/${companyId}/enrich`, { method: "POST" });
      if (res.company && selectedCompany?.id === companyId) {
        setSelectedCompany(res.company);
      }
      setStatusMsg(locale === "es" ? "¡Contexto generado!" : "Context generated!");
      await loadData();
    } catch (err: any) {
      setStatusMsg(err.message || "Context generation failed");
    } finally {
      setEnrichingId(null);
    }
  }

  async function handleRefineContact(companyId: string) {
    setRefiningId(companyId);
    setStatusMsg(locale === "es" ? "Refinando y validando teléfono/correo en web pública..." : "Refining & validating missing phone/email...");
    try {
      const res = await apiFetch(`/v1/leads/${companyId}/refine-contact`, { method: "POST" });
      if (res.company && selectedCompany?.id === companyId) {
        setSelectedCompany(res.company);
      }
      setStatusMsg(
        locale === "es"
          ? `Refinamiento completado (Email: ${res.found_email ? "Sí" : "No"}, Teléfono: ${res.found_phone ? "Sí" : "No"}).`
          : `Refinement done (Email: ${res.found_email ? "Yes" : "No"}, Phone: ${res.found_phone ? "Yes" : "No"}).`
      );
      await loadData();
    } catch (err: any) {
      setStatusMsg(err.message || "Refinement failed");
    } finally {
      setRefiningId(null);
    }
  }

  async function handleDiscoverLive() {
    if (!q.trim() && !country.trim() && !region.trim() && !city.trim()) {
      setStatusMsg(
        locale === "es"
          ? "Ingresa al menos 1 filtro (Industria, País, Estado/Provincia o Ciudad)."
          : "Enter at least 1 filter (Industry, Country, State/Province, or City)."
      );
      return;
    }
    if (city.trim() && !country.trim() && !region.trim()) {
      setStatusMsg(
        locale === "es"
          ? "Si buscas por Ciudad, indica también el País o el Estado/Provincia para mayor precisión."
          : "When searching by City, also provide a Country or State/Province for accuracy."
      );
      return;
    }
    const targetLabel = city.trim() || region.trim() || country.trim().toUpperCase() || q.trim();
    setDiscovering(true);
    setStatusMsg(locale === "es" ? `Consultando Overture Maps en vivo para ${targetLabel}...` : `Querying Overture Maps live for ${targetLabel}...`);
    try {
      const parsedLimit = Math.min(Math.max(Number(discoverLimit) || 50, 10), 200);
      const res = await apiFetch("/v1/leads/discover", {
        method: "POST",
        body: JSON.stringify({
          city: city.trim() || null,
          region: region.trim() || null,
          country_code: country.trim() ? country.trim().toUpperCase() : null,
          keyword: q.trim() || null,
          limit: parsedLimit,
        }),
      });
      setStatusMsg(
        locale === "es"
          ? `¡Listo! Overture Maps importó ${res.created} nuevos negocios (${res.merged} actualizados) en ${res.city}.`
          : `Done! Overture Maps imported ${res.created} new businesses (${res.merged} merged) in ${res.city}.`
      );
      setMinIcp(0);
      setDiscoverLimit("");
      setPage(1);
      await loadData(0, 1);
    } catch (err: any) {
      setStatusMsg(err.message || "Discovery failed");
    } finally {
      setDiscovering(false);
    }
  }

  async function loadData(overrideMinIcp?: number, targetPage?: number, overridePageSize?: number) {
    setLoadingLeads(true);
    try {
      const effectiveMinIcp = overrideMinIcp !== undefined ? overrideMinIcp : minIcp;
      const effectivePage = targetPage !== undefined ? targetPage : page;
      const effectiveSize = overridePageSize !== undefined ? overridePageSize : pageSize;
      const params = new URLSearchParams();
      if (q) params.set("q", q);
      if (country) params.set("country_code", country);
      if (region) params.set("region", region);
      if (city) params.set("city", city);
      if (effectiveMinIcp > 0) params.set("min_icp", String(effectiveMinIcp));
      params.set("limit", String(effectiveSize));
      params.set("offset", String((effectivePage - 1) * effectiveSize));

      const [resLeads, resStats, resMe] = await Promise.all([
        apiFetch(`/v1/leads/search?${params.toString()}`),
        apiFetch("/v1/leads/stats"),
        apiFetch("/v1/auth/me"),
      ]);
      setLeads(resLeads.items || []);
      setTotalMatching(resLeads.total || 0);
      setStats(resStats);
      setIsSuperAdmin(resMe.role === "superadmin");
    } catch {
      router.push("/login");
    } finally {
      setLoadingLeads(false);
    }
  }

  useEffect(() => {
    loadData();
  }, []);

  async function handleSaveToMyLeads(companyId: string) {
    await apiFetch(`/v1/leads/my-leads/${companyId}`, { method: "POST" });
    setStatusMsg(locale === "es" ? "Lead guardado en Mis Leads." : "Lead saved to My Leads.");
    await loadData();
  }

  async function handleRemoveMyLead(companyId: string) {
    await apiFetch(`/v1/leads/my-leads/${companyId}`, { method: "DELETE" });
    await loadData();
  }

  async function handleUpdateMyLead(companyId: string, status: string, privateNotes: string) {
    await apiFetch(`/v1/leads/my-leads/${companyId}`, {
      method: "PUT",
      body: JSON.stringify({ status, private_notes: privateNotes }),
    });
    setStatusMsg(locale === "es" ? "Estado / notas guardadas." : "Status & notes saved.");
    await loadData();
  }

  async function handlePushAikrofy() {
    if (selected.length === 0) return;
    setStatusMsg("...");
    try {
      const res = await apiFetch("/v1/leads/push-aikrofy", {
        method: "POST",
        body: JSON.stringify({ company_ids: selected, funnel_stage: "prospect" }),
      });
      setStatusMsg(`Aikrofy Push: ${res.pushed_count} pushed, ${res.skipped_opt_out_count} opt-out skipped.`);
      setSelected([]);
    } catch (err: any) {
      setStatusMsg(err.message);
    }
  }

  async function handleUpdateIndustryTags(companyId: string, nextTags: string[]) {
    await apiFetch(`/v1/leads/${companyId}/industry`, {
      method: "PUT",
      body: JSON.stringify({ tags: nextTags, locale }),
    });
    setEditingIndustryId(null);
    setIndustryDraft("");
    await loadData();
  }

  async function handleClearFilters() {
    setQ("");
    setCountry("");
    setRegion("");
    setCity("");
    setMinIcp(0);
    setDiscoverLimit("");
    setPage(1);
    setStatusMsg("");
    try {
      const [resLeads, resStats] = await Promise.all([
        apiFetch(`/v1/leads/search?limit=${pageSize}&offset=0`),
        apiFetch("/v1/leads/stats"),
      ]);
      setLeads(resLeads.items || []);
      setTotalMatching(resLeads.total || 0);
      setStats(resStats);
    } catch {
      router.push("/login");
    }
  }

  function handleLogout() {
    setStoredToken(null);
    apiFetch("/v1/auth/logout", { method: "POST" }).catch(() => {});
    router.push("/login");
  }

  return (
    <div className="min-h-screen flex flex-col">
      <Navbar authenticated isSuperAdmin={isSuperAdmin} onLogout={handleLogout} />
      <main className="max-w-7xl w-full mx-auto px-4 py-8 space-y-6">
        {/* KPI Cards */}
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          {[
            { label: t.totalCompanies, value: stats.total_companies },
            { label: locale === "es" ? "Con Correo" : "With Email", value: stats.with_email },
            { label: locale === "es" ? "Con Teléfono" : "With Phone", value: stats.with_phone },
            { label: locale === "es" ? "Con Sitio Web" : "With Website", value: stats.with_website },
          ].map((k, i) => (
            <div key={i} className="p-4 rounded-xl bg-[#0f1420] border border-slate-800">
              <div className="text-xs text-slate-400">{k.label}</div>
              {loadingLeads && stats.total_companies === 0 ? (
                <div className="h-7 w-16 mt-1.5 rounded bg-slate-800 animate-pulse" />
              ) : (
                <div className="text-2xl font-bold text-white mt-1">{k.value}</div>
              )}
            </div>
          ))}
        </div>

        {/* Filter Bar */}
        <div className="p-4 rounded-xl bg-[#0f1420] border border-slate-800 flex flex-wrap gap-3 items-center">
          <div className="flex-1 min-w-[220px] relative">
            <Search className="w-4 h-4 text-slate-500 absolute left-3 top-3" />
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder={t.searchPlaceholder}
              className="w-full pl-9 pr-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-sm text-white outline-none focus:border-emerald-500"
            />
          </div>
          <input
            value={country}
            onChange={(e) => setCountry(e.target.value.toUpperCase())}
            placeholder={t.country}
            maxLength={2}
            className="w-24 px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-sm text-white outline-none"
          />
          <input
            value={region}
            onChange={(e) => setRegion(e.target.value)}
            placeholder={locale === "es" ? "Estado / Prov." : "State / Prov."}
            className="w-36 px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-sm text-white outline-none"
          />
          <input
            value={city}
            onChange={(e) => setCity(e.target.value)}
            placeholder={t.city}
            className="w-32 px-3 py-2 rounded-lg bg-slate-900 border border-slate-700 text-sm text-white outline-none"
          />
          <div className="flex items-center gap-1.5">
            <span className="text-xs text-slate-400">{locale === "es" ? "Cantidad:" : "Limit:"}</span>
            <input
              type="text"
              inputMode="numeric"
              value={discoverLimit}
              onChange={(e) => setDiscoverLimit(e.target.value.replace(/[^0-9]/g, ""))}
              placeholder="50"
              className="w-16 px-2.5 py-2 rounded-lg bg-slate-900 border border-slate-700 text-sm text-white outline-none text-center"
              title={locale === "es" ? "Cantidad de leads a descubrir (10–200)" : "Number of leads to discover (10–200)"}
            />
          </div>
          <button
            onClick={() => {
              setPage(1);
              setDiscoverLimit("");
              loadData(undefined, 1);
            }}
            className="px-4 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-semibold text-sm cursor-pointer"
          >
            {t.searchBtn}
          </button>
          <button
            onClick={handleClearFilters}
            className="px-3 py-2 rounded-lg border border-slate-700 hover:border-slate-500 text-slate-300 text-sm cursor-pointer"
          >
            {locale === "es" ? "Limpiar" : "Clear"}
          </button>
          <button
            onClick={handleDiscoverLive}
            disabled={discovering}
            className="px-4 py-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 disabled:opacity-50 text-slate-950 font-semibold text-sm cursor-pointer"
          >
            {discovering ? "..." : locale === "es" ? "Descubrir en Vivo (Overture)" : "Discover Live (Overture)"}
          </button>
        </div>

        {/* Actions Bar */}
        <div className="flex items-center justify-between">
          <div className="text-xs text-emerald-400">{statusMsg}</div>
          <div className="flex items-center gap-3">
            <button
              onClick={handlePushAikrofy}
              disabled={selected.length === 0}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-indigo-500 hover:bg-indigo-400 disabled:opacity-40 text-white text-xs font-semibold cursor-pointer"
            >
              <Send className="w-3.5 h-3.5" />
              {t.pushAikrofy} ({selected.length})
            </button>
            <a
              href={`${API_URL}/v1/leads/export/csv`}
              className="inline-flex items-center gap-2 px-4 py-2 rounded-lg border border-slate-700 hover:border-slate-500 text-slate-200 text-xs font-medium"
            >
              <Download className="w-3.5 h-3.5" />
              {t.exportCsv}
            </a>
          </div>
        </div>

        {/* Table */}
        <div className="overflow-x-auto rounded-xl border border-slate-800 bg-[#0f1420]">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-800 text-xs text-slate-400 uppercase">
              <tr>
                <th className="p-3 w-10"></th>
                <th className="p-3">{locale === "es" ? "Empresa" : "Company"}</th>
                <th className="p-3">{locale === "es" ? "Ubicación" : "Location"}</th>
                <th className="p-3">{locale === "es" ? "Industria" : "Industry"}</th>
                <th className="p-3">ICP</th>
                <th className="p-3">{locale === "es" ? "Contacto" : "Contact"}</th>
                <th className="p-3">{locale === "es" ? "Observaciones" : "Context"}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/60">
              {loadingLeads ? (
                <>
                  <tr>
                    <td colSpan={7} className="px-4 py-3 text-center text-xs text-emerald-400/90 bg-emerald-500/5">
                      {locale === "es"
                        ? "Sincronizando tu base de leads..."
                        : "Syncing your lead intelligence..."}
                    </td>
                  </tr>
                  {Array.from({ length: 6 }).map((_, idx) => (
                    <tr key={idx} className="animate-pulse">
                      <td className="p-3"><div className="w-4 h-4 rounded bg-slate-800" /></td>
                      <td className="p-3 space-y-1.5"><div className="h-3.5 w-36 rounded bg-slate-800" /><div className="h-2.5 w-24 rounded bg-slate-800/70" /></td>
                      <td className="p-3"><div className="h-3.5 w-24 rounded bg-slate-800" /></td>
                      <td className="p-3"><div className="h-5 w-28 rounded-md bg-slate-800" /></td>
                      <td className="p-3"><div className="h-5 w-8 mx-auto rounded-full bg-slate-800" /></td>
                      <td className="p-3 space-y-1.5"><div className="h-3 w-32 rounded bg-slate-800" /><div className="h-3 w-24 rounded bg-slate-800/70" /></td>
                      <td className="p-3"><div className="h-6 w-28 rounded bg-slate-800" /></td>
                    </tr>
                  ))}
                </>
              ) : leads.length === 0 ? (
                <tr>
                  <td colSpan={7} className="p-8 text-center text-slate-500">
                    {locale === "es"
                      ? "Aún no tienes leads en tu cuenta. Escribe un país/ciudad arriba y haz clic en 'Descubrir en Vivo (Overture)'."
                      : "No leads in your account yet. Enter a country/city above and click 'Discover Live (Overture)'."}
                  </td>
                </tr>
              ) : (
                leads.map((c) => (
                  <tr key={c.id} className="hover:bg-slate-800/30">
                    <td className="p-3">
                      <input
                        type="checkbox"
                        checked={selected.includes(c.id)}
                        onChange={(e) =>
                          setSelected((prev) =>
                            e.target.checked ? [...prev, c.id] : prev.filter((id) => id !== c.id)
                          )
                        }
                      />
                    </td>
                    <td className="p-3 max-w-[260px]">
                      <button
                        onClick={() => openCompanyDrawer(c)}
                        className="font-semibold text-white hover:text-emerald-400 text-left transition cursor-pointer"
                      >
                        {c.trade_name || c.legal_name}
                      </button>
                      {c.website && (
                        <a
                          href={c.website}
                          target="_blank"
                          className="text-xs text-emerald-400 hover:underline flex items-start gap-1 break-all mt-0.5"
                        >
                          <Globe className="w-3 h-3 shrink-0 mt-0.5" />
                          <span>{c.website}</span>
                        </a>
                      )}
                    </td>
                    <td className="p-3 text-slate-300 whitespace-nowrap">
                      <div>
                        {c.city || "-"}, <span className="font-mono text-xs text-slate-400">{c.country_code}</span>
                      </div>
                      {c.latitude != null && c.longitude != null && (
                        <div className="flex gap-2.5 mt-1 text-[11px]">
                          <a
                            href={`https://www.google.com/maps/search/?api=1&query=${c.latitude},${c.longitude}`}
                            target="_blank"
                            className="text-sky-400 hover:underline"
                          >
                            Google Maps
                          </a>
                          <a
                            href={`https://maps.apple.com/?ll=${c.latitude},${c.longitude}&q=${encodeURIComponent(c.trade_name || c.legal_name)}`}
                            target="_blank"
                            className="text-slate-400 hover:text-white hover:underline"
                          >
                            Apple Maps
                          </a>
                        </div>
                      )}
                    </td>
                    <td className="p-3 max-w-[200px] break-words">
                      {(() => {
                        const raw = locale === "es" ? c.industry_es || c.industry_en : c.industry_en || c.industry_es;
                        const tags = raw ? raw.split(",").map((t) => t.trim()).filter(Boolean) : [];
                        return (
                          <div className="flex flex-wrap items-center gap-1">
                            {tags.map((tag) => (
                              <span
                                key={tag}
                                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-slate-800/90 text-slate-200 text-[11px] leading-snug"
                              >
                                {tag}
                                <button
                                  onClick={() => handleUpdateIndustryTags(c.id, tags.filter((t) => t !== tag))}
                                  className="text-slate-400 hover:text-rose-400 cursor-pointer ml-0.5"
                                  title={locale === "es" ? "Eliminar etiqueta" : "Remove tag"}
                                >
                                  ×
                                </button>
                              </span>
                            ))}
                            {editingIndustryId === c.id ? (
                              <input
                                autoFocus
                                value={industryDraft}
                                onChange={(e) => setIndustryDraft(e.target.value)}
                                onBlur={() => {
                                  if (industryDraft.trim()) {
                                    handleUpdateIndustryTags(c.id, [...tags, industryDraft.trim()]);
                                  } else {
                                    setEditingIndustryId(null);
                                  }
                                }}
                                onKeyDown={(e) => {
                                  if (e.key === "Enter" && industryDraft.trim()) {
                                    handleUpdateIndustryTags(c.id, [...tags, industryDraft.trim()]);
                                  }
                                  if (e.key === "Escape") setEditingIndustryId(null);
                                }}
                                placeholder={locale === "es" ? "+ Etiqueta..." : "+ Tag..."}
                                className="w-28 px-2 py-0.5 rounded bg-slate-900 border border-emerald-500 text-[11px] text-white outline-none"
                              />
                            ) : (
                              <button
                                onClick={() => {
                                  setEditingIndustryId(c.id);
                                  setIndustryDraft("");
                                }}
                                className="px-1.5 py-0.5 rounded text-[11px] bg-slate-800/60 hover:bg-slate-700 text-emerald-400 border border-slate-700/80 cursor-pointer"
                                title={locale === "es" ? "Agregar etiqueta de industria" : "Add industry tag"}
                              >
                                +
                              </button>
                            )}
                          </div>
                        );
                      })()}
                    </td>
                    <td className="p-3 w-16 text-center">
                      <span className="px-2 py-0.5 rounded-full text-xs font-bold bg-emerald-500/15 text-emerald-400">
                        {c.icp_score}
                      </span>
                    </td>
                    <td className="p-3 text-xs text-slate-300 space-y-1">
                      <div>{c.primary_email || "-"}</div>
                      <div className="flex items-center gap-2 text-slate-400">
                        <span>{c.primary_phone_e164 || "-"}</span>
                        {c.primary_phone_e164 && (
                          <span className="inline-flex items-center gap-1.5">
                            <a
                              href={`https://wa.me/${c.primary_phone_e164.replace(/[^0-9]/g, "")}`}
                              target="_blank"
                              className="px-1.5 py-0.5 rounded bg-green-500/15 hover:bg-green-500/30 text-green-400 text-[11px]"
                              title="WhatsApp"
                            >
                              💬
                            </a>
                            <a
                              href={`tel:${c.primary_phone_e164}`}
                              className="px-1.5 py-0.5 rounded bg-sky-500/15 hover:bg-sky-500/30 text-sky-400 text-[11px]"
                              title={locale === "es" ? "Llamar" : "Call"}
                            >
                              📞
                            </a>
                          </span>
                        )}
                      </div>
                      {(!c.primary_email || !c.primary_phone_e164) && (
                        <button
                          onClick={() => handleRefineContact(c.id)}
                          disabled={refiningId === c.id}
                          className="px-2 py-0.5 rounded text-[11px] bg-amber-500/15 hover:bg-amber-500/30 text-amber-300 border border-amber-500/30 cursor-pointer disabled:opacity-40"
                        >
                          {refiningId === c.id ? "..." : locale === "es" ? "🔍 Refinar" : "🔍 Refine"}
                        </button>
                      )}
                    </td>
                    <td className="p-3 max-w-xs space-y-1.5">
                      {(locale === "es" ? c.summary_es || c.summary_en : c.summary_en || c.summary_es) ? (
                        <p className="text-xs text-slate-300 leading-relaxed">
                          {locale === "es" ? c.summary_es || c.summary_en : c.summary_en || c.summary_es}
                        </p>
                      ) : (
                        <button
                          onClick={() => handleEnrichRow(c.id)}
                          disabled={enrichingId === c.id}
                          className="px-2.5 py-1 rounded text-[11px] bg-cyan-500/15 hover:bg-cyan-500/30 text-cyan-300 border border-cyan-500/30 cursor-pointer disabled:opacity-40"
                        >
                          {enrichingId === c.id ? "..." : locale === "es" ? "✨ Generar contexto" : "✨ Generate context"}
                        </button>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination & Rows per Page */}
        {totalMatching > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-slate-400 pt-2">
            <span>
              {locale === "es"
                ? `Mostrando ${(page - 1) * pageSize + 1}–${Math.min(page * pageSize, totalMatching)} de ${totalMatching} resultados`
                : `Showing ${(page - 1) * pageSize + 1}–${Math.min(page * pageSize, totalMatching)} of ${totalMatching} results`}
            </span>

            <div className="flex items-center gap-2">
              <span>{locale === "es" ? "Filas por página:" : "Rows per page:"}</span>
              <select
                value={pageSize}
                onChange={(e) => {
                  const newSize = Number(e.target.value);
                  setPageSize(newSize);
                  setPage(1);
                  loadData(undefined, 1, newSize);
                }}
                className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200 text-xs outline-none"
              >
                <option value={25}>25</option>
                <option value={50}>50</option>
                <option value={100}>100</option>
              </select>
            </div>

            <div className="flex items-center gap-2">
              <button
                disabled={page <= 1}
                onClick={() => {
                  const p = page - 1;
                  setPage(p);
                  loadData(undefined, p);
                }}
                className="px-3 py-1.5 rounded-lg border border-slate-700 hover:border-slate-500 disabled:opacity-40 text-slate-200 cursor-pointer"
              >
                {locale === "es" ? "← Anterior" : "← Prev"}
              </button>
              <span className="text-slate-300 font-medium">
                {page} / {Math.max(1, Math.ceil(totalMatching / pageSize))}
              </span>
              <button
                disabled={page >= Math.ceil(totalMatching / pageSize)}
                onClick={() => {
                  const p = page + 1;
                  setPage(p);
                  loadData(undefined, p);
                }}
                className="px-3 py-1.5 rounded-lg border border-slate-700 hover:border-slate-500 disabled:opacity-40 text-slate-200 cursor-pointer"
              >
                {locale === "es" ? "Siguiente →" : "Next →"}
              </button>
            </div>
          </div>
        )}
      </main>

      {/* Company Deep-Dive Drawer (Ficha de Empresa por Etapas) */}
      {selectedCompany && (
        <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-xs flex justify-end" onClick={() => setSelectedCompany(null)}>
          <div
            className="w-full max-w-lg bg-[#0b0f19] border-l border-slate-800 h-full overflow-y-auto p-6 space-y-6"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between gap-4 border-b border-slate-800 pb-4">
              <div>
                <h2 className="text-xl font-bold text-white">{selectedCompany.trade_name || selectedCompany.legal_name}</h2>
                <p className="text-xs text-slate-400 mt-1">
                  {selectedCompany.city || "-"}, {selectedCompany.country_code} · ICP{" "}
                  <span className="text-emerald-400 font-bold">{selectedCompany.icp_score}</span>
                </p>
              </div>
              <button
                onClick={() => setSelectedCompany(null)}
                className="text-slate-400 hover:text-white text-lg px-2 cursor-pointer"
              >
                ×
              </button>
            </div>

            {/* Stage 1: Public Company Data */}
            <div className="p-4 rounded-xl bg-[#0f1420] border border-slate-800 space-y-2.5 text-xs">
              <div className="flex items-center justify-between">
                <h3 className="font-semibold text-white uppercase tracking-wider text-[11px]">
                  {locale === "es" ? "1. Datos Públicos de la Empresa" : "1. Public Company Data"}
                </h3>
                <button
                  onClick={async () => {
                    await handleRefineContact(selectedCompany.id);
                  }}
                  disabled={refiningId === selectedCompany.id}
                  className="px-2.5 py-1 rounded bg-amber-500/15 hover:bg-amber-500/30 text-amber-300 border border-amber-500/30 cursor-pointer"
                >
                  {refiningId === selectedCompany.id ? "..." : locale === "es" ? "🔍 Refinar datos" : "🔍 Refine data"}
                </button>
              </div>
              <div className="text-slate-300">
                <span className="text-slate-500">RUC / Tax ID: </span>
                <span className="font-mono text-emerald-400">{selectedCompany.registry_id || "-"}</span>
              </div>
              <div className="text-slate-300">
                <span className="text-slate-500">{locale === "es" ? "Dirección: " : "Address: "}</span>
                {selectedCompany.address_normalized || "-"}
              </div>
              <div className="text-slate-300">
                <span className="text-slate-500">Web: </span>
                {selectedCompany.website ? (
                  <a href={selectedCompany.website} target="_blank" className="text-emerald-400 hover:underline break-all">
                    {selectedCompany.website}
                  </a>
                ) : "-"}
              </div>
              <div className="text-slate-300">
                <span className="text-slate-500">Email: </span>{selectedCompany.primary_email || "-"}
              </div>
              <div className="text-slate-300">
                <span className="text-slate-500">{locale === "es" ? "Teléfono: " : "Phone: "}</span>
                {selectedCompany.primary_phone_e164 || "-"}
              </div>
              {selectedCompany.social_profiles && Object.keys(selectedCompany.social_profiles).length > 0 && (
                <div className="flex flex-wrap gap-2 pt-1">
                  {Object.entries(selectedCompany.social_profiles).map(([plat, url]) => (
                    <a
                      key={plat}
                      href={url}
                      target="_blank"
                      className="px-2 py-0.5 rounded bg-slate-800 text-sky-400 hover:underline capitalize"
                    >
                      {plat} →
                    </a>
                  ))}
                </div>
              )}
            </div>

            {/* Stage 2: Decision Makers & Team (Global Waterfall) */}
            <div className="p-4 rounded-xl bg-[#0f1420] border border-slate-800 space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <h3 className="font-semibold text-white uppercase tracking-wider text-[11px]">
                  {locale === "es" ? "2. Equipo, Gerentes y Redes" : "2. Team, Executives & Socials"}
                </h3>
                <button
                  onClick={() => handleWaterfallTeam(selectedCompany.id)}
                  disabled={waterfallId === selectedCompany.id}
                  className="px-2.5 py-1 rounded bg-indigo-500/20 hover:bg-indigo-500/35 text-indigo-300 border border-indigo-500/40 cursor-pointer"
                >
                  {waterfallId === selectedCompany.id ? "..." : locale === "es" ? "🔎 Investigar en cascada" : "🔎 Run Waterfall"}
                </button>
              </div>
              {(contactsMap[selectedCompany.id] || []).length === 0 ? (
                <p className="text-slate-500">
                  {locale === "es"
                    ? "Haz clic en 'Investigar en cascada' para buscar gerentes, directivos y perfiles públicos en LinkedIn/web."
                    : "Click 'Run Waterfall' to discover executives, managers, and public LinkedIn/web profiles."}
                </p>
              ) : (
                <div className="space-y-2">
                  {contactsMap[selectedCompany.id].map((ct: any) => (
                    <div key={ct.id} className="p-2.5 rounded-lg bg-slate-900/80 border border-slate-800 space-y-0.5">
                      <div className="font-semibold text-white">{ct.full_name}</div>
                      {ct.role && <div className="text-slate-400">{ct.role}</div>}
                      <div className="flex gap-3 pt-1">
                        {ct.linkedin_url && (
                          <a href={ct.linkedin_url} target="_blank" className="text-sky-400 hover:underline">
                            LinkedIn →
                          </a>
                        )}
                        {ct.email && <span className="text-emerald-400">{ct.email}</span>}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Stage 3: Commercial Context */}
            <div className="p-4 rounded-xl bg-[#0f1420] border border-slate-800 space-y-2.5 text-xs">
              <div className="flex items-center justify-between">
                <h3 className="font-semibold text-white uppercase tracking-wider text-[11px]">
                  {locale === "es" ? "3. Contexto Comercial" : "3. Commercial Context"}
                </h3>
                <button
                  onClick={() => handleEnrichRow(selectedCompany.id)}
                  disabled={enrichingId === selectedCompany.id}
                  className="px-2.5 py-1 rounded bg-cyan-500/15 hover:bg-cyan-500/30 text-cyan-300 border border-cyan-500/30 cursor-pointer"
                >
                  {enrichingId === selectedCompany.id ? "..." : locale === "es" ? "✨ Generar contexto" : "✨ Generate context"}
                </button>
              </div>
              <p className="text-slate-300 leading-relaxed">
                {(locale === "es"
                  ? selectedCompany.summary_es || selectedCompany.summary_en
                  : selectedCompany.summary_en || selectedCompany.summary_es) ||
                  (locale === "es" ? "Sin contexto generado aún." : "No context generated yet.")}
              </p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
