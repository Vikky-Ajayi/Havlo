import { useCallback, useEffect, useState, type CSSProperties, type FormEvent } from 'react';
import { API_BASE } from '../lib/api';
import { useAuth } from '../context/AuthContext';

// Promo codes for estate agencies (app/services/agency_promo.py, Dec 2026).
// Each code carries the agency's name (FINE & COUNTRY -> FINE001) and unlocks
// a set number of full reports free at checkout. Admin sign-in only.

type PromoCode = {
  id: string; code: string; agency_name: string; max_uses: number; used_count: number; remaining: number;
  active: boolean; created_at: string | null; last_used_at: string | null;
};

const card: CSSProperties = { background: '#fff', border: '1px solid #E5E7EB', borderRadius: 12, padding: '16px 18px' };
const th: CSSProperties = { padding: '8px 10px', fontWeight: 700, color: '#555', textAlign: 'left', borderBottom: '1px solid #E5E7EB', whiteSpace: 'nowrap', fontSize: 12 };
const td: CSSProperties = { padding: '8px 10px', borderBottom: '1px solid #F0F0F0', fontSize: 13, verticalAlign: 'middle' };
const input: CSSProperties = { padding: '9px 11px', border: '1px solid #D1D5DB', borderRadius: 8, fontSize: 14, fontFamily: 'inherit' };
const btn: CSSProperties = { padding: '9px 16px', border: 'none', borderRadius: 8, background: '#111', color: '#fff', fontWeight: 700, fontSize: 14, cursor: 'pointer' };
const ghost: CSSProperties = { padding: '5px 10px', border: '1px solid #D1D5DB', borderRadius: 7, background: '#fff', fontSize: 12, fontWeight: 600, cursor: 'pointer' };
const date = (v: string | null) => (v ? new Date(v).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : '—');

