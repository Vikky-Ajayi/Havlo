import { useCallback, useEffect, useState } from 'react';
import { api, API_BASE } from '../lib/api';
import type { StaleProspectAbandonedItem, StaleProspectConsoleDetail, StaleProspectConsoleListItem, UtmTouch } from '../lib/api';
import { ReportAccuracyPanel } from './ReportAccuracyPanel';
import { ModelComparisonPanel } from './ModelComparisonPanel';
import { DatasetPanel } from './DatasetPanel';
import { AgentRecordsPanel } from './AgentRecordsPanel';
import { PromoCodesPanel } from './PromoCodesPanel';

interface AgentConsoleItem {
  account_id: string;
  agent_code: string;
  company_name: string;
  brand?: string | null;
  letter_branch_name?: string | null;
  letter_address?: string | null;
  listing_count: number;
  letter_first_downloaded_at?: string | null;
  code_looked_up_at?: string | null;
  properties_opened: number;
  properties_unlocked: number;
  contact_name?: string | null;
  contact_email?: string | null;
  contact_phone?: string | null;
  unsubscribed?: boolean;
}

// ── Report edit shape ───────────────────────────────────────────────────────
// Mirrors the same subset DashboardStaleListings.tsx already edits for
// StaleListingAssessment reports — same underlying schema (both come from
// groq_service.generate_stale_listing_report), so the same editable fields
// make sense here.

interface KeyFinding { title: string; description: string; type: string; icon?: string; }
interface ActionItem { priority: string; title: string; description: string; bullets: string[]; why_it_matters?: string; }
interface ComparableSale { address: string; beds: number | string; property_type: string; sold_asking: string; is_subject?: boolean; }
interface ReportEdit {
  overall_score: number;
  scores: { photos: number; pricing: number; description: number; positioning: number };
  key_findings: KeyFinding[];
  action_plan: ActionItem[];
  comparable_sales: ComparableSale[];
  pricing_recommendation: string;
  pricing_recommendation_detail: string;
  executive_summary: string;
}

function parseReport(data: Record<string, unknown>): ReportEdit {
  const scores = (data.scores as Record<string, number>) || {};
  return {
    overall_score: Number(data.overall_score) || 50,
    scores: {
      photos: Number(scores.photos) || 50,
      pricing: Number(scores.pricing) || 50,
      description: Number(scores.description) || 50,
      positioning: Number(scores.positioning) || 50,
    },
    key_findings: (Array.isArray(data.key_findings) ? data.key_findings : []).map((f: Record<string, unknown>) => ({
      title: String(f.title || ''), description: String(f.description || ''), type: String(f.type || 'issue'), icon: String(f.icon || ''),
    })),
    action_plan: (Array.isArray(data.action_plan) ? data.action_plan : []).map((a: Record<string, unknown>) => ({
      priority: String(a.priority || 'MEDIUM'), title: String(a.title || ''), description: String(a.description || ''),
      bullets: Array.isArray(a.bullets) ? a.bullets.map(String) : [], why_it_matters: String(a.why_it_matters || ''),
    })),
    comparable_sales: (Array.isArray(data.comparable_sales) ? data.comparable_sales : []).map((c: Record<string, unknown>) => ({
      address: String(c.address || ''), beds: (c.beds as number | string) ?? '', property_type: String(c.property_type || ''),
      sold_asking: String(c.sold_asking || ''), is_subject: Boolean(c.is_subject),
    })),
    pricing_recommendation: String(data.pricing_recommendation || ''),
    pricing_recommendation_detail: String(data.pricing_recommendation_detail || ''),
    executive_summary: String(data.executive_summary || ''),
  };
}

// Leads from the ads, analyst-review, seller (/sell) and Rightmove (/rm)
// landing pages, by lead_source ('meta_seller', 'google_agent', 'review_seller',
// 'sell_seller', 'rm_seller', ...).
// "Email · abandonment (stage_3)", from a visit's UTM tags.
function touchText(t?: UtmTouch | null) {
  if (!t || !(t.label || t.source)) return null;
  const detail = [t.campaign, t.content ? `(${t.content})` : ''].filter(Boolean).join(' ');
  return `${t.label || t.source}${detail ? ` · ${detail}` : ''}${t.first_label ? `, first via ${t.first_label}` : ''}`;
}

function adLeadLabel(leadSource: string) {
  const who = leadSource.endsWith('_seller') ? 'vendor' : 'agent';
  if (leadSource.startsWith('review_')) return `Analyst review ${who}`;
  if (leadSource.startsWith('sell_')) return `Seller page ${who}`;
  if (leadSource.startsWith('rm_')) return `Rightmove page ${who}`;
  if (leadSource.startsWith('meta2_')) return `Meta2 ${who}`;
  if (leadSource.startsWith('promo_')) return `Promo page ${who}`;
  if (leadSource.startsWith('campaign_')) return `Campaign page ${who}`;
  return `${leadSource.startsWith('google_') ? 'Google' : 'Meta'} ads ${who}`;
}
const adLeadColor = (leadSource: string) =>
  leadSource.startsWith('review_') ? '#A409D2'
    : leadSource.startsWith('google_') ? '#34A853'
    : leadSource.startsWith('sell_') ? '#E8710A'
    : leadSource.startsWith('rm_') ? '#00897B'
    : leadSource.startsWith('meta2_') ? '#0B3D91'
    : leadSource.startsWith('promo_') ? '#B54708'
    : leadSource.startsWith('campaign_') ? '#0E7090'
    : '#1877F2';

function emptyManualForm() {
  return { rightmove_url: '', address: '' };
}

const STATUS_LABELS: Record<string, string> = {
  identified: 'Identified', report_ready: 'Report ready', letter_ready: 'Letter ready',
  email_queued: 'Email queued', email_sending: 'Sending', email_sent: 'Sent', email_failed: 'Send failed', email_skipped: 'Send skipped',
};

// Follow Up tab funnel stages — furthest one each prospect reached.
const STAGE_LABELS: Record<string, string> = {
  looked_up: 'Looked up', details_submitted: 'Details submitted', reached_checkout: 'Reached checkout', paid: 'Paid',
};
const STAGE_COLORS: Record<string, { background: string; color: string }> = {
  looked_up: { background: '#F1F5F9', color: '#475569' },
  details_submitted: { background: '#FEF3C7', color: '#92400E' },
  reached_checkout: { background: '#FFEDD5', color: '#C2410C' },
  paid: { background: '#DCFCE7', color: '#15803D' },
};
type FunnelStage = '' | 'looked_up' | 'details_submitted' | 'reached_checkout' | 'paid';
type FunnelSource = '' | 'letter' | 'meta' | 'google' | 'review' | 'sell' | 'rm' | 'meta2' | 'promo' | 'campaign';
// Which funnel a Follow Up row came through (the backend's `source` filter).
const SOURCE_LABELS: Record<string, string> = {
  '': 'All funnels', letter: 'Letters (/check)', meta: 'Meta ads (/assess)', google: 'Google ads (/g)',
  review: 'Analyst review (/review)', sell: 'Seller page (/sell)', rm: 'Rightmove pages (/rm)', meta2: 'Meta2 offer (/offer)', promo: 'Promo page (/assess/promo)', campaign: 'Campaign page (/assess/campaign)',
};
const fmtDateTime = (v?: string | null) =>
  v ? new Date(v).toLocaleString('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }) : '—';

const formatMoney = (v: number | null | undefined, us: boolean) =>
  v == null ? '—' : `${us ? '$' : '£'}${Math.round(v).toLocaleString(us ? 'en-US' : 'en-GB')}`;

function Pager({ page, pageSize, total, onChange }: { page: number; pageSize: number; total: number; onChange: (page: number) => void }) {
  const pageCount = Math.max(1, Math.ceil(total / pageSize));
  if (pageCount <= 1) return null;
  const rangeStart = total === 0 ? 0 : page * pageSize + 1;
  const rangeEnd = Math.min(total, (page + 1) * pageSize);
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 12, justifyContent: 'center', margin: '22px 0 0', flexWrap: 'wrap' }}>
      <button
        className="spc-btn spc-btn-ghost"
        disabled={page === 0}
        onClick={() => onChange(page - 1)}
        style={{ opacity: page === 0 ? 0.5 : 1, cursor: page === 0 ? 'default' : 'pointer' }}
      >
        ← Previous
      </button>
      <span style={{ fontSize: 13, color: '#6B7280', fontWeight: 700 }}>
        {rangeStart}–{rangeEnd} of {total} · page {page + 1} of {pageCount}
      </span>
      <button
        className="spc-btn spc-btn-ghost"
        disabled={page >= pageCount - 1}
        onClick={() => onChange(page + 1)}
        style={{ opacity: page >= pageCount - 1 ? 0.5 : 1, cursor: page >= pageCount - 1 ? 'default' : 'pointer' }}
      >
        Next →
      </button>
    </div>
  );
}

export const StaleProspectsConsole = ({ country = 'UK' }: { country?: 'UK' | 'US' }) => {
  const isUS = country === 'US';
  const money = (v?: number | null) => formatMoney(v, isUS);
  const sourceName = isUS ? 'Zillow' : 'Rightmove';
  useEffect(() => {
    document.title = `${isUS ? 'America ' : ''}Stale Prospects Console — Havlo`;
    let meta = document.head.querySelector<HTMLMetaElement>('meta[name="robots"]');
    if (!meta) { meta = document.createElement('meta'); meta.setAttribute('name', 'robots'); document.head.appendChild(meta); }
    meta.setAttribute('content', 'noindex, nofollow');
  }, [isUS]);

  const [viewportWidth, setViewportWidth] = useState(() => (typeof window !== 'undefined' ? window.innerWidth : 1280));
  useEffect(() => {
    const onResize = () => setViewportWidth(window.innerWidth);
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);
  const isMobile = viewportWidth < 700;

  // Page size caps at what the backend allows (le=200) — 100 keeps each
  // page's grid reasonably fast to render while still halving the number
  // of page-clicks needed versus a smaller size.
  const PAGE_SIZE = 100;

  const [items, setItems] = useState<StaleProspectConsoleListItem[]>([]);
  const [total, setTotal] = useState(0);
  const [cities, setCities] = useState<string[]>([]);
  const [codeUsage, setCodeUsage] = useState<{ used: number; total: number } | null>(null);
  const [loading, setLoading] = useState(true);
  const [listError, setListError] = useState('');
  const [cityFilter, setCityFilterRaw] = useState('');
  const [treatedFilter, setTreatedFilterRaw] = useState<'all' | 'treated' | 'untreated'>('untreated');
  const [search, setSearchRaw] = useState('');
  const [page, setPage] = useState(0);
  // Applied separately from the textarea it comes from (codesFilterInput,
  // declared with the Letters-tab UI below) rather than debounced like
  // `search` — pasting a couple hundred codes at once shouldn't fire a
  // query after every keystroke the way a live search box does, so this
  // only updates (and triggers loadList) when "Apply" is clicked.
  const [codesFilter, setCodesFilterRaw] = useState('');
  // 'all': no filtering. 'has': address starts with a number (the normal
  // "123 Some Street" case). 'no': named properties, flat-only addresses,
  // etc. that don't start with a number.
  const [houseNumberFilter, setHouseNumberFilterRaw] = useState<'all' | 'has' | 'no'>('all');
  // Changing any filter invalidates whatever page you were on (e.g. page 3
  // of "All" almost certainly doesn't exist once you switch to "Treated") —
  // every filter setter below resets back to page 0 alongside the filter
  // itself, rather than a separate effect racing the debounced reload.
  const setCityFilter = (v: string) => { setCityFilterRaw(v); setPage(0); };
  const setTreatedFilter = (v: 'all' | 'treated' | 'untreated') => { setTreatedFilterRaw(v); setPage(0); };
  const setSearch = (v: string) => { setSearchRaw(v); setPage(0); };
  const setCodesFilter = (v: string) => { setCodesFilterRaw(v); setPage(0); };
  const setHouseNumberFilter = (v: 'all' | 'has' | 'no') => { setHouseNumberFilterRaw(v); setPage(0); };

  const loadList = useCallback(async () => {
    setLoading(true);
    setListError('');
    try {
      const res = await api.staleProspectsConsoleList({
        city: cityFilter || undefined,
        treated: treatedFilter === 'all' ? undefined : treatedFilter === 'treated',
        q: search.trim() || undefined,
        codes: codesFilter.trim() || undefined,
        hasHouseNumber: houseNumberFilter === 'all' ? undefined : houseNumberFilter === 'has',
        country,
        limit: PAGE_SIZE,
        offset: page * PAGE_SIZE,
      });
      setItems(res.items);
      setTotal(res.total);
      setCities(res.cities);
      if (res.property_codes_used != null) setCodeUsage({ used: res.property_codes_used, total: res.property_codes_total || 10000 });
    } catch (e) {
      setListError(e instanceof Error ? e.message : 'Could not load prospects.');
    } finally {
      setLoading(false);
    }
  }, [cityFilter, treatedFilter, search, codesFilter, houseNumberFilter, page, country]);

  useEffect(() => {
    const t = setTimeout(loadList, search ? 350 : 0);
    return () => clearTimeout(t);
  }, [loadList, search]);

  // ── Tab: "Prospects" (above) vs "Follow-up" (everyone a customer
  // actually interacted with by code/token — from just looking the code
  // up, through confirmed, details-submitted, to paid) ──────────────────
  // ?tab=stats opens the Stats tab directly (a link to share).
  const [tab, setTab] = useState<'prospects' | 'abandoned' | 'letters' | 'agents' | 'accuracy' | 'models' | 'dataset' | 'agent_records' | 'promo_codes'>(
    () => (new URLSearchParams(window.location.search).get('tab') === 'stats' ? 'dataset' : 'prospects'),
  );
  useEffect(() => {
    // Keep the address bar's link pointing at the open Stats tab.
    const url = new URL(window.location.href);
    if (tab === 'dataset') url.searchParams.set('tab', 'stats'); else url.searchParams.delete('tab');
    if (url.href !== window.location.href) window.history.replaceState(window.history.state, '', url);
  }, [tab]);
  const [abandonedItems, setAbandonedItems] = useState<StaleProspectAbandonedItem[]>([]);
  const [abandonedTotal, setAbandonedTotal] = useState(0);
  const [stageCounts, setStageCounts] = useState<Record<string, number>>({});
  const [abandonedLoading, setAbandonedLoading] = useState(false);
  const [abandonedError, setAbandonedError] = useState('');
  const [abandonedSearchRaw, setAbandonedSearchRaw] = useState('');
  const [includeUnsubscribedRaw, setIncludeUnsubscribedRaw] = useState(false);
  const [stageFilterRaw, setStageFilterRaw] = useState<FunnelStage>('');
  const [sourceFilter, setSourceFilterRaw] = useState<FunnelSource>('');
  const [audienceFilter, setAudienceFilterRaw] = useState<'' | 'owner' | 'agent'>('');
  const [awaitingReviewOnly, setAwaitingReviewOnlyRaw] = useState(false);
  const [awaitingReviewCount, setAwaitingReviewCount] = useState(0);
  // Only people who've paid for an optional service after their report.
  const [addonsOnly, setAddonsOnlyRaw] = useState(false);
  const [addonsPaidCount, setAddonsPaidCount] = useState(0);
  const [releasingId, setReleasingId] = useState<string | null>(null);
  // Leads marked as tests are left out of the list and counts unless shown.
  const [includeTests, setIncludeTestsRaw] = useState(false);
  const setIncludeTests = (v: boolean) => { setIncludeTestsRaw(v); setAbandonedPage(0); };
  const [abandonedPage, setAbandonedPage] = useState(0);
  const abandonedSearch = abandonedSearchRaw;
  const includeUnsubscribed = includeUnsubscribedRaw;
  const stageFilter = stageFilterRaw;
  const setAbandonedSearch = (v: string) => { setAbandonedSearchRaw(v); setAbandonedPage(0); };
  const setIncludeUnsubscribed = (v: boolean) => { setIncludeUnsubscribedRaw(v); setAbandonedPage(0); };
  const setStageFilter = (v: FunnelStage) => { setStageFilterRaw(v); setAwaitingReviewOnlyRaw(false); setAbandonedPage(0); };
  const setSourceFilter = (v: FunnelSource) => { setSourceFilterRaw(v); setAbandonedPage(0); };
  const setAudienceFilter = (v: '' | 'owner' | 'agent') => { setAudienceFilterRaw(v); setAbandonedPage(0); };
  const setAwaitingReviewOnly = (v: boolean) => { setAwaitingReviewOnlyRaw(v); if (v) setStageFilterRaw(''); setAbandonedPage(0); };
  const setAddonsOnly = (v: boolean) => { setAddonsOnlyRaw(v); setAbandonedPage(0); };

  const loadAbandoned = useCallback(async () => {
    setAbandonedLoading(true);
    setAbandonedError('');
    try {
      const res = await api.staleProspectsConsoleListAbandoned({
        includeUnsubscribed,
        stage: stageFilter || undefined,
        source: sourceFilter || undefined,
        audience: audienceFilter || undefined,
        awaitingReview: awaitingReviewOnly,
        addonsPaid: addonsOnly,
        includeTests,
        q: abandonedSearch.trim() || undefined,
        country,
        limit: PAGE_SIZE,
        offset: abandonedPage * PAGE_SIZE,
      });
      setAbandonedItems(res.items);
      setAbandonedTotal(res.total);
      setStageCounts(res.stage_counts || {});
      setAwaitingReviewCount(res.awaiting_review || 0);
      setAddonsPaidCount(res.addons_paid || 0);
    } catch (e) {
      setAbandonedError(e instanceof Error ? e.message : 'Could not load follow-up list.');
    } finally {
      setAbandonedLoading(false);
    }
  }, [includeUnsubscribed, includeTests, stageFilter, sourceFilter, audienceFilter, awaitingReviewOnly, addonsOnly, abandonedSearch, abandonedPage, country]);

  // A test run (e.g. the ads agency's own): out of the figures, or back in.
  const markTestLead = async (item: StaleProspectAbandonedItem, test: boolean) => {
    setFollowUpNotice('');
    setAbandonedError('');
    try {
      await api.staleProspectsConsoleMarkTestLead(item.prospect_id, test);
      setFollowUpNotice(test ? `${item.property_address} is marked as a test and left out of the figures.` : `${item.property_address} counts in the figures again.`);
      await loadAbandoned();
    } catch (e) {
      setAbandonedError(e instanceof Error ? e.message : 'Could not change that lead.');
    }
  };

  // "Release now" for an analyst-review report held for the analyst.
  const releaseReport = async (item: StaleProspectAbandonedItem) => {
    if (!window.confirm(`Release the report for ${item.property_address} now and email ${item.contact_email || 'the customer'} its link?`)) return;
    setReleasingId(item.prospect_id);
    setFollowUpNotice('');
    setAbandonedError('');
    try {
      await api.staleProspectsConsoleReleaseReport(item.prospect_id);
      setFollowUpNotice(`Report released for ${item.property_address}. The "report ready" email is on its way.`);
      await loadAbandoned();
    } catch (e) {
      setAbandonedError(e instanceof Error ? e.message : 'Could not release that report.');
    } finally {
      setReleasingId(null);
    }
  };

  useEffect(() => {
    if (tab !== 'abandoned') return;
    const t = setTimeout(loadAbandoned, abandonedSearch ? 350 : 0);
    return () => clearTimeout(t);
  }, [tab, loadAbandoned, abandonedSearch]);

  // Deleting a prospect (e.g. test lookups) asks for the console delete
  // code; the backend checks it and locks out repeated wrong guesses.
  const [deleteTarget, setDeleteTarget] = useState<StaleProspectAbandonedItem | null>(null);
  const [deleteCode, setDeleteCode] = useState('');
  const [deleteError, setDeleteError] = useState('');
  const [deleting, setDeleting] = useState(false);
  const [followUpNotice, setFollowUpNotice] = useState('');

  const openDelete = (item: StaleProspectAbandonedItem) => {
    setDeleteTarget(item);
    setDeleteCode('');
    setDeleteError('');
    setFollowUpNotice('');
  };
  const closeDelete = () => {
    if (!deleting) setDeleteTarget(null);
  };
  const confirmDelete = async () => {
    if (!deleteTarget || !deleteCode.trim()) return;
    setDeleting(true);
    setDeleteError('');
    try {
      await api.staleProspectsConsoleDelete(deleteTarget.prospect_id, deleteCode.trim());
      const removed = deleteTarget;
      setAbandonedItems(items => items.filter(i => i.prospect_id !== removed.prospect_id));
      setAbandonedTotal(t => Math.max(0, t - 1));
      setStageCounts(counts => ({ ...counts, [removed.status]: Math.max(0, (counts[removed.status] || 0) - 1) }));
      setFollowUpNotice(`Deleted ${removed.property_address || removed.property_code}.`);
      setDeleteTarget(null);
    } catch (e) {
      setDeleteError(e instanceof Error ? e.message : 'Could not delete this prospect.');
    } finally {
      setDeleting(false);
    }
  };

  const fmtDate = (v?: string | null) => v ? new Date(v).toLocaleDateString(isUS ? 'en-US' : 'en-GB', { day: '2-digit', month: 'short', year: 'numeric' }) : '—';

  // ── Tab: "Agents" (UK) — one letter per estate agency company with 2+
  // stale listings; the agency enters its code at /check/agent. See
  // app/services/agent_campaign.py. ────────────────────────────────────────
  const [agentItems, setAgentItems] = useState<AgentConsoleItem[]>([]);
  const [agentTotal, setAgentTotal] = useState(0);
  const [agentsLoading, setAgentsLoading] = useState(false);
  const [agentsError, setAgentsError] = useState('');
  const [agentsNotice, setAgentsNotice] = useState('');
  const [agentSearch, setAgentSearch] = useState('');

  const loadAgents = useCallback(async () => {
    setAgentsLoading(true);
    setAgentsError('');
    try {
      const params = new URLSearchParams({ limit: '500' });
      if (agentSearch.trim()) params.set('q', agentSearch.trim());
      const res = await fetch(`${API_BASE}/stale-listings/prospects-console/agents?${params.toString()}`);
      if (!res.ok) throw new Error(`Could not load agencies (HTTP ${res.status}).`);
      const data = await res.json();
      setAgentItems(data.items || []);
      setAgentTotal(data.total || 0);
    } catch (e) {
      setAgentsError(e instanceof Error ? e.message : 'Could not load agencies.');
    } finally {
      setAgentsLoading(false);
    }
  }, [agentSearch]);

  useEffect(() => {
    if (tab !== 'agents') return;
    const t = setTimeout(loadAgents, agentSearch ? 350 : 0);
    return () => clearTimeout(t);
  }, [tab, loadAgents, agentSearch]);

  const refreshAgencies = async () => {
    setAgentsNotice('');
    setAgentsError('');
    try {
      const res = await fetch(`${API_BASE}/stale-listings/prospects-console/agents/refresh`, { method: 'POST' });
      if (!res.ok) throw new Error(`Refresh failed (HTTP ${res.status}).`);
      const data = await res.json();
      setAgentsNotice(`${data.companies_with_stale_listings} agencies with 2+ stale listings (${data.created} new).`);
      await loadAgents();
    } catch (e) {
      setAgentsError(e instanceof Error ? e.message : 'Refresh failed.');
    }
  };
  const newAgentLetters = agentItems.filter(a => !a.letter_first_downloaded_at).length;

  // ── Detail / edit ──────────────────────────────────────────────────────
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<StaleProspectConsoleDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [editForm, setEditForm] = useState<ReportEdit | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveMsg, setSaveMsg] = useState('');
  const [viewMode, setViewMode] = useState<'preview' | 'edit'>('preview');
  const [addressEditing, setAddressEditing] = useState(false);
  const [addressDraft, setAddressDraft] = useState('');
  const [addressSaving, setAddressSaving] = useState(false);
  const [addressSaveMsg, setAddressSaveMsg] = useState('');

  const openDetail = async (id: string) => {
    setSelectedId(id);
    setDetail(null);
    setEditForm(null);
    setSaveMsg('');
    setViewMode('preview');
    setAddressEditing(false);
    setAddressSaveMsg('');
    setDetailLoading(true);
    try {
      const d = await api.staleProspectsConsoleGet(id);
      setDetail(d);
      setEditForm(parseReport(d.report_data));
    } catch (e) {
      setSaveMsg(e instanceof Error ? e.message : 'Could not load this prospect.');
    } finally {
      setDetailLoading(false);
    }
  };
  const closeDetail = () => { setSelectedId(null); setDetail(null); setEditForm(null); };

  const saveEdit = async () => {
    if (!selectedId || !editForm) return;
    setSaving(true);
    setSaveMsg('');
    try {
      const updated = await api.staleProspectsConsoleUpdateReport(selectedId, editForm as unknown as Record<string, unknown>);
      setDetail(updated);
      setSaveMsg('Saved — letter PDF regenerated.');
      setItems(prev => prev.map(it => it.prospect_id === selectedId ? { ...it, ...updated } : it));
    } catch (e) {
      setSaveMsg(e instanceof Error ? e.message : 'Save failed.');
    } finally {
      setSaving(false);
    }
  };

  const startEditingAddress = () => {
    if (!detail) return;
    setAddressDraft(detail.property_address);
    setAddressSaveMsg('');
    setAddressEditing(true);
  };
  const cancelEditingAddress = () => { setAddressEditing(false); setAddressSaveMsg(''); };

  const saveAddress = async () => {
    if (!selectedId) return;
    const next = addressDraft.trim();
    if (!next) { setAddressSaveMsg('Address cannot be empty.'); return; }
    setAddressSaving(true);
    setAddressSaveMsg('');
    try {
      const updated = await api.staleProspectsConsoleUpdateAddress(selectedId, next);
      setDetail(updated);
      setAddressEditing(false);
      setAddressSaveMsg('Saved — letter PDF regenerated.');
      // Keep the list row (and its address/postcode/city columns) in sync
      // without a full reload, same as saveEdit does for report fields.
      setItems(prev => prev.map(it => it.prospect_id === selectedId ? { ...it, ...updated } : it));
    } catch (e) {
      setAddressSaveMsg(e instanceof Error ? e.message : 'Save failed.');
    } finally {
      setAddressSaving(false);
    }
  };

  const toggleTreated = async (id: string, treated: boolean) => {
    try {
      const updated = await api.staleProspectsConsoleSetTreated(id, treated);
      setItems(prev => treatedFilter === 'all'
        ? prev.map(it => it.prospect_id === id ? { ...it, treated_at: updated.treated_at } : it)
        : prev.filter(it => it.prospect_id !== id));
      if (detail && detail.prospect_id === id) setDetail({ ...detail, treated_at: updated.treated_at });
    } catch {
      // Best-effort — list stays as-is, admin can retry the click.
    }
  };

  // ── America: on-demand Zillow scan ─────────────────────────────────────
  const [showScan, setShowScan] = useState(false);
  const [scanLocations, setScanLocations] = useState('');
  const [scanMax, setScanMax] = useState(40);
  const [scanStarting, setScanStarting] = useState(false);
  const [scanError, setScanError] = useState('');
  const [scanConfig, setScanConfig] = useState<{ proxy_configured: boolean; regions: string[]; min_price: number; min_days_on_market: number } | null>(null);
  const openScan = () => {
    setShowScan(true);
    setScanError('');
    api.staleProspectsConsoleUsScanConfig().then(setScanConfig).catch(() => setScanConfig(null));
  };
  const startScan = async () => {
    setScanStarting(true);
    setScanError('');
    try {
      const res = await api.staleProspectsConsoleUsScanStart({
        location_names: scanLocations.split('\n').map(l => l.trim()).filter(Boolean),
        max_candidates: scanMax,
      });
      setBulkKind('scan');
      setBulkRun({
        run_id: res.run_id, status: res.status, candidates_seen: res.candidates_seen,
        created_prospects_count: res.created_prospects_count, skipped_count: res.skipped_count,
        failed_count: res.failed_count, max_candidates: res.max_candidates, error_message: res.error_message,
      });
      setShowScan(false);
    } catch (e) {
      setScanError(e instanceof Error ? e.message : 'Could not start the scan.');
    } finally {
      setScanStarting(false);
    }
  };

  // ── Manual create ──────────────────────────────────────────────────────
  const [showManual, setShowManual] = useState(false);
  const [manualForm, setManualForm] = useState(emptyManualForm());
  const [manualSubmitting, setManualSubmitting] = useState(false);
  const [manualError, setManualError] = useState('');
  const [manualSuccess, setManualSuccess] = useState<{ property_code: string; preview_url: string } | null>(null);

  // Without this, the modal (position: fixed) "bobs" on mobile: touching
  // the semi-transparent backdrop scrolls the page underneath, which on
  // iOS Safari toggles the address bar and recalculates vh on every
  // scroll tick — the fixed overlay visibly jumps as a result. Locking
  // background scroll while either modal is open removes the trigger for
  // that entirely (the modal's own content still scrolls normally, since
  // that's a separate, nested scroll container).
  //
  // overflow:hidden on documentElement+body (the first thing tried here)
  // is not enough on real iOS Safari, even though it looked sufficient
  // under this Browser tool's mobile emulation — that emulation is
  // Chromium/Android, and iOS Safari has a well-known separate quirk: a
  // touch-drag on the body can still trigger its rubber-band scroll under
  // overflow:hidden. This page has ~290 prospect cards in the DOM behind
  // the modal (not virtualized), so there's plenty of scrollable height
  // for that to be visible. The robust fix for that specific iOS bug is
  // pinning the body with position:fixed at its current scroll offset,
  // then restoring both on close.
  const anyModalOpen = !!selectedId || showManual || showScan;
  useEffect(() => {
    if (!anyModalOpen) return;
    const scrollY = window.scrollY;
    const { body } = document;
    const prev = {
      position: body.style.position,
      top: body.style.top,
      left: body.style.left,
      right: body.style.right,
      width: body.style.width,
      htmlOverflow: document.documentElement.style.overflow,
    };
    document.documentElement.style.overflow = 'hidden';
    body.style.position = 'fixed';
    body.style.top = `-${scrollY}px`;
    body.style.left = '0';
    body.style.right = '0';
    body.style.width = '100%';
    return () => {
      document.documentElement.style.overflow = prev.htmlOverflow;
      body.style.position = prev.position;
      body.style.top = prev.top;
      body.style.left = prev.left;
      body.style.right = prev.right;
      body.style.width = prev.width;
      window.scrollTo(0, scrollY);
    };
  }, [anyModalOpen]);

  const submitManual = async () => {
    setManualError('');
    if (!manualForm.rightmove_url.trim() || !manualForm.address.trim()) {
      setManualError(`${sourceName} URL and address are both required.`);
      return;
    }
    setManualSubmitting(true);
    try {
      const res = await api.staleProspectsConsoleCreateManual({
        rightmove_url: manualForm.rightmove_url.trim(),
        address: manualForm.address.trim(),
        country,
      });
      setManualSuccess({ property_code: res.property_code, preview_url: res.preview_url });
      setManualForm(emptyManualForm());
      loadList();
    } catch (e) {
      setManualError(e instanceof Error ? e.message : 'Could not create this prospect.');
    } finally {
      setManualSubmitting(false);
    }
  };

  const closeManual = () => { setShowManual(false); setManualError(''); setManualSuccess(null); setManualForm(emptyManualForm()); };

  // ── Bulk CSV upload ────────────────────────────────────────────────────
  // Runs every row (rightmove_url, address) through the exact same
  // scrape/validate/create-report/create-letter pipeline as "Add manually",
  // just as a background job the console polls — a CSV can easily be
  // thousands of rows, far too slow to process within one HTTP request.
  const [bulkUploading, setBulkUploading] = useState(false);
  const [bulkKind, setBulkKind] = useState<'csv' | 'scan'>('csv');
  const [bulkError, setBulkError] = useState('');
  const [bulkRun, setBulkRun] = useState<{
    run_id: string; status: string; candidates_seen: number; created_prospects_count: number;
    skipped_count: number; failed_count: number; max_candidates: number; error_message?: string | null;
  } | null>(null);

  useEffect(() => {
    if (!bulkRun || bulkRun.status !== 'running') return;
    const interval = window.setInterval(async () => {
      try {
        const res = await api.staleProspectsConsoleBulkUploadStatus(bulkRun.run_id);
        setBulkRun({
          run_id: res.run_id, status: res.status, candidates_seen: res.candidates_seen,
          created_prospects_count: res.created_prospects_count, skipped_count: res.skipped_count,
          failed_count: res.failed_count, max_candidates: res.max_candidates, error_message: res.error_message,
        });
        if (res.status !== 'running') loadList();
      } catch {
        // Transient — the next tick will retry. The banner just stops
        // advancing until it does.
      }
    }, 3000);
    return () => window.clearInterval(interval);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bulkRun?.run_id, bulkRun?.status]);

  const handleBulkFileSelected = async (file: File | undefined) => {
    if (!file) return;
    setBulkError('');
    setBulkUploading(true);
    try {
      const res = await api.staleProspectsConsoleBulkUpload(file, country);
      setBulkKind('csv');
      setBulkRun({
        run_id: res.run_id, status: res.status, candidates_seen: res.candidates_seen,
        created_prospects_count: res.created_prospects_count, skipped_count: res.skipped_count,
        failed_count: res.failed_count, max_candidates: res.max_candidates, error_message: res.error_message,
      });
    } catch (e) {
      setBulkError(e instanceof Error ? e.message : 'Could not start the bulk upload.');
    } finally {
      setBulkUploading(false);
    }
  };

  // Poll the CSV upload's own auto-built letters ZIP (letters_zip_status on
  // the same run row) once the upload itself has finished — separate effect
  // from the upload-progress one above since this keeps polling after
  // bulkRun.status is already "completed"/"failed".
  useEffect(() => {
    if (!bulkRun || bulkRun.status === 'running' || bulkKind === 'scan') return;
    // Nothing was created, so build_letters_zip_for_run is never even
    // called server-side — no zip job will ever exist for this run.
    if (bulkRun.created_prospects_count === 0) return;
    // Bug fixed here: this used to also bail out on `!letters_zip_status`
    // (falsy/unset), on the assumption that "no status yet" meant "no zip
    // job". But the backend sets status to "completed" and only *then*
    // calls build_letters_zip_for_run, which is what actually sets
    // letters_zip_status to "building" — there's a real gap between those
    // two writes. A poll landing inside that gap saw letters_zip_status
    // still null, bailed out before ever starting the interval, and since
    // nothing was polling anymore, the frontend never found out the zip
    // job started (or finished) at all — confirmed live: the "Building
    // letters ZIP" banner would just hang, or never appear, depending on
    // exactly when that first poll landed. Only stop for the terminal
    // states themselves.
    if (bulkRun.letters_zip_status === 'ready' || bulkRun.letters_zip_status === 'failed') return;
    const interval = window.setInterval(async () => {
      try {
        const res = await api.staleProspectsConsoleBulkUploadStatus(bulkRun.run_id);
        setBulkRun(prev => (prev ? { ...prev, ...res } : prev));
      } catch {
        // Transient — next tick retries.
      }
    }, 3000);
    return () => window.clearInterval(interval);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bulkRun?.run_id, bulkRun?.status, bulkRun?.letters_zip_status, bulkRun?.created_prospects_count, bulkKind]);

  // ── Letters tab: pick prospects, generate a downloadable ZIP of their
  // letter PDFs ───────────────────────────────────────────────────────────
  // Selection persists across pages and filter changes within this tab —
  // an admin filtering by one location, selecting all, then switching to
  // another location to add more is the realistic way a big mail-out batch
  // gets built up.
  const [selectedLetterIds, setSelectedLetterIds] = useState<Set<string>>(new Set());
  // Filter-by-code-list: for narrowing straight to a known batch (e.g. "the
  // 197 codes from that CSV upload") instead of hunting through pages by
  // eye. Draft text is separate from the applied `codesFilter` so pasting
  // a couple hundred codes doesn't fire a query per keystroke.
  const [showCodesFilter, setShowCodesFilter] = useState(false);
  const [codesFilterDraft, setCodesFilterDraft] = useState('');
  const applyCodesFilter = () => { setCodesFilter(codesFilterDraft); };
  const clearCodesFilter = () => { setCodesFilterDraft(''); setCodesFilter(''); };
  const toggleLetterSelected = (id: string) => {
    setSelectedLetterIds(prev => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  };
  const allOnPageSelected = items.length > 0 && items.every(it => selectedLetterIds.has(it.prospect_id));
  const toggleSelectAllOnPage = () => {
    setSelectedLetterIds(prev => {
      const next = new Set(prev);
      if (allOnPageSelected) items.forEach(it => next.delete(it.prospect_id));
      else items.forEach(it => next.add(it.prospect_id));
      return next;
    });
  };

  const [lettersRun, setLettersRun] = useState<{
    run_id: string; letters_zip_status?: string | null; letters_zip_total?: number; letters_zip_done?: number;
    letters_zip_error?: string | null; letters_pdf_filename?: string | null;
  } | null>(null);
  const [lettersZipError, setLettersZipError] = useState('');
  const [lettersZipStarting, setLettersZipStarting] = useState(false);

  useEffect(() => {
    if (!lettersRun || lettersRun.letters_zip_status === 'ready' || lettersRun.letters_zip_status === 'failed') return;
    const interval = window.setInterval(async () => {
      try {
        const res = await api.staleProspectsConsoleLettersZipStatus(lettersRun.run_id);
        setLettersRun({
          run_id: res.run_id, letters_zip_status: res.letters_zip_status,
          letters_zip_total: res.letters_zip_total, letters_zip_done: res.letters_zip_done,
          letters_zip_error: res.letters_zip_error, letters_pdf_filename: res.letters_pdf_filename,
        });
      } catch {
        // Transient — next tick retries.
      }
    }, 3000);
    return () => window.clearInterval(interval);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lettersRun?.run_id, lettersRun?.letters_zip_status]);

  const generateLettersFolder = async () => {
    if (selectedLetterIds.size === 0) return;
    setLettersZipError('');
    setLettersZipStarting(true);
    try {
      const res = await api.staleProspectsConsoleLettersZipStart(Array.from(selectedLetterIds));
      setLettersRun({
        run_id: res.run_id, letters_zip_status: res.letters_zip_status,
        letters_zip_total: res.letters_zip_total, letters_zip_done: res.letters_zip_done,
        letters_zip_error: res.letters_zip_error, letters_pdf_filename: res.letters_pdf_filename,
      });
    } catch (e) {
      setLettersZipError(e instanceof Error ? e.message : 'Could not start building the ZIP.');
    } finally {
      setLettersZipStarting(false);
    }
  };

  return (
    <div className="spc-page">
      <style>{`
        .spc-page{min-height:100vh;background:#F6F7F9;font-family:Inter,Arial,sans-serif;color:#111}
        .spc-page,.spc-page *{box-sizing:border-box}
        .spc-shell{max-width:1400px;margin:0 auto;padding:${isMobile ? '18px 16px 60px' : '32px 32px 80px'}}
        .spc-header{display:flex;justify-content:space-between;align-items:${isMobile ? 'flex-start' : 'center'};flex-direction:${isMobile ? 'column' : 'row'};gap:14px;margin-bottom:22px}
        .spc-title{font-family:"Plus Jakarta Sans",sans-serif;font-weight:800;font-size:${isMobile ? 22 : 26};letter-spacing:-0.02em;margin:0}
        .spc-subtitle{margin:6px 0 0;color:#6B7280;font-size:13.5px;max-width:560px;line-height:1.55}
        .spc-header-actions{display:flex;gap:10px;flex-wrap:wrap}
        .spc-btn{border:0;border-radius:10px;padding:11px 18px;font-weight:800;font-size:13.5px;cursor:pointer;white-space:nowrap}
        .spc-btn-primary{background:#111;color:#fff}
        .spc-btn-primary:hover{background:#000}
        .spc-btn-ghost{background:#fff;color:#111;border:1px solid #E3E5E9}
        .spc-btn-ghost:hover{background:#F4F4F5}
        .spc-btn-danger{background:#B91C1C;color:#fff}
        .spc-btn-danger:hover{background:#991B1B}
        .spc-btn-danger:disabled{opacity:.5;cursor:not-allowed}
        .spc-btn-danger-ghost{background:#fff;color:#B91C1C;border:1px solid #F3C7C7;padding:6px 12px;font-size:12.5px}
        .spc-btn-danger-ghost:hover{background:#FEF2F2}
        .spc-stats{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:18px}
        .spc-stat{background:#fff;border:1px solid #EEF0F3;border-radius:12px;padding:12px 16px;min-width:110px}
        .spc-stat b{display:block;font-family:"Plus Jakarta Sans",sans-serif;font-size:20px;font-weight:800}
        .spc-stat span{color:#8A8F98;font-size:11.5px;font-weight:700;text-transform:uppercase;letter-spacing:.04em}
        .spc-filters{display:flex;gap:10px;flex-wrap:wrap;align-items:center;background:#fff;border:1px solid #EEF0F3;border-radius:14px;padding:14px;margin-bottom:20px}
        .spc-select,.spc-input{height:40px;border-radius:9px;border:1px solid #E3E5E9;padding:0 12px;font-size:13.5px;font-family:inherit;color:#111;background:#fff}
        /* A native <select> sizes itself to fit its widest <option> text by
           default, and a flex item's minimum width defaults to that content
           width (min-width:auto) rather than shrinking to fit the container.
           With 600+ city options here, the widest city name forced this
           select to ~720px even on a 375px mobile screen — which doesn't
           just overflow its own row, it forces the whole page's layout
           viewport to widen to fit, leaving the rest of the page rendered
           at "desktop width" and shrunk down (the empty horizontal space
           on mobile). min-width:0 lets it shrink like every other flex
           item; max-width caps it so it can never do this again. */
        .spc-select{min-width:0;max-width:100%}
        .spc-input{flex:1;min-width:180px;max-width:100%}
        @media (max-width:520px){.spc-input{min-width:0}}
        .spc-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:16px}
        .spc-card{background:#fff;border:1px solid #EEF0F3;border-radius:16px;overflow:hidden;display:flex;flex-direction:column;transition:box-shadow .15s,transform .15s}
        .spc-card:hover{box-shadow:0 10px 28px rgba(17,17,17,.08);transform:translateY(-2px)}
        .spc-card-img{height:150px;background:#F0F1F3 center/cover no-repeat;position:relative}
        .spc-card-img.empty::after{content:'No image';position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:#B4B8C0;font-size:12px;font-weight:700}
        .spc-badges{position:absolute;top:10px;left:10px;display:flex;gap:6px;flex-wrap:wrap}
        .spc-badge{font-size:10.5px;font-weight:800;text-transform:uppercase;letter-spacing:.03em;padding:4px 8px;border-radius:999px;background:rgba(17,17,17,.72);color:#fff}
        .spc-badge.manual{background:#7C3AED}
        .spc-badge.ad{background:#1877F2}
        .spc-badge.ad.google{background:#34A853}
        .spc-badge.ad.review{background:#A409D2}
        .spc-badge.ad.sell{background:#E8710A}
        .spc-badge.treated{background:#059669}
        .spc-badge.looked-up{background:#A409D2}
        .spc-card-body{padding:14px 16px 16px;display:flex;flex-direction:column;gap:8px;flex:1}
        .spc-addr{font-weight:800;font-size:14.5px;line-height:1.35;margin:0}
        .spc-meta{color:#6B7280;font-size:12.5px;display:flex;flex-wrap:wrap;gap:6px 10px}
        .spc-price{font-family:"Plus Jakarta Sans",sans-serif;font-weight:800;font-size:17px;color:#111;margin-top:2px}
        .spc-status-pill{align-self:flex-start;font-size:11px;font-weight:700;padding:3px 9px;border-radius:999px;background:#F0F1F3;color:#444}
        .spc-card-actions{display:flex;gap:8px;margin-top:auto;padding-top:6px}
        .spc-card-actions button{flex:1;border-radius:8px;border:1px solid #E3E5E9;background:#fff;padding:8px 10px;font-size:12.5px;font-weight:800;cursor:pointer}
        .spc-card-actions button.view{background:#111;color:#fff;border-color:#111}
        .spc-card-actions button.treated-on{background:#ECFDF5;border-color:#A7F3D0;color:#047857}
        .spc-empty{background:#fff;border:1px dashed #D8DAE0;border-radius:16px;padding:60px 20px;text-align:center;color:#8A8F98;font-size:14px}
        .spc-overlay{position:fixed;inset:0;background:rgba(17,17,17,.5);z-index:200;display:flex;align-items:${isMobile ? 'flex-end' : 'center'};justify-content:center;padding:${isMobile ? '0' : '24px'};overscroll-behavior:contain}
        .spc-modal{background:#fff;width:100%;max-width:900px;max-height:${isMobile ? '92vh' : '88vh'};max-height:${isMobile ? '92svh' : '88svh'};overflow:auto;overscroll-behavior:contain;-webkit-overflow-scrolling:touch;border-radius:${isMobile ? '20px 20px 0 0' : '20px'};padding:${isMobile ? '20px' : '32px'};position:relative}
        .spc-modal-sm{max-width:560px}
        .spc-close{position:sticky;top:0;float:right;border:0;background:#F4F4F5;border-radius:50%;width:34px;height:34px;font-size:16px;cursor:pointer;color:#444;z-index:2}
        .spc-modal h2{font-family:"Plus Jakarta Sans",sans-serif;font-weight:800;font-size:20px;margin:0 0 4px}
        .spc-modal .sub{color:#8A8F98;font-size:12.5px;margin:0 0 20px}
        .spc-field{display:flex;flex-direction:column;gap:6px;margin-bottom:14px}
        .spc-field label{font-size:12px;font-weight:800;color:#444;text-transform:uppercase;letter-spacing:.02em}
        .spc-field input,.spc-field textarea,.spc-field select{border:1px solid #E3E5E9;border-radius:9px;padding:10px 12px;font-size:14px;font-family:inherit;color:#111;width:100%}
        .spc-field textarea{resize:vertical;min-height:70px;line-height:1.5}
        .spc-row2{display:grid;grid-template-columns:${isMobile ? '1fr' : '1fr 1fr'};gap:12px}
        .spc-section-title{font-family:"Plus Jakarta Sans",sans-serif;font-weight:800;font-size:15px;margin:26px 0 12px;padding-top:18px;border-top:1px solid #EEF0F3}
        .spc-repeat-item{border:1px solid #EEF0F3;border-radius:12px;padding:14px;margin-bottom:12px;background:#FAFAFB}
        .spc-repeat-item-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:8px}
        .spc-repeat-item-head b{font-size:12.5px;color:#8A8F98}
        .spc-remove{border:0;background:#FEE2E2;color:#B91C1C;border-radius:6px;padding:4px 9px;font-size:11px;font-weight:800;cursor:pointer}
        .spc-add{border:1px dashed #C9CCD3;background:transparent;color:#444;border-radius:9px;padding:9px 14px;font-size:12.5px;font-weight:800;cursor:pointer;width:100%;margin-top:2px}
        .spc-save-bar{position:sticky;bottom:-32px;margin:24px -32px -32px;padding:16px 32px;background:#fff;border-top:1px solid #EEF0F3;display:flex;align-items:center;gap:12px;justify-content:flex-end}
        .spc-save-msg{margin-right:auto;font-size:12.5px;font-weight:700;color:#047857}
        .spc-link{color:#7C3AED;font-weight:800;font-size:13px;text-decoration:none}
        .spc-scores-grid{display:grid;grid-template-columns:repeat(${isMobile ? 2 : 4},1fr);gap:10px}
        .spc-score-field label{font-size:11px}
        .spc-loading{padding:80px 0;text-align:center;color:#8A8F98;font-size:14px}
        .spc-tabs{display:flex;gap:6px;border-bottom:1px solid #EEF0F3;margin:16px 0 18px}
        .spc-tabs button{border:0;background:transparent;padding:10px 4px;margin-right:18px;font-size:13.5px;font-weight:800;color:#9AA0AA;cursor:pointer;border-bottom:2px solid transparent}
        .spc-tabs button.active{color:#111;border-bottom-color:#111}
        .spc-preview-head{display:flex;gap:16px;align-items:center;padding-bottom:18px;border-bottom:1px solid #EEF0F3;margin-bottom:18px}
        .spc-preview-head img{width:96px;height:72px;border-radius:10px;object-fit:cover;flex-shrink:0}
        .spc-preview-head h3{font-family:"Plus Jakarta Sans",sans-serif;font-size:17px;margin:0 0 4px}
        .spc-preview-head p{margin:0;color:#6B7280;font-size:12.5px}
        .spc-preview-score{margin-left:auto;text-align:center;flex-shrink:0}
        .spc-preview-score b{display:block;font-family:"Plus Jakarta Sans",sans-serif;font-size:26px;font-weight:800}
        .spc-preview-score span{color:#9AA0AA;font-size:11px;font-weight:700}
        .spc-preview-section{margin-bottom:26px}
        .spc-preview-section h4{font-family:"Plus Jakarta Sans",sans-serif;font-size:14.5px;font-weight:800;margin:0 0 10px}
        .spc-preview-section p{font-size:13.5px;line-height:1.6;color:#333;margin:0 0 8px;white-space:pre-line}
        .spc-preview-empty{color:#9AA0AA;font-style:italic}
        .spc-preview-scores{display:grid;gap:10px}
        .spc-preview-score-bar{display:grid;grid-template-columns:100px 1fr 30px;align-items:center;gap:10px;font-size:12px;text-transform:capitalize;color:#555}
        .spc-preview-score-bar .track{height:8px;border-radius:999px;background:#F0F1F3;overflow:hidden}
        .spc-preview-score-bar .fill{height:100%;background:#7C3AED;border-radius:999px}
        .spc-preview-score-bar b{text-align:right;color:#111}
        .spc-preview-card{border:1px solid #EEF0F3;border-radius:12px;padding:12px 14px;margin-bottom:10px;background:#FAFAFB}
        .spc-preview-card b{font-size:13.5px;display:block;margin-bottom:4px}
        .spc-preview-card p{margin:0}
        .spc-priority-tag{font-size:10px;font-weight:800;padding:2px 7px;border-radius:999px;margin-right:4px}
        .spc-priority-tag.p-urgent{background:#FEE2E2;color:#B91C1C}
        .spc-priority-tag.p-high{background:#FEF3C7;color:#92400E}
        .spc-priority-tag.p-medium{background:#ECFDF5;color:#047857}
        .spc-preview-table{width:100%;border-collapse:collapse;font-size:12.5px}
        .spc-preview-table th{text-align:left;color:#9AA0AA;font-size:11px;text-transform:uppercase;padding:0 8px 8px 0}
        .spc-preview-table td{padding:8px 8px 8px 0;border-top:1px solid #EEF0F3}
      `}</style>

      <div className="spc-shell">
        <div className="spc-header">
          <div>
            <h1 className="spc-title">{isUS ? 'America Stale Prospects Console' : 'Stale Prospects Console'}</h1>
            <p className="spc-subtitle">
              {isUS
                ? 'Every stale Zillow listing found by the America scan or uploaded by CSV (plus anything added by hand) — browse, edit the report and letter, mark properties as dealt with, and generate the letters folder.'
                : 'Every property the automated Rightmove discovery has found (plus anything added by hand below) — browse, edit the report and letter, mark properties as dealt with, and add near-misses manually.'}
            </p>
            <p style={{ margin: '6px 0 0', fontSize: 13, fontWeight: 700 }}>
              <a href="/dashboard/stale-prospects" style={{ color: isUS ? '#888' : '#111', textDecoration: isUS ? 'none' : 'underline', marginRight: 14 }}>UK</a>
              <a href="/dashboard/stale-prospects/america" style={{ color: isUS ? '#111' : '#888', textDecoration: isUS ? 'underline' : 'none' }}>America</a>
            </p>
          </div>
          <div className="spc-header-actions">
            <button className="spc-btn spc-btn-ghost" onClick={tab === 'abandoned' ? loadAbandoned : tab === 'agents' ? loadAgents : loadList}>Refresh</button>
            {tab === 'agents' && (
              <>
                <button className="spc-btn spc-btn-ghost" onClick={refreshAgencies}>Rebuild agency list</button>
                <a
                  className="spc-btn spc-btn-primary"
                  href={`${API_BASE}/stale-listings/prospects-console/agents/letters.pdf?only_new=true&v=${Date.now()}`}
                  target="_blank"
                  rel="noreferrer"
                  onClick={() => window.setTimeout(loadAgents, 4000)}
                  style={{ opacity: newAgentLetters ? 1 : 0.5, pointerEvents: newAgentLetters ? 'auto' : 'none', textDecoration: 'none' }}
                >
                  Download new letters ({newAgentLetters})
                </a>
              </>
            )}
            {tab === 'letters' && (
              <button
                className="spc-btn spc-btn-primary"
                disabled={selectedLetterIds.size === 0 || lettersZipStarting}
                style={{ opacity: selectedLetterIds.size === 0 || lettersZipStarting ? 0.5 : 1, cursor: selectedLetterIds.size === 0 ? 'default' : 'pointer' }}
                onClick={generateLettersFolder}
              >
                {lettersZipStarting ? 'Starting…' : `Generate Folder (${selectedLetterIds.size})`}
              </button>
            )}
            {tab === 'prospects' && (
              <>
                {isUS && <button className="spc-btn spc-btn-primary" onClick={openScan}>Scan Zillow</button>}
                <button className={isUS ? 'spc-btn spc-btn-ghost' : 'spc-btn spc-btn-primary'} onClick={() => setShowManual(true)}>+ Add manually</button>
                <label
                  className="spc-btn spc-btn-ghost"
                  style={{ cursor: bulkUploading ? 'wait' : 'pointer', opacity: bulkUploading ? 0.6 : 1 }}
                >
                  {bulkUploading ? 'Uploading…' : isUS ? 'Upload CSV (zillow_url)' : 'Upload CSV'}
                  <input
                    type="file"
                    accept=".csv"
                    disabled={bulkUploading}
                    style={{ display: 'none' }}
                    onChange={e => { handleBulkFileSelected(e.target.files?.[0]); e.target.value = ''; }}
                  />
                </label>
              </>
            )}
          </div>
        </div>

        {tab === 'prospects' && (bulkError || bulkRun) && (
          <div
            style={{
              margin: '0 0 18px', padding: '12px 16px', borderRadius: 10,
              background: bulkError ? '#FEF2F2' : bulkRun?.status === 'completed' && !bulkRun.error_message ? '#F0FDF4' : '#FFFBEB',
              border: `1px solid ${bulkError ? '#FCA5A5' : bulkRun?.status === 'completed' && !bulkRun.error_message ? '#86EFAC' : '#FDE68A'}`,
              fontSize: 13, display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap',
            }}
          >
            {bulkError ? (
              <span style={{ color: '#B91C1C', fontWeight: 700 }}>{bulkError}</span>
            ) : bulkRun ? (
              <>
                <span style={{ fontWeight: 700 }}>
                  {bulkRun.status === 'running' && (bulkKind === 'scan'
                    ? `Scanning Zillow… ${bulkRun.candidates_seen} listings checked`
                    : `Processing CSV upload… ${bulkRun.candidates_seen}/${bulkRun.max_candidates} rows`)}
                  {bulkRun.status === 'completed' && !bulkRun.error_message && (bulkKind === 'scan' ? 'Zillow scan finished.' : 'CSV upload finished.')}
                  {bulkRun.status === 'completed' && bulkRun.error_message && 'Stopped early — Zillow blocked this session.'}
                  {bulkRun.status === 'failed' && (bulkKind === 'scan' ? 'Zillow scan failed.' : 'CSV upload failed.')}
                </span>
                {bulkRun.error_message && (
                  <span style={{ color: '#92400E', flexBasis: '100%', fontSize: 12 }}>
                    {bulkRun.error_message} Try again later, or add/rotate the scraper proxy.
                  </span>
                )}
                <span>Created {bulkRun.created_prospects_count}</span>
                <span style={{ color: '#92400E' }}>Skipped {bulkRun.skipped_count}</span>
                {bulkRun.failed_count > 0 && <span style={{ color: '#B91C1C' }}>Failed {bulkRun.failed_count}</span>}
                {bulkRun.status !== 'running' && bulkKind === 'csv' && bulkRun.created_prospects_count > 0 && (
                  bulkRun.letters_zip_status === 'ready' ? (
                    <span style={{ marginLeft: 'auto', display: 'flex', gap: 8 }}>
                      <a
                        className="spc-btn spc-btn-primary"
                        style={{ textDecoration: 'none', display: 'inline-block' }}
                        href={api.staleProspectsConsoleLettersZipDownloadUrl(bulkRun.run_id)}
                      >
                        Download letters ZIP
                      </a>
                      {bulkRun.letters_pdf_filename && (
                        <a
                          className="spc-btn spc-btn-ghost"
                          style={{ textDecoration: 'none', display: 'inline-block' }}
                          href={api.staleProspectsConsoleLettersPdfDownloadUrl(bulkRun.run_id)}
                        >
                          Download merged PDF
                        </a>
                      )}
                    </span>
                  ) : bulkRun.letters_zip_status === 'failed' ? (
                    <span style={{ marginLeft: 'auto', color: '#B91C1C' }}>Letters ZIP failed to build{bulkRun.letters_zip_error ? `: ${bulkRun.letters_zip_error}` : ''}</span>
                  ) : (
                    <span style={{ marginLeft: 'auto', color: '#92400E' }}>
                      Building letters ZIP… {bulkRun.letters_zip_done ?? 0}/{bulkRun.letters_zip_total ?? bulkRun.created_prospects_count}
                    </span>
                  )
                )}
                {bulkRun.status !== 'running' && (
                  <button
                    className="spc-btn spc-btn-ghost"
                    style={bulkRun.created_prospects_count > 0 && bulkKind === 'csv' ? undefined : { marginLeft: 'auto' }}
                    onClick={() => setBulkRun(null)}
                  >
                    Dismiss
                  </button>
                )}
              </>
            ) : null}
          </div>
        )}

        <div style={{ display: 'flex', gap: 8, marginBottom: 18, borderBottom: '1px solid #E5E7EB' }}>
          <button
            onClick={() => setTab('prospects')}
            style={{ padding: '10px 4px', marginRight: 20, background: 'none', border: 'none', borderBottom: tab === 'prospects' ? '2px solid #111111' : '2px solid transparent', fontWeight: 700, fontSize: 14, color: tab === 'prospects' ? '#111111' : '#888', cursor: 'pointer' }}
          >
            Prospects
          </button>
          <button
            onClick={() => setTab('abandoned')}
            style={{ padding: '10px 4px', marginRight: 20, background: 'none', border: 'none', borderBottom: tab === 'abandoned' ? '2px solid #111111' : '2px solid transparent', fontWeight: 700, fontSize: 14, color: tab === 'abandoned' ? '#111111' : '#888', cursor: 'pointer' }}
          >
            Follow Up
          </button>
          <button
            onClick={() => setTab('letters')}
            style={{ padding: '10px 4px', background: 'none', border: 'none', borderBottom: tab === 'letters' ? '2px solid #111111' : '2px solid transparent', fontWeight: 700, fontSize: 14, color: tab === 'letters' ? '#111111' : '#888', cursor: 'pointer' }}
          >
            Letters
          </button>
          {!isUS && (
            <button
              onClick={() => setTab('agents')}
              style={{ padding: '10px 4px', marginLeft: 20, background: 'none', border: 'none', borderBottom: tab === 'agents' ? '2px solid #111111' : '2px solid transparent', fontWeight: 700, fontSize: 14, color: tab === 'agents' ? '#111111' : '#888', cursor: 'pointer' }}
            >
              Agents
            </button>
          )}
          <button
            onClick={() => setTab('accuracy')}
            style={{ padding: '10px 4px', marginLeft: 20, background: 'none', border: 'none', borderBottom: tab === 'accuracy' ? '2px solid #111111' : '2px solid transparent', fontWeight: 700, fontSize: 14, color: tab === 'accuracy' ? '#111111' : '#888', cursor: 'pointer' }}
          >
            Report accuracy
          </button>
          {!isUS && (
            <button
              onClick={() => setTab('models')}
              style={{ padding: '10px 4px', marginLeft: 20, background: 'none', border: 'none', borderBottom: tab === 'models' ? '2px solid #111111' : '2px solid transparent', fontWeight: 700, fontSize: 14, color: tab === 'models' ? '#111111' : '#888', cursor: 'pointer' }}
            >
              Compare models
            </button>
          )}
          {!isUS && (
            <button
              onClick={() => setTab('dataset')}
              style={{ padding: '10px 4px', marginLeft: 20, background: 'none', border: 'none', borderBottom: tab === 'dataset' ? '2px solid #111111' : '2px solid transparent', fontWeight: 700, fontSize: 14, color: tab === 'dataset' ? '#111111' : '#888', cursor: 'pointer' }}
            >
              Stats
            </button>
          )}
          {!isUS && (
            <button
              onClick={() => setTab('agent_records')}
              style={{ padding: '10px 4px', marginLeft: 20, background: 'none', border: 'none', borderBottom: tab === 'agent_records' ? '2px solid #111111' : '2px solid transparent', fontWeight: 700, fontSize: 14, color: tab === 'agent_records' ? '#111111' : '#888', cursor: 'pointer' }}
            >
              Agent track records
            </button>
          )}
          {!isUS && (
            <button
              onClick={() => setTab('promo_codes')}
              style={{ padding: '10px 4px', marginLeft: 20, background: 'none', border: 'none', borderBottom: tab === 'promo_codes' ? '2px solid #111111' : '2px solid transparent', fontWeight: 700, fontSize: 14, color: tab === 'promo_codes' ? '#111111' : '#888', cursor: 'pointer' }}
            >
              Promo codes
            </button>
          )}
        </div>

        {tab === 'accuracy' && <ReportAccuracyPanel country={country} />}
        {tab === 'models' && <ModelComparisonPanel />}
        {tab === 'dataset' && <DatasetPanel />}
        {tab === 'agent_records' && <AgentRecordsPanel />}
        {tab === 'promo_codes' && <PromoCodesPanel />}

        {tab === 'prospects' && (
        <div className="spc-stats">
          <div className="spc-stat"><b>{total}</b><span>{treatedFilter === 'all' ? 'total' : treatedFilter}</span></div>
          <div className="spc-stat"><b>{cities.length}</b><span>Locations</span></div>
          {codeUsage && (
            <div className="spc-stat" title="4-digit codes on letters. You'll get an email at 90%.">
              <b style={codeUsage.used >= codeUsage.total * 0.9 ? { color: '#B91C1C' } : undefined}>
                {Math.round((100 * codeUsage.used) / codeUsage.total)}%
              </b>
              <span>Property codes used ({codeUsage.used.toLocaleString()} of {codeUsage.total.toLocaleString()})</span>
            </div>
          )}
        </div>
        )}

        {tab === 'prospects' && (
        <>
        <div className="spc-filters">
          <select className="spc-select" value={cityFilter} onChange={e => setCityFilter(e.target.value)}>
            <option value="">All locations</option>
            {cities.map(c => <option key={c} value={c}>{c}</option>)}
          </select>
          <select className="spc-select" value={treatedFilter} onChange={e => setTreatedFilter(e.target.value as 'all' | 'treated' | 'untreated')}>
            <option value="untreated">Not treated</option>
            <option value="treated">Treated</option>
            <option value="all">All</option>
          </select>
          <select className="spc-select" value={houseNumberFilter} onChange={e => setHouseNumberFilter(e.target.value as 'all' | 'has' | 'no')}>
            <option value="all">Any address</option>
            <option value="has">Has house number</option>
            <option value="no">No house number</option>
          </select>
          <input className="spc-input" placeholder={isUS ? 'Search address, ZIP or property code...' : 'Search address, postcode or property code...'} value={search} onChange={e => setSearch(e.target.value)} />
        </div>

        {listError && <p style={{ color: '#B91C1C', fontWeight: 700, fontSize: 13 }}>{listError}</p>}

        {loading ? (
          <div className="spc-loading">Loading prospects...</div>
        ) : items.length === 0 ? (
          <div className="spc-empty">No prospects match these filters.</div>
        ) : (
          <div className="spc-grid">
            {items.map(item => {
              const treated = !!item.treated_at;
              return (
                <div className="spc-card" key={item.prospect_id}>
                  <div className={`spc-card-img${item.image_url ? '' : ' empty'}`} style={item.image_url ? { backgroundImage: `url(${item.image_url})` } : undefined}>
                    <div className="spc-badges">
                      {item.is_manual && <span className="spc-badge manual">Manual</span>}
                      {item.lead_source && (
                        <span className={`spc-badge ad${item.lead_source.startsWith('google_') ? ' google' : item.lead_source.startsWith('review_') ? ' review' : item.lead_source.startsWith('sell_') ? ' sell' : ''}`}>
                          {adLeadLabel(item.lead_source)}
                        </span>
                      )}
                      {treated && <span className="spc-badge treated">Treated</span>}
                      {item.code_looked_up_at && <span className="spc-badge looked-up">Looked up {fmtDate(item.code_looked_up_at)}</span>}
                    </div>
                  </div>
                  <div className="spc-card-body">
                    <p className="spc-addr">{item.property_address}</p>
                    <div className="spc-meta">
                      <span>{item.postcode || (isUS ? 'No ZIP' : 'No postcode')}</span>
                      {item.bedrooms != null && <span>{item.bedrooms} bed</span>}
                      {item.property_type && <span>{item.property_type}</span>}
                    </div>
                    <div className="spc-price">{money(item.asking_price)}</div>
                    <span className="spc-status-pill">{STATUS_LABELS[item.processing_status] || item.processing_status}</span>
                    <div className="spc-card-actions">
                      <button className="view" onClick={() => openDetail(item.prospect_id)}>View & edit</button>
                      <button className={treated ? 'treated-on' : ''} onClick={() => toggleTreated(item.prospect_id, !treated)}>
                        {treated ? 'Treated ✓' : 'Mark treated'}
                      </button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
        <Pager page={page} pageSize={PAGE_SIZE} total={total} onChange={setPage} />
        </>
        )}

        {tab === 'abandoned' && (
          <>
            <div className="spc-stats">
              <div className="spc-stat"><b>{abandonedTotal}</b><span>{awaitingReviewOnly ? 'Awaiting analyst review' : STAGE_LABELS[stageFilter] || 'in the funnel'}</span></div>
              <div className="spc-stat"><b>{stageCounts.reached_checkout ?? 0}</b><span>Reached checkout, not paid</span></div>
              <div className="spc-stat"><b>{awaitingReviewCount}</b><span>Awaiting analyst review</span></div>
              <div className="spc-stat"><b style={{ color: addonsPaidCount ? '#15803D' : undefined }}>{addonsPaidCount}</b><span>Paid for add-ons</span></div>
            </div>
            <div className="spc-filters" style={{ flexWrap: 'wrap' }}>
              <input className="spc-input" placeholder="Search address, property or agency code, contact name or email, Rightmove link..." value={abandonedSearch} onChange={e => setAbandonedSearch(e.target.value)} />
              <div style={{ display: 'flex', gap: 6 }}>
                {(['', 'looked_up', 'details_submitted', 'reached_checkout', 'paid'] as const).map(s => (
                  <button
                    key={s || 'all'}
                    type="button"
                    onClick={() => setStageFilter(s)}
                    style={{
                      padding: '6px 12px', borderRadius: 999, fontSize: 12, fontWeight: 700, cursor: 'pointer',
                      border: stageFilter === s && !awaitingReviewOnly ? '1px solid #111111' : '1px solid #E5E7EB',
                      background: stageFilter === s && !awaitingReviewOnly ? '#111111' : '#fff',
                      color: stageFilter === s && !awaitingReviewOnly ? '#fff' : '#555',
                    }}
                  >
                    {s ? STAGE_LABELS[s] : 'All'}
                    {s in stageCounts || (!s && Object.keys(stageCounts).length > 0)
                      ? ` · ${s ? stageCounts[s] : Object.keys(stageCounts).reduce((sum, k) => sum + stageCounts[k], 0)}`
                      : ''}
                  </button>
                ))}
                <button
                  type="button"
                  onClick={() => setAwaitingReviewOnly(!awaitingReviewOnly)}
                  style={{
                    padding: '6px 12px', borderRadius: 999, fontSize: 12, fontWeight: 700, cursor: 'pointer',
                    border: awaitingReviewOnly ? '1px solid #A409D2' : '1px solid #E5E7EB',
                    background: awaitingReviewOnly ? '#A409D2' : '#fff',
                    color: awaitingReviewOnly ? '#fff' : '#A409D2',
                  }}
                >
                  Awaiting analyst review · {awaitingReviewCount}
                </button>
                <button
                  type="button"
                  onClick={() => setAddonsOnly(!addonsOnly)}
                  style={{
                    padding: '6px 12px', borderRadius: 999, fontSize: 12, fontWeight: 700, cursor: 'pointer',
                    border: addonsOnly ? '1px solid #15803D' : '1px solid #E5E7EB',
                    background: addonsOnly ? '#15803D' : '#fff',
                    color: addonsOnly ? '#fff' : '#15803D',
                  }}
                >
                  Add-ons paid · {addonsPaidCount}
                </button>
              </div>
              <select className="spc-select" value={sourceFilter} onChange={e => setSourceFilter(e.target.value as FunnelSource)} aria-label="Funnel">
                {Object.entries(SOURCE_LABELS).map(([value, label]) => <option key={value || 'all'} value={value}>{label}</option>)}
              </select>
              <select className="spc-select" value={audienceFilter} onChange={e => setAudienceFilter(e.target.value as '' | 'owner' | 'agent')} aria-label="Seller or agent">
                <option value="">Sellers and agents</option>
                <option value="owner">Sellers only</option>
                <option value="agent">Agents only</option>
              </select>
              <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13, color: '#555' }}>
                <input type="checkbox" checked={includeUnsubscribed} onChange={e => setIncludeUnsubscribed(e.target.checked)} />
                Include unsubscribed
              </label>
              <label style={{ display: 'flex', alignItems: 'center', gap: 6, fontSize: 13, color: '#555' }}>
                <input type="checkbox" checked={includeTests} onChange={e => setIncludeTests(e.target.checked)} />
                Show test leads
              </label>
            </div>

            {abandonedError && <p style={{ color: '#B91C1C', fontWeight: 700, fontSize: 13 }}>{abandonedError}</p>}
            {followUpNotice && <p style={{ color: '#15803D', fontWeight: 700, fontSize: 13 }}>{followUpNotice}</p>}

            {abandonedLoading ? (
              <div className="spc-loading">Loading follow-up list...</div>
            ) : abandonedItems.length === 0 ? (
              <div className="spc-empty">Nobody matches this filter yet.</div>
            ) : (
              <div style={{ overflowX: 'auto', border: '1px solid #E5E7EB', borderRadius: 10 }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                  <thead>
                    <tr style={{ background: '#F7F8F8', textAlign: 'left' }}>
                      {['Property', 'Contact', 'Price', 'Stage', 'First looked up', 'Details submitted', 'Reached checkout', 'Payment / report', 'Follow-ups sent', 'Status', ''].map(h => (
                        <th key={h} style={{ padding: '10px 12px', fontWeight: 700, color: '#555', whiteSpace: 'nowrap', borderBottom: '1px solid #E5E7EB' }}>{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {abandonedItems.map(item => (
                      <tr key={item.prospect_id} style={{ borderBottom: '1px solid #F0F0F0' }}>
                        <td style={{ padding: '10px 12px' }}>
                          <div style={{ fontWeight: 600 }}>{item.property_address}</div>
                          <div style={{ color: '#888', fontSize: 12 }}>{item.property_code}{item.postcode ? ` · ${item.postcode}` : ''}</div>
                          {item.lead_source && (
                            <>
                              <span style={{ display: 'inline-block', marginTop: 4, marginRight: 4, padding: '2px 8px', borderRadius: 999, fontSize: 11, fontWeight: 700, color: '#fff', background: adLeadColor(item.lead_source), whiteSpace: 'nowrap' }}>
                                {adLeadLabel(item.lead_source)}
                              </span>
                              {item.rightmove_url && (
                                <div style={{ fontSize: 12, marginTop: 4, maxWidth: 280, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                                  <a href={item.rightmove_url} target="_blank" rel="noreferrer" className="spc-link" title={item.rightmove_url}>{item.rightmove_url.replace(/^https?:\/\/(www\.)?/, '')}</a>
                                </div>
                              )}
                            </>
                          )}
                          {item.audience === 'agent' && (
                            <>
                              <span style={{ display: 'inline-block', marginTop: 4, padding: '2px 8px', borderRadius: 999, fontSize: 11, fontWeight: 700, background: '#F3E6FB', color: '#A409D2', whiteSpace: 'nowrap' }}>
                                Agent{item.agent_company ? ` · ${item.agent_company}` : ''}
                              </span>
                              {item.agent_code && (
                                <div style={{ color: '#555', fontSize: 12, marginTop: 4 }}>
                                  Agency code <b style={{ fontFamily: 'monospace', color: '#111' }}>{item.agent_code}</b>
                                </div>
                              )}
                            </>
                          )}
                        </td>
                        <td style={{ padding: '10px 12px' }}>
                          <div>{item.contact_name || '—'}</div>
                          {item.contact_email && <div><a href={`mailto:${item.contact_email}`} className="spc-link" style={{ fontSize: 12 }}>{item.contact_email}</a></div>}
                          {item.contact_phone && <div style={{ color: '#888', fontSize: 12 }}>{item.contact_phone}</div>}
                        </td>
                        <td style={{ padding: '10px 12px', whiteSpace: 'nowrap' }}>{money(item.asking_price)}</td>
                        <td style={{ padding: '10px 12px', whiteSpace: 'nowrap' }}>
                          <span style={{ padding: '2px 8px', borderRadius: 999, fontSize: 11, fontWeight: 700, ...STAGE_COLORS[item.status] }}>
                            {STAGE_LABELS[item.status]}
                          </span>
                          {(item.addon_orders || []).length > 0 && (
                            <div style={{ marginTop: 6 }}>
                              <span style={{ padding: '2px 8px', borderRadius: 999, fontSize: 11, fontWeight: 700, background: '#15803D', color: '#fff' }}>
                                Add-on paid
                              </span>
                            </div>
                          )}
                        </td>
                        <td style={{ padding: '10px 12px', whiteSpace: 'nowrap' }}>{fmtDate(item.code_looked_up_at)}</td>
                        <td style={{ padding: '10px 12px', whiteSpace: 'nowrap' }}>{fmtDate(item.contact_details_submitted_at)}</td>
                        <td style={{ padding: '10px 12px', whiteSpace: 'nowrap' }}>
                          {item.checkout_visited_at ? (
                            <span style={{ fontWeight: item.status === 'reached_checkout' ? 700 : 400, color: item.status === 'reached_checkout' ? '#C2410C' : undefined }}>
                              {fmtDateTime(item.checkout_visited_at)}
                            </span>
                          ) : '—'}
                        </td>
                        <td style={{ padding: '10px 12px', whiteSpace: 'nowrap' }}>
                          <div>{item.payment_status}{item.unlocked_at ? ` · ${fmtDate(item.unlocked_at)}` : ''}</div>
                          {item.test_order && (
                            <span style={{ display: 'inline-block', marginTop: 4, padding: '2px 8px', borderRadius: 999, fontSize: 11, fontWeight: 700, background: '#FEF3C7', color: '#92400E' }}>
                              {item.test_lead ? 'Test lead · not in the figures' : 'Test order · not sent to Meta'}
                            </span>
                          )}
                          <div>
                            <button type="button" onClick={() => markTestLead(item, !item.test_lead)}
                              style={{ marginTop: 4, padding: 0, border: 0, background: 'none', color: '#6B7280', fontSize: 12, textDecoration: 'underline', cursor: 'pointer' }}>
                              {item.test_lead ? 'Count it again' : 'Mark as test'}
                            </button>
                          </div>
                          {item.trustpilot_invited_at && (
                            <div style={{ color: '#00804A', fontSize: 12, fontWeight: 600, marginTop: 4 }}>
                              Trustpilot invite sent · {fmtDate(item.trustpilot_invited_at)}
                            </div>
                          )}
                          {touchText(item.came_from?.lead) && (
                            <div style={{ color: '#555', fontSize: 12, marginTop: 4, whiteSpace: 'normal', maxWidth: 260 }}>
                              <b>Lead from</b> {touchText(item.came_from?.lead)}
                            </div>
                          )}
                          {touchText(item.came_from?.purchase) && (
                            <div style={{ color: '#555', fontSize: 12, marginTop: 2, whiteSpace: 'normal', maxWidth: 260 }}>
                              <b>{item.status === 'paid' ? 'Bought from' : 'Checkout from'}</b> {touchText(item.came_from?.purchase)}
                            </div>
                          )}
                          {(item.addon_orders || []).map((order, i) => (
                            <div key={order.reference || i} style={{ marginTop: 6, padding: '6px 8px', borderRadius: 8, background: '#F0FDF4', border: '1px solid #BBF7D0', whiteSpace: 'normal', minWidth: 190 }}>
                              <div style={{ color: '#15803D', fontWeight: 700, fontSize: 12 }}>
                                Add-on paid: {order.items.join(' + ') || 'optional service'}
                              </div>
                              <div style={{ color: '#555', fontSize: 12 }}>
                                {money(order.amount)}{order.payment_method === 'promo' ? ' (promo code)' : ''}{order.paid_at ? ` · ${fmtDateTime(order.paid_at)}` : ''}
                              </div>
                              {touchText(order.came_from) && (
                                <div style={{ color: '#555', fontSize: 12 }}><b>Bought from</b> {touchText(order.came_from)}</div>
                              )}
                              <div style={{ color: order.team_emailed_at ? '#555' : '#92400E', fontSize: 12 }}>
                                {order.team_emailed_at ? `Team emailed ${fmtDateTime(order.team_emailed_at)}` : 'Team email not sent yet'}
                              </div>
                            </div>
                          ))}
                          {item.analyst_review_due_at && !item.report_released_at && (
                            <div style={{ marginTop: 4 }}>
                              <div style={{ color: '#A409D2', fontWeight: 700, fontSize: 12 }}>In analyst review · due {fmtDateTime(item.analyst_review_due_at)}</div>
                              <div style={{ display: 'flex', gap: 6, marginTop: 6 }}>
                                <button type="button" className="spc-btn spc-btn-ghost" style={{ padding: '4px 10px', fontSize: 12 }} onClick={() => openDetail(item.prospect_id)}>
                                  Review report
                                </button>
                                <button type="button" className="spc-btn spc-btn-primary" style={{ padding: '4px 10px', fontSize: 12 }} disabled={releasingId === item.prospect_id} onClick={() => releaseReport(item)}>
                                  {releasingId === item.prospect_id ? 'Releasing…' : 'Release now'}
                                </button>
                              </div>
                            </div>
                          )}
                          {item.report_released_at && (
                            <div style={{ marginTop: 4, color: '#15803D', fontSize: 12, fontWeight: 700 }}>
                              Report released {fmtDateTime(item.report_released_at)}
                              <div style={{ color: item.report_ready_emailed_at ? '#555' : '#92400E', fontWeight: 400 }}>
                                {item.report_ready_emailed_at ? `Emailed ${fmtDateTime(item.report_ready_emailed_at)}` : 'Email not sent yet (retrying)'}
                              </div>
                            </div>
                          )}
                        </td>
                        <td style={{ padding: '10px 12px', whiteSpace: 'nowrap' }}>
                          {item.abandonment_emails_sent} email{item.abandonment_emails_sent === 1 ? '' : 's'}
                          {item.abandonment_sms_sent > 0 && `, ${item.abandonment_sms_sent} SMS`}
                          {item.sms_stopped_at && (
                            <div style={{ color: '#B45309', fontSize: 12, fontWeight: 600, marginTop: 4 }} title={`Stopped ${new Date(item.sms_stopped_at).toLocaleString('en-GB')}`}>
                              Texts stopped: {item.sms_stopped_reason || 'number can\'t receive texts'}
                            </div>
                          )}
                        </td>
                        <td style={{ padding: '10px 12px', whiteSpace: 'nowrap' }}>
                          {item.unsubscribed_at && item.sms_unsubscribed_at ? <span style={{ color: '#B91C1C', fontWeight: 700 }}>Unsubscribed (both)</span>
                            : item.unsubscribed_at ? <span style={{ color: '#B91C1C', fontWeight: 700 }}>Unsubscribed (email)</span>
                            : item.sms_unsubscribed_at ? <span style={{ color: '#B91C1C', fontWeight: 700 }}>Unsubscribed (SMS)</span>
                            : item.treated_at ? <span style={{ color: '#15803D', fontWeight: 700 }}>Treated</span>
                            : <span style={{ color: '#92400E', fontWeight: 700 }}>Open</span>}
                        </td>
                        <td style={{ padding: '10px 12px', whiteSpace: 'nowrap' }}>
                          <button type="button" className="spc-btn spc-btn-danger-ghost" onClick={() => openDelete(item)} aria-label={`Delete ${item.property_address || item.property_code}`}>
                            Delete
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <Pager page={abandonedPage} pageSize={PAGE_SIZE} total={abandonedTotal} onChange={setAbandonedPage} />
          </>
        )}

        {tab === 'agents' && (
          <>
            <div className="spc-stats">
              <div className="spc-stat"><b>{agentTotal}</b><span>Agencies with 2+ stale listings</span></div>
              <div className="spc-stat"><b>{newAgentLetters}</b><span>Letters not yet downloaded</span></div>
              <div className="spc-stat"><b>{agentItems.filter(a => a.code_looked_up_at).length}</b><span>Agencies that visited</span></div>
            </div>
            <div className="spc-filters">
              <input className="spc-input" placeholder="Search company, brand or agency code..." value={agentSearch} onChange={e => setAgentSearch(e.target.value)} />
            </div>
            {agentsNotice && <p style={{ color: '#15803D', fontWeight: 700, fontSize: 13 }}>{agentsNotice}</p>}
            {agentsError && <p style={{ color: '#B91C1C', fontWeight: 700, fontSize: 13 }}>{agentsError}</p>}
            {agentsLoading ? (
              <div className="spc-loading">Loading agencies...</div>
            ) : agentItems.length === 0 ? (
              <div className="spc-empty">No agencies yet. Agent details are being filled in for existing prospects in the background; press "Rebuild agency list" to check again.</div>
            ) : (
              <div style={{ overflowX: 'auto', border: '1px solid #E5E7EB', borderRadius: 10 }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                  <thead>
                    <tr style={{ background: '#F7F8F8', textAlign: 'left' }}>
                      {['Agency', 'Code', 'Letter goes to', 'Stale listings', 'Letter downloaded', 'Visited', 'Contact', 'Opened / unlocked', 'Letter'].map(h => (
                        <th key={h} style={{ padding: '10px 12px', fontWeight: 700, color: '#555', whiteSpace: 'nowrap', borderBottom: '1px solid #E5E7EB' }}>{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {agentItems.map(agent => (
                      <tr key={agent.account_id} style={{ borderBottom: '1px solid #F0F0F0' }}>
                        <td style={{ padding: '10px 12px' }}>
                          <div style={{ fontWeight: 600 }}>{agent.brand || agent.company_name}</div>
                          <div style={{ color: '#888', fontSize: 12 }}>{agent.company_name}</div>
                        </td>
                        <td style={{ padding: '10px 12px', fontWeight: 700, fontFamily: 'monospace' }}>{agent.agent_code}</td>
                        <td style={{ padding: '10px 12px', maxWidth: 280 }}>
                          <div>{agent.letter_branch_name || '—'}</div>
                          <div style={{ color: '#888', fontSize: 12 }}>{agent.letter_address || ''}</div>
                        </td>
                        <td style={{ padding: '10px 12px', fontWeight: 700 }}>{agent.listing_count}</td>
                        <td style={{ padding: '10px 12px', whiteSpace: 'nowrap' }}>{agent.letter_first_downloaded_at ? fmtDate(agent.letter_first_downloaded_at) : <span style={{ color: '#92400E', fontWeight: 700 }}>Not yet</span>}</td>
                        <td style={{ padding: '10px 12px', whiteSpace: 'nowrap' }}>{fmtDate(agent.code_looked_up_at)}</td>
                        <td style={{ padding: '10px 12px', maxWidth: 240 }}>
                          {agent.contact_email ? (
                            <>
                              <div style={{ fontWeight: 600 }}>{agent.contact_name || '—'}</div>
                              <div style={{ color: '#888', fontSize: 12 }}>{agent.contact_email}</div>
                              <div style={{ color: '#888', fontSize: 12 }}>{agent.contact_phone || ''}</div>
                              {agent.unsubscribed && <div style={{ color: '#92400E', fontSize: 12, fontWeight: 700 }}>Unsubscribed</div>}
                            </>
                          ) : '—'}
                        </td>
                        <td style={{ padding: '10px 12px', whiteSpace: 'nowrap' }}>{agent.properties_opened} / {agent.properties_unlocked}</td>
                        <td style={{ padding: '10px 12px', whiteSpace: 'nowrap' }}>
                          <a
                            className="spc-link"
                            href={`${API_BASE}/stale-listings/prospects-console/agents/${agent.account_id}/letter.pdf?v=${Date.now()}`}
                            target="_blank"
                            rel="noreferrer"
                            onClick={() => window.setTimeout(loadAgents, 3000)}
                          >
                            Download
                          </a>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}

        {tab === 'letters' && (
          <>
            <div className="spc-stats">
              <div className="spc-stat"><b>{selectedLetterIds.size}</b><span>Selected</span></div>
              <div className="spc-stat"><b>{total}</b><span>{treatedFilter === 'all' ? 'total' : treatedFilter}</span></div>
            </div>

            <div className="spc-filters">
              <select className="spc-select" value={cityFilter} onChange={e => setCityFilter(e.target.value)}>
                <option value="">All locations</option>
                {cities.map(c => <option key={c} value={c}>{c}</option>)}
              </select>
              <select className="spc-select" value={treatedFilter} onChange={e => setTreatedFilter(e.target.value as 'all' | 'treated' | 'untreated')}>
                <option value="untreated">Not treated</option>
                <option value="treated">Treated</option>
                <option value="all">All</option>
              </select>
              <select className="spc-select" value={houseNumberFilter} onChange={e => setHouseNumberFilter(e.target.value as 'all' | 'has' | 'no')}>
                <option value="all">Any address</option>
                <option value="has">Has house number</option>
                <option value="no">No house number</option>
              </select>
              <input className="spc-input" placeholder={isUS ? 'Search address, ZIP or property code...' : 'Search address, postcode or property code...'} value={search} onChange={e => setSearch(e.target.value)} />
              <button
                className="spc-btn spc-btn-ghost"
                onClick={() => setShowCodesFilter(v => !v)}
                style={codesFilter ? { borderColor: '#111111', fontWeight: 700 } : undefined}
              >
                {codesFilter
                  ? `Filtered to ${new Set(codesFilter.split(/[\s,]+/).filter(Boolean)).size} codes`
                  : 'Filter by code list'}
              </button>
            </div>

            {showCodesFilter && (
              <div style={{ margin: '0 0 18px', padding: 12, borderRadius: 10, border: '1px solid #E5E7EB', background: '#F7F8F8' }}>
                <p style={{ margin: '0 0 8px', fontSize: 12.5, color: '#556274' }}>
                  Paste property codes — any mix of commas, spaces or one-per-line works (e.g. straight
                  from a spreadsheet column). Combines with the filters above.
                </p>
                <textarea
                  className="spc-input"
                  style={{ width: '100%', minHeight: 90, fontFamily: 'monospace', fontSize: 12.5, resize: 'vertical', boxSizing: 'border-box' }}
                  placeholder={'1061\n1380\n0872\n...'}
                  value={codesFilterDraft}
                  onChange={e => setCodesFilterDraft(e.target.value)}
                />
                <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 8 }}>
                  <button className="spc-btn spc-btn-primary" onClick={applyCodesFilter} disabled={!codesFilterDraft.trim()}>
                    Apply ({new Set(codesFilterDraft.split(/[\s,]+/).filter(Boolean)).size} codes)
                  </button>
                  {codesFilter && (
                    <button className="spc-btn spc-btn-ghost" onClick={clearCodesFilter}>Clear filter</button>
                  )}
                </div>
              </div>
            )}

            {(lettersZipError || lettersRun) && (
              <div
                style={{
                  margin: '0 0 18px', padding: '12px 16px', borderRadius: 10,
                  background: lettersZipError ? '#FEF2F2' : lettersRun?.letters_zip_status === 'ready' ? '#F0FDF4' : lettersRun?.letters_zip_status === 'failed' ? '#FEF2F2' : '#FFFBEB',
                  border: `1px solid ${lettersZipError || lettersRun?.letters_zip_status === 'failed' ? '#FCA5A5' : lettersRun?.letters_zip_status === 'ready' ? '#86EFAC' : '#FDE68A'}`,
                  fontSize: 13, display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap',
                }}
              >
                {lettersZipError ? (
                  <span style={{ color: '#B91C1C', fontWeight: 700 }}>{lettersZipError}</span>
                ) : lettersRun ? (
                  <>
                    <span style={{ fontWeight: 700 }}>
                      {(lettersRun.letters_zip_status === 'queued' || lettersRun.letters_zip_status === 'building') &&
                        `Building letters ZIP… ${lettersRun.letters_zip_done ?? 0}/${lettersRun.letters_zip_total ?? 0}`}
                      {lettersRun.letters_zip_status === 'ready' && 'Letters ZIP is ready.'}
                      {lettersRun.letters_zip_status === 'failed' && `Letters ZIP failed to build${lettersRun.letters_zip_error ? `: ${lettersRun.letters_zip_error}` : ''}.`}
                    </span>
                    {lettersRun.letters_zip_status === 'ready' && (
                      <a
                        className="spc-btn spc-btn-primary"
                        style={{ marginLeft: 'auto', textDecoration: 'none', display: 'inline-block' }}
                        href={api.staleProspectsConsoleLettersZipDownloadUrl(lettersRun.run_id)}
                      >
                        Download ZIP
                      </a>
                    )}
                    {lettersRun.letters_zip_status === 'ready' && lettersRun.letters_pdf_filename && (
                      <a
                        className="spc-btn spc-btn-ghost"
                        style={{ textDecoration: 'none', display: 'inline-block' }}
                        href={api.staleProspectsConsoleLettersPdfDownloadUrl(lettersRun.run_id)}
                      >
                        Download merged PDF
                      </a>
                    )}
                    {(lettersRun.letters_zip_status === 'ready' || lettersRun.letters_zip_status === 'failed') && (
                      <button
                        className="spc-btn spc-btn-ghost"
                        style={lettersRun.letters_zip_status === 'failed' ? { marginLeft: 'auto' } : undefined}
                        onClick={() => setLettersRun(null)}
                      >
                        Dismiss
                      </button>
                    )}
                  </>
                ) : null}
              </div>
            )}

            {listError && <p style={{ color: '#B91C1C', fontWeight: 700, fontSize: 13 }}>{listError}</p>}

            {loading ? (
              <div className="spc-loading">Loading prospects...</div>
            ) : items.length === 0 ? (
              <div className="spc-empty">No prospects match these filters.</div>
            ) : (
              <div style={{ overflowX: 'auto', border: '1px solid #E5E7EB', borderRadius: 10 }}>
                <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
                  <thead>
                    <tr style={{ background: '#F7F8F8', textAlign: 'left' }}>
                      <th style={{ padding: '10px 12px', borderBottom: '1px solid #E5E7EB', width: 32 }}>
                        <input type="checkbox" checked={allOnPageSelected} onChange={toggleSelectAllOnPage} aria-label="Select all on this page" />
                      </th>
                      {['Property', 'Price', 'Status'].map(h => (
                        <th key={h} style={{ padding: '10px 12px', fontWeight: 700, color: '#555', whiteSpace: 'nowrap', borderBottom: '1px solid #E5E7EB' }}>{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {items.map(item => (
                      <tr key={item.prospect_id} style={{ borderBottom: '1px solid #F0F0F0' }}>
                        <td style={{ padding: '10px 12px' }}>
                          <input
                            type="checkbox"
                            checked={selectedLetterIds.has(item.prospect_id)}
                            onChange={() => toggleLetterSelected(item.prospect_id)}
                          />
                        </td>
                        <td style={{ padding: '10px 12px' }}>
                          <div style={{ fontWeight: 600 }}>{item.property_address}</div>
                          <div style={{ color: '#888', fontSize: 12 }}>{item.property_code}{item.postcode ? ` · ${item.postcode}` : ''}</div>
                        </td>
                        <td style={{ padding: '10px 12px', whiteSpace: 'nowrap' }}>{money(item.asking_price)}</td>
                        <td style={{ padding: '10px 12px', whiteSpace: 'nowrap' }}>
                          <span className="spc-status-pill">{STATUS_LABELS[item.processing_status] || item.processing_status}</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <Pager page={page} pageSize={PAGE_SIZE} total={total} onChange={setPage} />
          </>
        )}
      </div>

      {selectedId && (
        <div className="spc-overlay" onClick={closeDetail}>
          <div className="spc-modal" onClick={e => e.stopPropagation()}>
            <button className="spc-close" onClick={closeDetail} aria-label="Close">✕</button>
            {detailLoading || !detail || !editForm ? (
              <div className="spc-loading">{saveMsg || 'Loading...'}</div>
            ) : (
              <>
                {addressEditing ? (
                  <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap', marginBottom: 4 }}>
                    <input
                      className="spc-input"
                      style={{ flex: '1 1 320px', fontSize: 18, fontWeight: 700 }}
                      value={addressDraft}
                      onChange={e => setAddressDraft(e.target.value)}
                      disabled={addressSaving}
                      autoFocus
                    />
                    <button className="spc-btn" style={{ padding: '6px 14px', fontSize: 12.5 }} onClick={saveAddress} disabled={addressSaving}>
                      {addressSaving ? 'Saving...' : 'Save'}
                    </button>
                    <button className="spc-btn spc-btn-ghost" style={{ padding: '6px 14px', fontSize: 12.5 }} onClick={cancelEditingAddress} disabled={addressSaving}>
                      Cancel
                    </button>
                  </div>
                ) : (
                  <h2 style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                    {detail.property_address}
                    <button
                      className="spc-btn spc-btn-ghost"
                      style={{ padding: '3px 10px', fontSize: 11.5, fontWeight: 700 }}
                      onClick={startEditingAddress}
                      title="Edit this address — updates the letter, report, and everywhere else it's shown"
                    >
                      Edit
                    </button>
                  </h2>
                )}
                {addressSaveMsg && (
                  <p style={{ fontSize: 12, fontWeight: 700, margin: '0 0 6px', color: addressSaveMsg.startsWith('Saved') ? '#16A34A' : '#DC2626' }}>
                    {addressSaveMsg}
                  </p>
                )}
                <p className="sub">{detail.postcode || (isUS ? 'No ZIP' : 'No postcode')} · {detail.city || 'Unknown location'} · {money(detail.asking_price)} · {detail.listing_duration_days ?? '?'} days on market</p>
                <p className="sub">
                  {detail.code_looked_up_at
                    ? `Owner first entered their code ${new Date(detail.code_looked_up_at).toLocaleString(isUS ? 'en-US' : 'en-GB', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })}`
                    : 'Owner hasn’t entered their code yet'}
                </p>
                <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', marginBottom: 8 }}>
                  <a className="spc-link" href={detail.rightmove_url} target="_blank" rel="noreferrer">View on {sourceName} →</a>
                  {detail.letter_pdf_path && (
                    // Cache-bust with a fresh value on every render of a new
                    // `detail` (i.e. after a save/regenerate) — without it,
                    // this being the exact same URL as before let the browser
                    // (target="_blank" tab-reuse especially) show the
                    // pre-edit PDF instead of re-fetching, even with the
                    // server's own no-store header.
                    <a className="spc-link" href={`${API_BASE}/stale-listings/prospects-console/prospects/${detail.prospect_id}/letter.pdf?v=${Date.now()}`} target="_blank" rel="noreferrer">
                      Download letter PDF →
                    </a>
                  )}
                  <button className="spc-btn spc-btn-ghost" style={{ padding: '6px 12px', fontSize: 12.5 }} onClick={() => toggleTreated(detail.prospect_id, !detail.treated_at)}>
                    {detail.treated_at ? 'Marked treated — undo' : 'Mark as treated'}
                  </button>
                </div>
                {detail.is_edited && <p style={{ fontSize: 12, color: '#7C3AED', fontWeight: 700, margin: '0 0 10px' }}>This report has been edited from the original AI output.</p>}

                <div className="spc-tabs">
                  <button className={viewMode === 'preview' ? 'active' : ''} onClick={() => setViewMode('preview')}>Preview full report</button>
                  <button className={viewMode === 'edit' ? 'active' : ''} onClick={() => setViewMode('edit')}>Edit report</button>
                </div>

                {viewMode === 'preview' ? (
                  <>
                    <div style={{ margin: '4px 0 14px' }}>
                      {/* A real ReportLab-built PDF from the server, not window.print()
                          on this preview — printing the on-screen modal was producing
                          pages of near-blank browser-paginated output with Chrome's own
                          date/URL/page-number chrome stamped on it, since this page was
                          never laid out for paper. Cache-busted the same way the letter
                          download link below already is, for the same reason (an admin
                          edit that just regenerated the PDF must not be shadowed by the
                          browser reusing a cached response for this same URL). */}
                      <a
                        className="spc-btn spc-btn-ghost"
                        style={{ textDecoration: 'none', display: 'inline-block' }}
                        href={`${API_BASE}/stale-listings/prospects-console/prospects/${detail.prospect_id}/full-report.pdf?v=${Date.now()}`}
                        target="_blank"
                        rel="noreferrer"
                      >
                        ⬇ Download full report as PDF
                      </a>
                    </div>
                    <div id="spc-print-target">
                      <div className="spc-preview-head">
                        {detail.image_url && <img src={detail.image_url} alt="" />}
                        <div>
                          <h3>{detail.property_address}</h3>
                          <p>{detail.postcode} · {detail.city} · {money(detail.asking_price)} · {detail.bedrooms ?? '?'} bed {detail.property_type || ''} · {detail.listing_duration_days ?? '?'} days on market</p>
                        </div>
                        <div className="spc-preview-score">
                          <b>{editForm.overall_score}</b><span>/ 100</span>
                        </div>
                      </div>

                      <div className="spc-preview-section">
                        <h4>Executive summary</h4>
                        <p>{editForm.executive_summary || '—'}</p>
                      </div>

                      <div className="spc-preview-section">
                        <h4>Scores</h4>
                        <div className="spc-preview-scores">
                          {(Object.keys(editForm.scores) as (keyof ReportEdit['scores'])[]).map(key => (
                            <div key={key} className="spc-preview-score-bar">
                              <span>{key}</span>
                              <div className="track"><div className="fill" style={{ width: `${editForm.scores[key]}%` }} /></div>
                              <b>{editForm.scores[key]}</b>
                            </div>
                          ))}
                        </div>
                      </div>

                      <div className="spc-preview-section">
                        <h4>Key findings</h4>
                        {editForm.key_findings.length === 0 && <p className="spc-preview-empty">No findings.</p>}
                        {editForm.key_findings.map((f, i) => (
                          <div className="spc-preview-card" key={i}>
                            <b>{i + 1}. {f.title || 'Untitled finding'}</b>
                            <p>{f.description}</p>
                          </div>
                        ))}
                      </div>

                      <div className="spc-preview-section">
                        <h4>Action plan</h4>
                        {editForm.action_plan.length === 0 && <p className="spc-preview-empty">No actions.</p>}
                        {editForm.action_plan.map((a, i) => (
                          <div className="spc-preview-card" key={i}>
                            <b>{i + 1}. <span className={`spc-priority-tag p-${a.priority.toLowerCase()}`}>{a.priority}</span> {a.title || 'Untitled action'}</b>
                            <p>{a.description}</p>
                          </div>
                        ))}
                      </div>

                      <div className="spc-preview-section">
                        <h4>Pricing recommendation</h4>
                        <p><b>{editForm.pricing_recommendation || '—'}</b></p>
                        <p>{editForm.pricing_recommendation_detail}</p>
                      </div>

                      {editForm.comparable_sales.length > 0 && (
                        <div className="spc-preview-section">
                          <h4>Comparable sales</h4>
                          <table className="spc-preview-table">
                            <thead><tr><th>Address</th><th>Type</th><th>Beds</th><th>Sold / asking</th></tr></thead>
                            <tbody>
                              {editForm.comparable_sales.map((c, i) => (
                                <tr key={i}><td>{c.address}</td><td>{c.property_type}</td><td>{c.beds}</td><td>{c.sold_asking}</td></tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                    <div className="spc-save-bar">
                      <button className="spc-btn spc-btn-ghost" onClick={closeDetail}>Close</button>
                    </div>
                  </>
                ) : (
                  <>
                    <div className="spc-field">
                      <label>Executive summary</label>
                      <textarea value={editForm.executive_summary} onChange={e => setEditForm({ ...editForm, executive_summary: e.target.value })} />
                    </div>

                    <div className="spc-section-title">Scores</div>
                    <div className="spc-scores-grid">
                      <div className="spc-field spc-score-field"><label>Overall</label><input type="number" min={0} max={100} value={editForm.overall_score} onChange={e => setEditForm({ ...editForm, overall_score: Number(e.target.value) })} /></div>
                      {(Object.keys(editForm.scores) as (keyof ReportEdit['scores'])[]).map(key => (
                        <div className="spc-field spc-score-field" key={key}><label>{key}</label><input type="number" min={0} max={100} value={editForm.scores[key]} onChange={e => setEditForm({ ...editForm, scores: { ...editForm.scores, [key]: Number(e.target.value) } })} /></div>
                      ))}
                    </div>

                    <div className="spc-section-title">Key findings ({editForm.key_findings.length})</div>
                    {editForm.key_findings.map((f, i) => (
                      <div className="spc-repeat-item" key={i}>
                        <div className="spc-repeat-item-head"><b>Finding {i + 1}</b><button className="spc-remove" onClick={() => setEditForm({ ...editForm, key_findings: editForm.key_findings.filter((_, idx) => idx !== i) })}>Remove</button></div>
                        <div className="spc-field"><label>Title</label><input value={f.title} onChange={e => { const next = [...editForm.key_findings]; next[i] = { ...f, title: e.target.value }; setEditForm({ ...editForm, key_findings: next }); }} /></div>
                        <div className="spc-field"><label>Description</label><textarea value={f.description} onChange={e => { const next = [...editForm.key_findings]; next[i] = { ...f, description: e.target.value }; setEditForm({ ...editForm, key_findings: next }); }} /></div>
                      </div>
                    ))}
                    <button className="spc-add" onClick={() => setEditForm({ ...editForm, key_findings: [...editForm.key_findings, { title: '', description: '', type: 'issue' }] })}>+ Add finding</button>

                    <div className="spc-section-title">Action plan ({editForm.action_plan.length})</div>
                    {editForm.action_plan.map((a, i) => (
                      <div className="spc-repeat-item" key={i}>
                        <div className="spc-repeat-item-head"><b>Action {i + 1}</b><button className="spc-remove" onClick={() => setEditForm({ ...editForm, action_plan: editForm.action_plan.filter((_, idx) => idx !== i) })}>Remove</button></div>
                        <div className="spc-row2">
                          <div className="spc-field"><label>Priority</label>
                            <select value={a.priority} onChange={e => { const next = [...editForm.action_plan]; next[i] = { ...a, priority: e.target.value }; setEditForm({ ...editForm, action_plan: next }); }}>
                              <option>URGENT</option><option>HIGH</option><option>MEDIUM</option>
                            </select>
                          </div>
                          <div className="spc-field"><label>Title</label><input value={a.title} onChange={e => { const next = [...editForm.action_plan]; next[i] = { ...a, title: e.target.value }; setEditForm({ ...editForm, action_plan: next }); }} /></div>
                        </div>
                        <div className="spc-field"><label>Description</label><textarea value={a.description} onChange={e => { const next = [...editForm.action_plan]; next[i] = { ...a, description: e.target.value }; setEditForm({ ...editForm, action_plan: next }); }} /></div>
                      </div>
                    ))}
                    <button className="spc-add" onClick={() => setEditForm({ ...editForm, action_plan: [...editForm.action_plan, { priority: 'MEDIUM', title: '', description: '', bullets: [] }] })}>+ Add action</button>

                    <div className="spc-section-title">Pricing</div>
                    <div className="spc-field"><label>Recommendation (headline)</label><input value={editForm.pricing_recommendation} onChange={e => setEditForm({ ...editForm, pricing_recommendation: e.target.value })} /></div>
                    <div className="spc-field"><label>Recommendation (detail)</label><textarea value={editForm.pricing_recommendation_detail} onChange={e => setEditForm({ ...editForm, pricing_recommendation_detail: e.target.value })} /></div>

                    <div className="spc-section-title">Comparable sales ({editForm.comparable_sales.length})</div>
                    {editForm.comparable_sales.map((c, i) => (
                      <div className="spc-repeat-item" key={i}>
                        <div className="spc-repeat-item-head"><b>Comparable {i + 1}</b><button className="spc-remove" onClick={() => setEditForm({ ...editForm, comparable_sales: editForm.comparable_sales.filter((_, idx) => idx !== i) })}>Remove</button></div>
                        <div className="spc-row2">
                          <div className="spc-field"><label>Address</label><input value={c.address} onChange={e => { const next = [...editForm.comparable_sales]; next[i] = { ...c, address: e.target.value }; setEditForm({ ...editForm, comparable_sales: next }); }} /></div>
                          <div className="spc-field"><label>Sold / asking</label><input value={c.sold_asking} onChange={e => { const next = [...editForm.comparable_sales]; next[i] = { ...c, sold_asking: e.target.value }; setEditForm({ ...editForm, comparable_sales: next }); }} /></div>
                        </div>
                      </div>
                    ))}
                    <button className="spc-add" onClick={() => setEditForm({ ...editForm, comparable_sales: [...editForm.comparable_sales, { address: '', beds: '', property_type: '', sold_asking: '' }] })}>+ Add comparable</button>

                    <div className="spc-save-bar">
                      {saveMsg && <span className="spc-save-msg">{saveMsg}</span>}
                      <button className="spc-btn spc-btn-ghost" onClick={closeDetail}>Close</button>
                      <button className="spc-btn spc-btn-primary" disabled={saving} onClick={saveEdit}>{saving ? 'Saving...' : 'Save & regenerate letter'}</button>
                    </div>
                  </>
                )}
              </>
            )}
          </div>
        </div>
      )}

      {deleteTarget && (
        <div className="spc-overlay" onClick={closeDelete}>
          <div className="spc-modal spc-modal-sm" role="dialog" aria-modal="true" aria-labelledby="spc-delete-title" onClick={e => e.stopPropagation()}>
            <button className="spc-close" onClick={closeDelete} aria-label="Close">✕</button>
            <h2 id="spc-delete-title">Delete this prospect?</h2>
            <p className="sub">
              This permanently deletes <b>{deleteTarget.property_address || 'this property'}</b> ({deleteTarget.property_code}
              {deleteTarget.agent_code ? ` · agency code ${deleteTarget.agent_code}` : ''}) with its report, letter and follow-up history. It can&apos;t be undone.
              {deleteTarget.audience !== 'agent' && ' Agency copies of this property are kept; delete those separately.'}
            </p>
            <form onSubmit={e => { e.preventDefault(); void confirmDelete(); }}>
              <div className="spc-field">
                <label htmlFor="spc-delete-code">Delete code</label>
                <input
                  id="spc-delete-code"
                  type="password"
                  inputMode="numeric"
                  autoComplete="off"
                  autoFocus
                  value={deleteCode}
                  onChange={e => { setDeleteCode(e.target.value); setDeleteError(''); }}
                />
              </div>
              {deleteError && <p style={{ color: '#B91C1C', fontWeight: 700, fontSize: 13 }}>{deleteError}</p>}
              <div style={{ display: 'flex', gap: 10, marginTop: 8 }}>
                <button type="button" className="spc-btn spc-btn-ghost" onClick={closeDelete} disabled={deleting}>Cancel</button>
                <button type="submit" className="spc-btn spc-btn-danger" disabled={deleting || !deleteCode.trim()}>{deleting ? 'Deleting…' : 'Delete prospect'}</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {showScan && (
        <div className="spc-overlay" onClick={() => setShowScan(false)}>
          <div className="spc-modal spc-modal-sm" onClick={e => e.stopPropagation()}>
            <button className="spc-close" onClick={() => setShowScan(false)} aria-label="Close">✕</button>
            <h2>Scan Zillow</h2>
            <p className="sub">
              Finds single-family homes listed {scanConfig?.min_days_on_market ?? 180}+ days on Zillow at ${(scanConfig?.min_price ?? 500000).toLocaleString('en-US')}+ and turns each into a report and letter. Each scan spends proxy credits, so only one runs at a time.
            </p>
            {scanConfig && !scanConfig.proxy_configured && (
              <p style={{ color: '#B91C1C', fontWeight: 700, fontSize: 13 }}>
                ZILLOW_SCRAPER_PROXY_URL isn't set on the backend yet — Zillow blocks direct requests, so the scan can't start until a residential proxy URL is added in Railway.
              </p>
            )}
            <div className="spc-field">
              <label>Markets (one per line — leave blank for the built-in metro list)</label>
              <textarea
                value={scanLocations}
                onChange={e => setScanLocations(e.target.value)}
                placeholder={'Austin, TX\nDallas, TX\nboise-id'}
                rows={4}
              />
              {scanConfig && <p style={{ fontSize: 12, color: '#8A8F98', margin: '6px 0 0' }}>Built-in: {scanConfig.regions.slice(0, 8).join(' · ')} … ({scanConfig.regions.length} total). Any other market works as a Zillow slug like "boise-id".</p>}
            </div>
            <div className="spc-field">
              <label>Max new prospects this run</label>
              <input type="number" min={1} max={100} value={scanMax} onChange={e => setScanMax(Math.max(1, Math.min(100, Number(e.target.value) || 1)))} />
            </div>
            {scanError && <p style={{ color: '#B91C1C', fontWeight: 700, fontSize: 13 }}>{scanError}</p>}
            <div style={{ display: 'flex', gap: 10, marginTop: 8 }}>
              <button className="spc-btn spc-btn-ghost" onClick={() => setShowScan(false)}>Cancel</button>
              <button className="spc-btn spc-btn-primary" disabled={scanStarting} onClick={startScan}>{scanStarting ? 'Starting…' : 'Start scan'}</button>
            </div>
          </div>
        </div>
      )}

      {showManual && (
        <div className="spc-overlay" onClick={closeManual}>
          <div className="spc-modal spc-modal-sm" onClick={e => e.stopPropagation()}>
            <button className="spc-close" onClick={closeManual} aria-label="Close">✕</button>
            <h2>Add a prospect manually</h2>
            <p className="sub">For a listing that meets every criterion except having a clean, scrapeable address — type the real address in and it's used exactly as entered on the report and letter. Price, days on market and property type are read from the listing itself.</p>

            {manualSuccess ? (
              <div style={{ background: '#ECFDF5', border: '1px solid #A7F3D0', borderRadius: 12, padding: 16 }}>
                <p style={{ margin: '0 0 8px', fontWeight: 800, color: '#047857' }}>Created — property code {manualSuccess.property_code}</p>
                <a className="spc-link" href={manualSuccess.preview_url} target="_blank" rel="noreferrer">Open QR landing page →</a>
                <p style={{ fontSize: 12, color: '#8A8F98', margin: '8px 0 0' }}>That's the same page a scanned letter opens — it walks through confirm/payment like a real recipient would. Use "Preview full report" on the property card for the report/letter content itself.</p>
                <div style={{ marginTop: 16, display: 'flex', gap: 10 }}>
                  <button className="spc-btn spc-btn-ghost" onClick={() => setManualSuccess(null)}>Add another</button>
                  <button className="spc-btn spc-btn-primary" onClick={closeManual}>Done</button>
                </div>
              </div>
            ) : (
              <>
                <div className="spc-field"><label>{sourceName} URL</label><input value={manualForm.rightmove_url} onChange={e => setManualForm({ ...manualForm, rightmove_url: e.target.value })} placeholder={isUS ? 'https://www.zillow.com/homedetails/.../12345678_zpid/' : 'https://www.rightmove.co.uk/properties/...'} /></div>
                <div className="spc-field">
                  <label>Full address</label>
                  <textarea
                    value={manualForm.address}
                    onChange={e => setManualForm({ ...manualForm, address: e.target.value })}
                    placeholder={isUS ? '3618 S 2nd St, Austin, TX 78704' : '14 Church Lane, Manchester, M20 3AB'}
                    rows={3}
                  />
                </div>
                {manualError && <p style={{ color: '#B91C1C', fontWeight: 700, fontSize: 13 }}>{manualError}</p>}
                <div style={{ display: 'flex', gap: 10, marginTop: 8 }}>
                  <button className="spc-btn spc-btn-ghost" onClick={closeManual}>Cancel</button>
                  <button className="spc-btn spc-btn-primary" disabled={manualSubmitting} onClick={submitManual}>{manualSubmitting ? 'Generating report & letter...' : 'Generate report & letter'}</button>
                </div>
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