async function call<T>(token: string, path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}/stale-listings/prospects-console/promo-codes${path}`, {
    ...init,
    headers: { Authorization: `Bearer ${token}`, ...(init?.body ? { 'Content-Type': 'application/json' } : {}) },
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try { const d = (await res.json()).detail; if (typeof d === 'string') detail = d; } catch { /* not JSON */ }
    throw new Error(detail);
  }
  return res.json();
}

export const PromoCodesPanel = () => {
  const { token } = useAuth();
  const [codes, setCodes] = useState<PromoCode[]>([]);
  const [error, setError] = useState('');
  const [agency, setAgency] = useState('');
  const [code, setCode] = useState('');
  const [codeEdited, setCodeEdited] = useState(false);
  const [uses, setUses] = useState('10');
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState('');

  const load = useCallback(async () => {
    if (!token) return;
    try { setCodes((await call<{ codes: PromoCode[] }>(token, '')).codes); setError(''); }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not load the promo codes.'); }
  }, [token]);
  useEffect(() => { void load(); }, [load]);

  // The suggested code follows the agency name until it's typed over.
  useEffect(() => {
    if (!token || codeEdited) return undefined;
    if (!agency.trim()) { setCode(''); return undefined; }
    const t = window.setTimeout(async () => {
      try { setCode((await call<{ code: string }>(token, `/suggest?agency_name=${encodeURIComponent(agency.trim())}`)).code); }
      catch { /* typed over or offline: leave the box as it is */ }
    }, 300);
    return () => window.clearTimeout(t);
  }, [agency, token, codeEdited]);

  if (!token) return <p style={{ color: '#92400E' }}>Sign in to heyhavlo.com with your admin account to manage promo codes.</p>;

  const create = async (e: FormEvent) => {
    e.preventDefault();
    setSaving(true); setError(''); setNotice('');
    try {
      const made = await call<PromoCode>(token, '', {
        method: 'POST', body: JSON.stringify({ agency_name: agency.trim(), max_uses: Number(uses), code: code.trim() || undefined }),
      });
      setNotice(`${made.code} is ready for ${made.agency_name}: ${made.max_uses} report${made.max_uses === 1 ? '' : 's'}.`);
      setAgency(''); setCode(''); setCodeEdited(false); setUses('10');
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create the code.');
    } finally {
      setSaving(false);
    }
  };

  const update = async (row: PromoCode, body: { max_uses?: number; active?: boolean }) => {
    setError(''); setNotice('');
    try { await call<PromoCode>(token, `/${row.id}`, { method: 'PATCH', body: JSON.stringify(body) }); await load(); }
    catch (err) { setError(err instanceof Error ? err.message : 'Could not update the code.'); }
  };

  const changeReports = (row: PromoCode) => {
    const next = window.prompt(`How many reports in total can ${row.code} unlock? (${row.used_count} used so far)`, String(row.max_uses));
    if (next === null) return;
    const n = Number(next);
    if (!Number.isInteger(n) || n < 1) { setError('Enter a whole number of reports, 1 or more.'); return; }
    void update(row, { max_uses: n });
  };

  return (
    <div>
      <p style={{ color: '#555', fontSize: 14, maxWidth: 820, margin: '0 0 14px' }}>
        Codes for estate agencies. Each one unlocks a full report free at checkout, up to the number of reports you set, and
        stops working once they&rsquo;re all used. The code is made from the agency&rsquo;s name; you can change it before saving.
      </p>

      <form onSubmit={create} style={{ ...card, display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'flex-end', marginBottom: 16 }}>
        <label style={{ display: 'flex', flexDirection: 'column', gap: 5, fontSize: 12, fontWeight: 700, color: '#555' }}>
          Agency name
          <input style={{ ...input, width: 240 }} value={agency} onChange={(e) => setAgency(e.target.value)} placeholder="e.g. FINE & COUNTRY" required />
        </label>
        <label style={{ display: 'flex', flexDirection: 'column', gap: 5, fontSize: 12, fontWeight: 700, color: '#555' }}>
          Code
          <input
            style={{ ...input, width: 150, textTransform: 'uppercase', fontFamily: 'ui-monospace, monospace' }}
            value={code}
            onChange={(e) => { setCode(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, '')); setCodeEdited(true); }}
            placeholder="FINE001"
            maxLength={30}
          />
        </label>
        <label style={{ display: 'flex', flexDirection: 'column', gap: 5, fontSize: 12, fontWeight: 700, color: '#555' }}>
          Number of reports
          <input style={{ ...input, width: 120 }} type="number" min={1} max={10000} value={uses} onChange={(e) => setUses(e.target.value)} required />
        </label>
        <button type="submit" style={{ ...btn, opacity: saving ? 0.6 : 1 }} disabled={saving || !agency.trim()}>
          {saving ? 'Creating…' : 'Create code'}
        </button>
        {codeEdited && (
          <button type="button" style={ghost} onClick={() => setCodeEdited(false)}>Use suggested code</button>
        )}
      </form>

      {notice && <p style={{ color: '#166534', fontSize: 14, margin: '0 0 12px' }}>{notice}</p>}
      {error && <p style={{ color: '#B91C1C', fontSize: 14, margin: '0 0 12px' }}>{error}</p>}

      <div style={{ ...card, padding: 0, overflowX: 'auto' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse' }}>
          <thead>
            <tr>
              <th style={th}>Code</th><th style={th}>Agency</th><th style={th}>Reports used</th><th style={th}>Left</th>
              <th style={th}>Status</th><th style={th}>Created</th><th style={th}>Last used</th><th style={th} />
            </tr>
          </thead>
          <tbody>
            {codes.length === 0 && (
              <tr><td style={{ ...td, color: '#888' }} colSpan={8}>No agency codes yet.</td></tr>
            )}
            {codes.map((row) => (
              <tr key={row.id}>
                <td style={{ ...td, fontFamily: 'ui-monospace, monospace', fontWeight: 700 }}>{row.code}</td>
                <td style={td}>{row.agency_name}</td>
                <td style={td}>{row.used_count} of {row.max_uses}</td>
                <td style={td}>{row.remaining}</td>
                <td style={td}>
                  <span style={{ color: !row.active ? '#6B7280' : row.remaining ? '#166534' : '#B45309', fontWeight: 700 }}>
                    {!row.active ? 'Turned off' : row.remaining ? 'Active' : 'All used'}
                  </span>
                </td>
                <td style={td}>{date(row.created_at)}</td>
                <td style={td}>{date(row.last_used_at)}</td>
                <td style={{ ...td, whiteSpace: 'nowrap' }}>
                  <button type="button" style={{ ...ghost, marginRight: 6 }} onClick={() => changeReports(row)}>Change reports</button>
                  <button type="button" style={ghost} onClick={() => void update(row, { active: !row.active })}>
                    {row.active ? 'Turn off' : 'Turn on'}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
