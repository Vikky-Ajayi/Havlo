import { useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { CountryCodeSelect } from '../../components/shared/CountryCodeSelect';
import { getAdsSummary, getProspectComparables } from './api';
import { ExpandableText, SaleabilityGauge } from './reportParts';
import { useHideChatWidget } from './StaleProspectWizard';
import { formatGbp, prospectPrice, reportReady, type FactorTag, type ProspectPreview, type SoldComparable } from './types';

// The seller pages' redesigned journey (Dec 2026), from the designer's
// "Havlo seller funnel redesign" (claude.ai artifact, the user's video of
// 22 Dec): the Trustpilot line, one Confirm Property screen with the details
// form on it, and an assessment page with severity tags, the sample report,
// real Trustpilot reviews and the packages (the report alone or with add-ons,
// paid in one checkout: app/services/stale_prospect_addons.package_items).
// Used where SellerInfo.sellerNavFor applies: /assess/seller, /assess/promo,
// /assess/campaign and /rm/seller.

// ── Trustpilot ─────────────────────────────────────────────────────────────
// Not linked to Trustpilot (a link to the profile needs a paid plan, the user
// said). The TrustScore is the profile's (4.2 on 22 Dec 2026): change it here
// if it moves. The 82% line is the design's, kept at the user's request.
export const TRUSTSCORE = '4.2';
const SOLD_SHARE = '82%';
export const TRUST_FOOTNOTE =
  '*Based on Havlo customer feedback. Results depend on the changes you make, and Havlo doesn’t guarantee a sale.';

const Star = () => (
  <svg viewBox="0 0 24 24" aria-hidden="true"><path fill="#fff" d="M12 2.6l2.75 6.1 6.65.6-5.03 4.4 1.5 6.5L12 16.8 6.13 20.2l1.5-6.5L2.6 9.3l6.65-.6z" /></svg>
);

/** Five Trustpilot squares, filled to the TrustScore (Trustpilot rounds 4.2 down to 4). */
const TpStars = ({ size = 16 }: { size?: number }) => {
  const full = Math.floor(Number(TRUSTSCORE));
  return (
    <span className="sfn-tp-stars" style={{ ['--s' as string]: `${size}px` }} aria-label={`Rated ${TRUSTSCORE} out of 5`}>
      {Array.from({ length: 5 }).map((_, i) => <i key={i} className={i < full ? 'on' : ''}><Star /></i>)}
    </span>
  );
};

const TpWord = () => (
  <b className="sfn-tp-word"><svg viewBox="0 0 24 24" aria-hidden="true"><path fill="#00b67a" d="M12 2.6l2.75 6.1 6.65.6-5.03 4.4 1.5 6.5L12 16.8 6.13 20.2l1.5-6.5L2.6 9.3l6.65-.6z" /></svg>Trustpilot</b>
);

/** The line under the link box and on the details form. */
export const TrustpilotLine = ({ stacked = false }: { stacked?: boolean }) => (
  <div className={`sfn-tp-line${stacked ? ' sfn-tp-stacked' : ''}`}>
    <span className="sfn-tp-score"><TpWord /> <TpStars /> <span>TrustScore {TRUSTSCORE}</span></span>
    {!stacked && <span className="sfn-tp-dot" aria-hidden="true">&middot;</span>}
    <span><b className="sfn-accent">{SOLD_SHARE}</b> of sellers who used Havlo went on to sell*</span>
  </div>
);

export const TrustFootnote = () => <p className="sfn-footnote">{TRUST_FOOTNOTE}</p>;

// ── Packages ───────────────────────────────────────────────────────────────
export type PackageKey = 'report' | 'rewrite' | 'relaunch';
export const PACKAGE_ADDONS: Record<PackageKey, string[]> = {
  report: [],
  rewrite: ['listing_rewrite'],
  relaunch: ['listing_rewrite', 'relaunch_strategy'],
};
// Keep in step with app/services/stale_prospect_addons.py (ADDONS, BUNDLE_SAVING).
const REWRITE = 199;
const RELAUNCH = 299;
const BUNDLE_SAVING = 28;

/** The extra lines a package adds at checkout, after the report itself. */
export function packageExtras(pkg: PackageKey): { label: string; amount: number }[] {
  if (pkg === 'rewrite') return [{ label: 'Listing Rewrite', amount: REWRITE }];
  if (pkg === 'relaunch') {
    return [
      { label: 'Listing Rewrite', amount: REWRITE },
      { label: 'Relaunch Strategy', amount: RELAUNCH },
      { label: 'Bundle saving', amount: -BUNDLE_SAVING },
    ];
  }
  return [];
}

// ── Shared bits ────────────────────────────────────────────────────────────
const TAG_LABEL: Record<FactorTag, string> = { critical: 'Critical', moderate: 'Moderate', minor: 'Minor' };
const Tag = ({ tag }: { tag?: FactorTag }) => (tag ? <span className={`sfn-tag sfn-tag-${tag}`}>{TAG_LABEL[tag]}</span> : null);

const Check = () => (
  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5" /></svg>
);
const Lock = ({ size = 14 }: { size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><rect x="5" y="11" width="14" height="9" rx="2" /><path d="M8 11V7a4 4 0 0 1 8 0v4" /></svg>
);
const Blur = ({ w = 64 }: { w?: number }) => <span className="sfn-blur" style={{ width: w }} aria-hidden="true" />;

const GuaranteeLine = () => (
  <p className="sfn-guarantee-line"><Check /> Refund guarantee: at least 2 fixable issues, or your money back</p>
);

function kindOf(propertyType?: string | null): string {
  const first = (propertyType || '').trim().split(/\s+/)[0] || '';
  return first ? first[0].toUpperCase() + first.slice(1).toLowerCase() : '';
}

function prettyDate(iso?: string | null): string {
  if (!iso) return '';
  const d = new Date(`${iso.slice(0, 10)}T00:00:00`);
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' });
}

/** An address without a cut-off postcode at the end: listings sometimes give
 * "…, BL1 5" or just "…, B", which looks like broken data. The outcode stays. */
export function tidyAddress(address: string): string {
  return (address || '')
    .replace(/,?\s+([A-Z]{1,2}\d[A-Z\d]?)\s+\d$/i, ', $1')
    .replace(/,\s*[A-Z]{1,2}$/i, '')
    .replace(/ (\d[A-Z]{2})$/, ' $1')
    .trim();
}

const scoreLabel = (score: number): { text: string; tone: string } =>
  score < 40 ? { text: 'Needs urgent attention', tone: 'red' }
    : score < 60 ? { text: 'Needs attention', tone: 'amber' }
      : score < 75 ? { text: 'Room to improve', tone: 'amber' }
        : { text: 'In good shape', tone: 'green' };

// ── Screen 1: Confirm Property, with the details form on it ────────────────
export const SellerConfirmStep = ({
  prospect,
  onSubmit,
  onBack,
  onStart,
  loading,
  error,
  initial,
}: {
  prospect: ProspectPreview;
  onSubmit: (fields: { full_name: string; email: string; mobile_number: string }) => void;
  onBack: () => void;
  /** First time they start the form (Meta's AssessmentStarted). */
  onStart?: () => void;
  loading: boolean;
  error: string;
  initial?: { first_name?: string; email?: string };
}) => {
  const snapshot = prospect.listing_snapshot || {};
  const image = snapshot.image || (snapshot.images && snapshot.images[0]) || '';
  const preview = prospect.preview || {};
  const total = preview.total_factors || 20;
  const ready = reportReady(prospect) && Boolean(preview.counts);
  const [name, setName] = useState(initial?.first_name || '');
  const [email, setEmail] = useState(initial?.email || '');
  const [dial, setDial] = useState('+44');
  const [mobile, setMobile] = useState('');
  const [started, setStarted] = useState(false);
  const kind = [kindOf(snapshot.property_type as string | undefined), prospect.bedrooms ? `${prospect.bedrooms} bed` : null]
    .filter(Boolean).join(' · ');

  const submit = (e: FormEvent) => {
    e.preventDefault();
    onSubmit({ full_name: name.trim(), email: email.trim(), mobile_number: mobile.trim() ? `${dial} ${mobile.trim()}` : '' });
  };
  const start = () => {
    if (!started) { setStarted(true); onStart?.(); }
  };

  return (
    <section className="sfn-confirm">
      <h1>We found your property</h1>
      <p className="sfn-lead">See what may be holding your sale back, then share the fixes with your agent or make them yourself.</p>
      <div className="sfn-confirm-card">
        <div className="sfn-confirm-photo" style={image ? { backgroundImage: `url(${image})` } : undefined} />
        <div className="sfn-confirm-body">
          <h2>{prospect.property_address}</h2>
          <p className="sfn-confirm-price">
            {prospect.asking_price ? <b>{formatGbp(prospect.asking_price)}</b> : null}
            {kind && <span>{kind}</span>}
          </p>
          <button type="button" className="sfn-textlink" onClick={onBack}>Not your property? Go back</button>
          <div className="sfn-attention">
            <p>
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" /><path d="M12 9v4M12 17h.01" /></svg>
              {ready
                ? <span><b className="sfn-accent">{preview.counts!.attention} of {total} factors</b> need attention</span>
                : <span>Checking the {total} factors that affect a sale&hellip;</span>}
            </p>
            {prospect.reduced_date != null ? (
              <p>
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></svg>
                <span>Price reduced {prospect.reduced_date ? <>on <b className="sfn-orange">{prettyDate(prospect.reduced_date)}</b></> : <b className="sfn-orange">recently</b>}</span>
              </p>
            ) : prospect.listing_duration_days ? (
              <p>
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></svg>
                <span>On the market for <b className="sfn-orange">{prospect.listing_duration_days} days</b></span>
              </p>
            ) : null}
          </div>

          <form className="sfn-form" onSubmit={submit} onFocus={start}>
            <h3>Where should we send your free preview?</h3>
            <label>
              First name
              <input type="text" placeholder="e.g. Sarah" value={name} onChange={(e) => setName(e.target.value)} autoComplete="given-name" required />
            </label>
            <label>
              Email
              <input type="email" placeholder="name@email.com" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" required />
            </label>
            <label>
              Mobile
              <small>(optional, for a text when your report is ready)</small>
              <span className="sfn-phone">
                <CountryCodeSelect value={dial} onChange={setDial} />
                <input type="tel" placeholder="07700 900000" value={mobile} onChange={(e) => setMobile(e.target.value)} autoComplete="tel-national" />
              </span>
            </label>
            {error && <p className="slw-error">{error}</p>}
            <button type="submit" className="sfn-btn sfn-btn-purple" disabled={loading}>
              {loading ? 'Saving…' : 'Reveal my free preview →'}
            </button>
            <p className="sfn-free-line"><Check /> Free preview &middot; No card needed &middot; Takes 10 seconds</p>
            <TrustpilotLine stacked />
            <p className="sfn-privacy">We use your details to send your assessment. See our <a href="/privacy-policy" target="_blank" rel="noopener">privacy policy</a>.</p>
          </form>
        </div>
      </div>
      <TrustFootnote />
    </section>
  );
};

// ── Screen 2: the assessment, with the packages ────────────────────────────
// What each factor's full section gives them (the "In your full report" line
// under a free finding): the paid report's "What to do" for it.
const FULL_REPORT_TEASER: Record<string, string> = {
  visibility: 'your recommended price, the pricing scenarios and your 30-day plan',
  engagement: 'the figures to ask your agent for, and what each one tells you',
  asking_price: 'how your price compares with what buyers actually paid nearby, and what to do about it',
  pricing_range: 'a recommended price range, with what each choice means for buyers and for you',
  comparable_sold: 'the recorded sales closest to your home, and how much weight each one deserves',
  active_competition: 'the homes buyers are comparing with yours, and how yours stacks up',
  buyer_demand: 'how quickly homes like yours are selling nearby, and how to reach more buyers',
  time_on_market: 'the changes most likely to get returning buyers to look again',
  reduction_history: 'what your price history signals to buyers, and how to handle the next move',
  photography: 'a recommended order for your first 10 photos',
  description: 'a stronger opening for your listing, and what to add',
  floor_plan: 'what buyers look for in your floor plan, and what to change',
  positioning: 'the features to lead with, and how to word them',
  target_buyer: 'who your most likely buyer is, and how to reach them',
  buyer_objections: 'the doubts buyers may have, and how to answer them',
  viewing_conversion: 'why viewings may not be turning into offers, and what to check',
  agent_marketing: 'how hard your listing is being marketed, and what to ask your agent for',
  condition_readiness: 'the documents and checks to have ready for a quick sale',
  affordability: 'what your likely buyer needs to afford your home at each price',
  net_proceeds: 'what a price change means for what you take home',
};

const SHORT_NAME: Record<string, string> = {
  visibility: 'Property Visibility', engagement: 'Engagement', asking_price: 'Asking Price',
  pricing_range: 'Recommended Pricing Range', comparable_sold: 'Comparable Sales',
  active_competition: 'Active Competitor Analysis', buyer_demand: 'Local Demand', time_on_market: 'Time on Market',
  reduction_history: 'Price Reduction History', photography: 'Photography', description: 'Listing Description',
  floor_plan: 'Floor Plan & Layout', positioning: 'Positioning & USPs', target_buyer: 'Target Buyer Audience',
  buyer_objections: 'Buyer Perception & Objections', viewing_conversion: 'Viewing-to-Offer',
  agent_marketing: 'Agent Marketing', condition_readiness: 'Condition', affordability: 'Affordability',
  net_proceeds: 'Seller Net Proceeds',
};

const TAG_ORDER: Record<FactorTag, number> = { critical: 0, moderate: 1, minor: 2 };
const TILES_SHOWN = 9;

const REVIEWS = [
  {
    title: 'Report was onpoint', name: 'M Kelly', date: '12 Dec 2026',
    text: 'My property has been over 400 days on the market and has had multiple price reductions. The report found that my property is currently priced below other properties in my area. It also showed other things that I need to improve so as to get a sale.',
  },
  {
    title: 'Value for money', name: 'Samuel Roy', date: '10 Dec 2026',
    text: 'The assessment was worth it, it showed what I could have done earlier to help me get a quicker sale.',
  },
  {
    title: 'Great feedback', name: 'Troy Telford', date: '1 Dec 2026',
    text: 'This feedback is really helpful. I saw clearly what needs to be improved. Already shared with my agent.',
  },
];

// The sample report's 11 pages as images (public/sample-report/pages, drawn
// from havlo-sample-assessment.pdf). Not the PDF itself in a frame: iPhone
// Safari only ever shows a framed PDF's first page (the user's video, 23 Dec).
// If the PDF changes, render its pages again at 1240px wide.
const SAMPLE_PAGES = Array.from({ length: 11 }, (_, i) => `/sample-report/pages/page-${String(i + 1).padStart(2, '0')}.webp`);

const SampleReportModal = ({ onClose }: { onClose: () => void }) => {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => { window.removeEventListener('keydown', onKey); document.body.style.overflow = overflow; };
  }, [onClose]);
  return (
    <div className="sfn-modal" role="dialog" aria-modal="true" aria-label="Sample Havlo report" onClick={onClose}>
      <div className="sfn-modal-box" onClick={(e) => e.stopPropagation()}>
        <div className="sfn-modal-head">
          <b>Sample Havlo report <small>{SAMPLE_PAGES.length} pages</small></b>
          <button type="button" onClick={onClose} aria-label="Close">&times;</button>
        </div>
        <div className="sfn-modal-pages">
          {SAMPLE_PAGES.map((src, i) => (
            <img key={src} src={src} alt={`Sample report, page ${i + 1} of ${SAMPLE_PAGES.length}`} width={1240} height={1754} loading={i < 2 ? 'eager' : 'lazy'} />
          ))}
        </div>
      </div>
    </div>
  );
};

const NearestSales = ({ access, askingPrice }: { access: { token?: string; code?: string }; askingPrice?: number | null }) => {
  const [sales, setSales] = useState<SoldComparable[] | null>(null);
  useEffect(() => {
    if (!access.token && !access.code) return undefined;
    let cancelled = false;
    getProspectComparables(access)
      .then((res) => { if (!cancelled) setSales(res.sales || []); })
      .catch(() => { if (!cancelled) setSales([]); });
    return () => { cancelled = true; };
  }, [access.token, access.code]);
  if (!sales || sales.length === 0) return null;
  const top = [...sales].sort((a, b) => b.price - a.price).slice(0, 3);
  const kinds = new Set(top.map((s) => kindOf(s.property_type).toLowerCase()).filter(Boolean));
  const kind = kinds.size === 1 ? [...kinds][0] : '';
  const highest = Math.max(...sales.map((s) => s.price));
  // The design's rule: well above every local sale, so the sales aren't like-for-like.
  const fewMatches = Boolean(askingPrice && highest && askingPrice > highest * 1.5);
  return (
    <div className="sfn-card sfn-sales">
      <h3>Nearest {kind ? `${kind} ` : ''}sales</h3>
      <p className="sfn-muted">HM Land Registry recorded sales nearby</p>
      <ul>
        {top.map((s) => (
          <li key={`${s.address}-${s.date}`}>
            <span>
              <b>{tidyAddress(s.address)}</b>
              <small>{kindOf(s.property_type)}{s.property_type ? ' · ' : ''}{new Date(`${s.date}T00:00:00`).toLocaleDateString('en-GB', { month: 'short', year: 'numeric' })}</small>
            </span>
            <b>{formatGbp(s.price)}</b>
          </li>
        ))}
      </ul>
      {fewMatches && (
        <p className="sfn-warn">
          <b>&#9888; Few close matches.</b> Homes at your price rarely sell in this area, so these sales may not be
          like-for-like. Your full report looks at them in detail and what they mean for your price.
        </p>
      )}
    </div>
  );
};

const ReportStack = () => (
  <div className="sfn-stack" aria-hidden="true">
    <div className="sfn-sheet sfn-sheet-1"><i /><i /><i /><i /></div>
    <div className="sfn-sheet sfn-sheet-2"><i /><i /><i /><i /></div>
    <div className="sfn-sheet sfn-sheet-3">
      <b>30-day action plan</b>
      <small>Week 1</small><i /><i />
      <small>Week 2</small><i />
      <small>Week 3&ndash;4</small><i />
    </div>
  </div>
);

export const SellerAssessment = ({
  prospect,
  access,
  onChoose,
}: {
  prospect: ProspectPreview;
  access: { token?: string; code?: string };
  onChoose: (pkg: PackageKey) => void;
}) => {
  useHideChatWidget();
  const snapshot = prospect.listing_snapshot || {};
  const image = snapshot.image || (snapshot.images && snapshot.images[0]) || '';
  const preview = prospect.preview || {};
  const total = preview.total_factors || 20;
  const counts = preview.counts;
  const score = preview.overall_score ?? 50;
  const label = scoreLabel(score);
  const price = prospectPrice(prospect);
  const revealed = preview.revealed || [];
  const locked = [...(preview.locked || [])].sort(
    (a, b) => TAG_ORDER[a.tag || 'minor'] - TAG_ORDER[b.tag || 'minor'] || (a.num ?? 0) - (b.num ?? 0),
  );
  const tiles = locked.slice(0, TILES_SHOWN);
  const more = locked.slice(TILES_SHOWN);
  const [competition, setCompetition] = useState<number | null>(null);
  const [selected, setSelected] = useState<PackageKey>('report');
  const [sample, setSample] = useState(false);

  // The competing homes count, for its locked tile (a real figure or nothing).
  useEffect(() => {
    let cancelled = false;
    getAdsSummary(access)
      .then((d) => { if (!cancelled && d.competition?.status === 'ready' && d.competition.count) setCompetition(d.competition.count); })
      .catch(() => undefined);
    return () => { cancelled = true; };
  }, [access.token, access.code]);

  const toPackages = () => document.getElementById('sfn-packages')?.scrollIntoView({ behavior: 'smooth', block: 'start' });

  const teaser = (key?: string, subtext?: string): ReactNode => {
    if (key === 'pricing_range') return <>Suggested range: <Blur w={52} /> &ndash; <Blur w={52} /></>;
    if (key === 'active_competition' && competition) return <><b className="sfn-accent">{competition} competing homes</b> found</>;
    if (key === 'target_buyer') return <>Your most likely buyer: <Blur w={70} /></>;
    if (key === 'net_proceeds') return <>What a price change means for you: <Blur w={56} /></>;
    return subtext;
  };

  const packages: {
    key: PackageKey; name: string; lead: string; price: number; under: ReactNode; pill: string;
    items: ReactNode[]; button: string;
  }[] = [
    {
      key: 'report', name: 'Full Assessment', lead: 'For sellers who want to know what’s wrong and fix it themselves.',
      price, under: null, pill: '⚡ Instant access', button: 'Get my assessment',
      items: [<b key="a">All {total} factors unlocked</b>, 'Recommended price range', 'Competitor & comparable analysis',
        '30-day action plan', '30-day monitoring dashboard'],
    },
    {
      key: 'rewrite', name: 'Assessment + Listing Rewrite', lead: 'For sellers who want a ready-to-use, improved listing.',
      price: price + REWRITE, under: <>{formatGbp(price)} assessment + {formatGbp(REWRITE)} Listing Rewrite</>,
      pill: 'Assessment instantly · rewrite in 3–7 working days', button: 'Get assessment + rewrite',
      items: [<b key="a">Everything in Full Assessment</b>, 'A stronger headline', 'A clearer, more compelling description',
        'A recommended photo order, based on your findings', 'Emailed as a PDF, ready to send to your agent'],
    },
    {
      key: 'relaunch', name: 'Complete Relaunch', lead: 'For sellers who want a fresh start with a new listing and a full plan.',
      price: price + REWRITE + RELAUNCH - BUNDLE_SAVING,
      under: <><s>{formatGbp(price + REWRITE + RELAUNCH)}</s> &middot; save {formatGbp(BUNDLE_SAVING)} when you bundle</>,
      pill: 'Assessment instantly · plan in 3–7 working days', button: 'Get complete relaunch',
      items: [<b key="a">Everything in Assessment + Rewrite</b>, <b key="b">{formatGbp(RELAUNCH)} Relaunch Strategy included</b>,
        'Pricing guidance & timing', 'Where to advertise', 'A week-by-week relaunch action plan'],
    },
  ];

  return (
    <section className="sfn-assess">
      <h1>Your Havlo property assessment</h1>

      <div className="sfn-top">
        <div className="sfn-card sfn-property">
          <div className="sfn-property-photo" style={image ? { backgroundImage: `url(${image})` } : undefined} />
          <div>
            <h2>{prospect.property_address}</h2>
            <div className="sfn-property-facts">
              <div><span>Asking price</span><b className="sfn-accent">{formatGbp(prospect.asking_price)}</b></div>
              {prospect.reduced_date != null ? (
                <div><span>Price reduced</span><b className="sfn-orange">{prospect.reduced_date ? prettyDate(prospect.reduced_date) : 'Recently'}</b></div>
              ) : (
                <div><span>Days on market</span><b className="sfn-orange">{prospect.listing_duration_days ?? '—'} days</b></div>
              )}
            </div>
          </div>
        </div>
        <div className="sfn-card sfn-score">
          <SaleabilityGauge score={score} size={220} />
          <span className={`sfn-score-label sfn-${label.tone}`}>{label.text}</span>
          <b className="sfn-score-title">Property Saleability Score</b>
          {counts && (
            <p className="sfn-chips">
              <span className="sfn-tag sfn-tag-critical">{counts.critical} critical</span>
              <span className="sfn-tag sfn-tag-moderate">{counts.moderate} moderate</span>
              <span className="sfn-tag sfn-tag-minor">{counts.minor} minor</span>
            </p>
          )}
          <button type="button" className="sfn-btn sfn-btn-purple" onClick={toPackages}>See all {total} factors &ndash; from {formatGbp(price)}</button>
          <GuaranteeLine />
        </div>
      </div>

      <div className="sfn-card sfn-trust">
        <div className="sfn-trust-row">
          <span className="sfn-tp-score sfn-tp-big"><TpWord /> <TpStars size={22} /> <span>TrustScore {TRUSTSCORE}</span></span>
          <span className="sfn-trust-share"><b>{SOLD_SHARE}</b><span>of sellers who used Havlo<br /><b>went on to sell</b><sup>*</sup></span></span>
        </div>
        <TrustFootnote />
      </div>

      <h2 className="sfn-h2">We found {total} factors affecting this listing</h2>
      <p className="sfn-sub"><b className="sfn-orange">{revealed.length} shown free</b> &middot; <b className="sfn-orange">{locked.length}</b> in your full report</p>

      <div className="sfn-findings">
        <div>
          <h3 className="sfn-col-head">{revealed.length} findings shown</h3>
          {revealed.map((f) => (
            <div className="sfn-card sfn-finding" key={f.key || f.name}>
              <h4>{f.name}</h4>
              <p className="sfn-finding-tags">
                <Tag tag={f.tag} />
                {f.key === 'photography' && f.verdict !== 'check_with_agent' && <span className="sfn-tag sfn-tag-photo">Based on your photos</span>}
              </p>
              {f.headline && <p className="sfn-finding-head">{f.headline}</p>}
              <ExpandableText text={f.found || ''} maxChars={260} />
              {f.key && FULL_REPORT_TEASER[f.key] && (
                <p className="sfn-teaser"><Lock /> <span><b>In your full report:</b> {FULL_REPORT_TEASER[f.key]}</span></p>
              )}
            </div>
          ))}
          <NearestSales access={access} askingPrice={prospect.asking_price} />
        </div>
        <div>
          <div className="sfn-col-head sfn-locked-head">
            <h3>{locked.length} findings locked</h3>
            <button type="button" className="sfn-textlink sfn-accent" onClick={toPackages}>Unlock from {formatGbp(price)} &rarr;</button>
          </div>
          <div className="sfn-tiles">
            {tiles.map((f) => (
              <button type="button" className="sfn-tile" key={f.key || f.name} onClick={toPackages}>
                <span className="sfn-tile-top"><Tag tag={f.tag} /><Lock /></span>
                <b>{(f.key && SHORT_NAME[f.key]) || f.name}</b>
                <span className="sfn-tile-teaser">{teaser(f.key, f.subtext)}</span>
              </button>
            ))}
          </div>
          {more.length > 0 && (
            <p className="sfn-more">+ {more.length} more: {more.map((f) => (f.key && SHORT_NAME[f.key]) || f.name).join(', ')}</p>
          )}
        </div>
      </div>

      <div className="sfn-card sfn-included">
        <ReportStack />
        <div>
          <h2>What&rsquo;s in your full report</h2>
          <p className="sfn-included-lead">A clear, plain-English report you can act on yourself or share with your agent.</p>
          <ul>
            <li><Check /> All {total} factors, ranked by how much they&rsquo;re holding you back</li>
            <li><Check /> A recommended price range, with the evidence behind it</li>
            <li><Check /> The competing homes buyers are choosing instead of yours</li>
            <li><Check /> Specific fixes for your photos, description and floor plan</li>
            <li><Check /> A week-by-week 30-day action plan</li>
          </ul>
          <button type="button" className="sfn-textlink sfn-accent sfn-sample-link" onClick={() => setSample(true)}>View a sample report (PDF) &rarr;</button>
        </div>
      </div>

      <h2 className="sfn-h2">What sellers say</h2>
      <div className="sfn-reviews">
        {REVIEWS.map((r) => (
          <div className="sfn-card sfn-review" key={r.name}>
            <TpStars />
            <b>{r.title}</b>
            <p>&ldquo;{r.text}&rdquo;</p>
            <small>{r.name} &middot; United Kingdom &middot; {r.date} &middot; Verified on Trustpilot</small>
          </div>
        ))}
      </div>

      <div id="sfn-packages" className="sfn-packages-wrap">
        <h2 className="sfn-h2">Choose how much help you want</h2>
        <p className="sfn-sub">Every option starts with your full assessment, so you know exactly what&rsquo;s wrong before anything changes.</p>
        <div className="sfn-packages">
          {packages.map((p) => (
            <div
              key={p.key}
              className={`sfn-card sfn-package${selected === p.key ? ' is-selected' : ''}`}
              onClick={() => setSelected(p.key)}
            >
              <h3>{p.name}</h3>
              <p className="sfn-muted">{p.lead}</p>
              <p className="sfn-package-price"><b>{formatGbp(p.price)}</b><span>one-off</span></p>
              {p.under && <p className="sfn-package-under">{p.under}</p>}
              <span className="sfn-pill">{p.pill}</span>
              <ul>{p.items.map((item, i) => <li key={i}><Check /> <span>{item}</span></li>)}</ul>
              <button
                type="button"
                className={`sfn-btn ${selected === p.key ? 'sfn-btn-purple' : 'sfn-btn-outline'}`}
                onClick={(e) => { e.stopPropagation(); onChoose(p.key); }}
              >
                {p.button}
              </button>
              <GuaranteeLine />
            </div>
          ))}
        </div>
      </div>

      <div className="sfn-guarantee">
        <span className="sfn-guarantee-badge"><b>100%</b><small>REFUND</small></span>
        <div>
          <b>The Havlo guarantee</b>
          <p>If your report doesn&rsquo;t find at least 2 fixable issues holding your listing back, we&rsquo;ll refund you in full. No questions asked.</p>
        </div>
      </div>

      <div className="sfn-agent">
        <svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><circle cx="9" cy="7" r="3.2" /><path d="M2.5 20v-1.4A4.6 4.6 0 0 1 7.1 14h3.8a4.6 4.6 0 0 1 4.6 4.6V20" /><circle cx="17" cy="9" r="2.4" /><path d="M16.5 14H18a3.5 3.5 0 0 1 3.5 3.5V20" /></svg>
        <div>
          <b>Keep your estate agent.</b>
          <p>Havlo works alongside your agent, not instead of them. Share your report with them, or make the changes yourself.</p>
        </div>
      </div>

      <div className="sfn-bar">
        <div className="sfn-bar-inner">
          <span className="sfn-bar-copy">
            <b>{locked.length} findings locked</b>
            <span className="sfn-bar-address"> &middot; {prospect.property_address}</span>
            <small><Check /> Refund guarantee included</small>
          </span>
          <button type="button" className="sfn-btn sfn-btn-purple" onClick={toPackages}>Unlock from {formatGbp(price)}</button>
        </div>
      </div>

      {sample && <SampleReportModal onClose={() => setSample(false)} />}
    </section>
  );
};

export const SellerFunnelStyles = () => (
  <style>{`
    .sfn-accent{color:#A409D2}
    .sfn-orange{color:#E46A12}
    .sfn-muted{color:#64748b;font-size:13px;margin:4px 0 0}
    .sfn-footnote{font-size:12px;color:#6b7280;text-align:center;margin:14px auto 0;max-width:760px;line-height:1.5}
    .sfn-tp-line{display:flex;align-items:center;justify-content:center;flex-wrap:wrap;gap:6px 10px;margin:12px auto 0;padding:8px 16px;border:1px solid #e5e5ea;border-radius:999px;width:fit-content;max-width:100%;font-family:'Inter',sans-serif;font-size:13.5px;color:#334155;background:#fff}
    .sfn-tp-line:not(.sfn-tp-stacked){font-size:12.5px;gap:4px 8px;padding:7px 14px}
    .sfn-tp-line:not(.sfn-tp-stacked)>span{white-space:nowrap}
    .sfn-tp-line.sfn-tp-stacked{flex-direction:column;border:none;border-top:1px solid #ececf1;border-radius:0;width:100%;padding:14px 0 0;gap:4px}
    .sfn-tp-score{display:inline-flex;align-items:center;gap:8px}
    .sfn-tp-word{display:inline-flex;align-items:center;gap:3px;font-weight:700;color:#191919;font-size:14px}
    .sfn-tp-word svg{width:16px;height:16px}
    .sfn-tp-stars{display:inline-flex;gap:2px}
    .sfn-tp-stars i{width:var(--s);height:var(--s);background:#dcdce6;display:inline-flex;align-items:center;justify-content:center}
    .sfn-tp-stars i.on{background:#00b67a}
    .sfn-tp-stars svg{width:78%;height:78%}
    .sfn-tp-dot{color:#9ca3af}
    .sfn-btn{display:inline-flex;align-items:center;justify-content:center;width:100%;border-radius:10px;padding:15px 18px;font:700 15px 'Inter',sans-serif;cursor:pointer;border:1.5px solid transparent;text-decoration:none}
    .sfn-btn-purple{background:#A409D2;color:#fff;border-color:#A409D2}
    .sfn-btn-purple:hover{background:#8f07b8}
    .sfn-btn-purple:disabled{opacity:.6;cursor:wait}
    .sfn-btn-outline{background:#fff;color:#A409D2;border-color:#A409D2}
    .sfn-textlink{background:none;border:none;padding:0;font:inherit;font-size:13px;color:#475569;text-decoration:underline;cursor:pointer;text-align:left}
    .sfn-textlink.sfn-accent{color:#A409D2;font-weight:700;text-decoration:none}
    .sfn-card{background:#fff;border:1px solid #ececf1;border-radius:18px}
    .sfn-tag{display:inline-block;border-radius:6px;padding:3px 8px;font:700 11.5px/1.4 'Inter',sans-serif}
    .sfn-tag-critical{background:#fde8e8;color:#c2262e}
    .sfn-tag-moderate{background:#fdf1dc;color:#b45309}
    .sfn-tag-minor{background:#eef0f4;color:#4b5563}
    .sfn-tag-photo{background:#f3e3fb;color:#8a07b0}
    .sfn-blur{display:inline-block;height:10px;border-radius:5px;background:linear-gradient(90deg,#d9c6e6,#efe4f6);filter:blur(2px);vertical-align:middle}
    .sfn-guarantee-line{display:flex;align-items:center;justify-content:center;gap:6px;margin:10px 0 0;font:600 13px 'Inter',sans-serif;color:#15803d;text-align:center}
    .sfn-guarantee-line svg{flex:none}

    .sfn-confirm{max-width:1060px;margin:0 auto;padding:8px 0 24px}
    .slw-page.slw-ads .sfn-confirm>h1,.slw-page.slw-ads .sfn-assess>h1{font-size:44px}
    .sfn-confirm>h1{text-align:center;margin:0}
    .sfn-lead{text-align:center;color:#334155;font-size:16px;margin:12px auto 28px;max-width:620px}
    .sfn-confirm-card{display:grid;grid-template-columns:1fr 1fr;border:1px solid #ececf1;border-radius:20px;overflow:hidden;background:#fff}
    .sfn-confirm-photo{background:#e5e7eb center/cover no-repeat;min-height:420px}
    .sfn-confirm-body{padding:28px 30px}
    .slw-page.slw-ads .sfn-confirm-body h2{font-size:26px;margin:0}
    .sfn-confirm-price{display:flex;align-items:baseline;gap:10px;flex-wrap:wrap;margin:10px 0 6px}
    .sfn-confirm-price b{font:800 28px 'Plus Jakarta Sans','Inter',sans-serif;color:#A409D2;letter-spacing:-0.02em}
    .sfn-confirm-price span{color:#64748b;font-size:14px}
    .sfn-attention{margin:16px 0 0;background:#f5ecfb;border:1px solid #ead7f6;border-radius:12px;padding:12px 14px;display:flex;flex-direction:column;gap:8px}
    .sfn-attention p{margin:0;display:flex;align-items:center;gap:8px;font-size:14.5px;color:#1f2024}
    .sfn-attention svg{color:#A409D2;flex:none}
    .sfn-form{display:flex;flex-direction:column;gap:14px;margin-top:22px}
    .slw-page.slw-ads .sfn-form h3{font-size:20px;margin:0}
    .sfn-form label{display:flex;flex-direction:column;gap:6px;font-weight:600;font-size:14px;color:#1f2024}
    .sfn-form small{font-weight:400;color:#64748b;font-size:12.5px}
    .sfn-form input{border:1px solid transparent;background:#f1f1f4;border-radius:10px;padding:13px 14px;font:15px 'Inter',sans-serif;width:100%;box-sizing:border-box}
    .sfn-form input:focus{outline:none;border-color:#A409D2;background:#fff}
    .sfn-phone{display:flex;gap:8px}
    .sfn-phone>*:first-child{flex:none}
    .sfn-free-line{display:flex;align-items:center;justify-content:center;gap:6px;margin:0;color:#15803d;font-weight:600;font-size:13.5px}
    .sfn-privacy{margin:0;text-align:center;font-size:12.5px;color:#64748b}
    .sfn-privacy a{color:#A409D2}

    .sfn-assess{padding:4px 0 24px}
    .sfn-assess>h1{margin:0 0 22px}
    .sfn-top{display:grid;grid-template-columns:1.35fr 1fr;gap:16px;background:#f6f3fa;border-radius:22px;padding:14px}
    .sfn-property{display:grid;grid-template-columns:1fr 1fr;gap:18px;padding:12px}
    .sfn-property-photo{background:#e5e7eb center/cover no-repeat;border-radius:14px;min-height:240px}
    .slw-page.slw-ads .sfn-property h2{font-size:22px;margin:4px 0 14px}
    .sfn-property-facts{display:flex;gap:22px;border-top:1px solid #ececf1;padding-top:12px}
    .sfn-property-facts span{display:block;font-size:13px;color:#64748b}
    .sfn-property-facts b{font:800 24px 'Plus Jakarta Sans','Inter',sans-serif;letter-spacing:-0.02em}
    .sfn-score{padding:18px 20px;display:flex;flex-direction:column;align-items:center;text-align:center}
    .sfn-score .slw-gauge{margin:0 auto}
    .sfn-score-label{display:inline-block;border-radius:6px;padding:3px 10px;font:700 12.5px 'Inter',sans-serif;margin-top:-8px}
    .sfn-red{background:#fde8e8;color:#c2262e}
    .sfn-amber{background:#fdf1dc;color:#b45309}
    .sfn-green{background:#e7f7ec;color:#15803d}
    .sfn-score-title{font-size:16px;margin:8px 0 0}
    .sfn-chips{display:flex;gap:8px;justify-content:center;flex-wrap:wrap;margin:10px 0 14px}
    .sfn-trust{margin:16px 0 0;padding:20px}
    .sfn-trust-row{display:flex;align-items:center;justify-content:center;gap:28px;flex-wrap:wrap}
    .sfn-tp-big .sfn-tp-word{font-size:17px}
    .sfn-tp-big>span:last-child{font-weight:600;font-size:15px}
    .sfn-trust-share{display:flex;align-items:center;gap:10px;border-left:1px solid #ececf1;padding-left:28px;font-size:14px;color:#334155;line-height:1.35}
    .sfn-trust-share>b{font:800 40px 'Plus Jakarta Sans','Inter',sans-serif;color:#A409D2;letter-spacing:-0.03em}
    .slw-page.slw-ads .sfn-h2{font-size:30px;margin:44px 0 6px}
    .sfn-sub{margin:0 0 18px;color:#334155;font-size:15px}
    .sfn-findings{display:grid;grid-template-columns:1fr 1.35fr;gap:20px}
    .slw-page.slw-ads .sfn-col-head{font-size:15px;margin:0 0 10px}
    .sfn-locked-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:10px}
    .slw-page.slw-ads .sfn-locked-head h3{font-size:15px;margin:0}
    .sfn-finding{padding:18px;margin-bottom:14px}
    .slw-page.slw-ads .sfn-finding h4{font-size:17px;margin:0}
    .sfn-finding-tags{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0}
    .sfn-finding-head{margin:0 0 6px;font-size:16px;font-weight:800;line-height:1.35}
    .sfn-finding p,.sfn-finding .slw-expandable{font-size:14.5px;line-height:1.55;color:#334155}
    .sfn-teaser{display:flex;gap:8px;align-items:flex-start;background:#f5ecfb;border-radius:10px;padding:10px 12px;margin:12px 0 0;font-size:13.5px;color:#4b2a5e}
    .sfn-teaser svg{color:#A409D2;flex:none;margin-top:2px}
    .sfn-sales{padding:18px}
    .slw-page.slw-ads .sfn-sales h3{font-size:16px;margin:0}
    .sfn-sales ul{list-style:none;padding:0;margin:10px 0 0}
    .sfn-sales li{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:10px 0;border-top:1px solid #f0f0f4;font-size:14px}
    .sfn-sales li span{display:flex;flex-direction:column;gap:2px;min-width:0}
    .sfn-sales li span b{font-weight:600}
    .sfn-sales li small{color:#64748b;font-size:12.5px}
    .sfn-warn{background:#fdf6e3;border-radius:10px;padding:10px 12px;margin:10px 0 0;font-size:13px;color:#6b4e16;line-height:1.5}
    .sfn-tiles{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}
    .sfn-tile{display:flex;flex-direction:column;gap:6px;text-align:left;background:#f6f3fa;border:1px solid transparent;border-radius:14px;padding:12px 14px;cursor:pointer;font:inherit;color:#1f2024;min-height:118px}
    .sfn-tile:hover{border-color:#d9b8ec}
    .sfn-tile-top{display:flex;justify-content:space-between;align-items:center;color:#a1a1aa}
    .sfn-tile>b{font-size:14.5px;line-height:1.3}
    .sfn-tile-teaser{font-size:13px;color:#475569;line-height:1.45}
    .sfn-more{text-align:center;color:#475569;font-size:13.5px;margin:14px 0 0}
    .sfn-included{display:grid;grid-template-columns:1fr 1.2fr;gap:24px;align-items:center;margin:44px 0 0;padding:28px;background:#faf7fd;border:none}
    .slw-page.slw-ads .sfn-included h2{font-size:26px;margin:0}
    .sfn-included-lead{color:#334155;margin:8px 0 14px}
    .sfn-included ul{list-style:none;padding:0;margin:0;display:flex;flex-direction:column;gap:10px;font-size:14.5px}
    .sfn-included li{display:flex;gap:10px;align-items:flex-start}
    .sfn-included li svg,.sfn-package li svg{color:#A409D2;flex:none;margin-top:3px}
    .sfn-sample-link{margin-top:16px;font-size:15px;text-decoration:underline}
    .sfn-stack{position:relative;height:230px}
    .sfn-sheet{position:absolute;width:150px;height:200px;background:#fff;border-radius:10px;box-shadow:0 10px 30px rgba(31,32,36,.12);padding:16px;display:flex;flex-direction:column;gap:8px;box-sizing:border-box}
    .sfn-sheet i{display:block;height:7px;border-radius:4px;background:#ece7f2}
    .sfn-sheet i:first-child{background:#A409D2;width:70%;height:9px}
    .sfn-sheet-1{left:8%;top:30px;transform:rotate(-8deg)}
    .sfn-sheet-2{left:26%;top:16px;transform:rotate(-3deg)}
    .sfn-sheet-3{left:44%;top:4px;transform:rotate(4deg)}
    .sfn-sheet-3 b{font-size:13px}
    .sfn-sheet-3 small{font-size:10px;color:#64748b}
    .sfn-sheet-3 i:first-of-type{background:#ece7f2;width:100%;height:7px}
    .sfn-reviews{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
    .sfn-review{padding:18px;display:flex;flex-direction:column;gap:8px}
    .sfn-review>b{font-size:15px}
    .sfn-review p{margin:0;font-size:14px;line-height:1.55;color:#334155;flex:1}
    .sfn-review small{color:#64748b;font-size:12px}
    .sfn-packages-wrap{scroll-margin-top:24px}
    .sfn-packages{display:grid;grid-template-columns:repeat(3,1fr);gap:16px;align-items:stretch}
    .sfn-package{padding:22px;display:flex;flex-direction:column;cursor:pointer;transition:border-color .15s,box-shadow .15s}
    .sfn-package.is-selected{border:2px solid #A409D2;box-shadow:0 12px 32px rgba(164,9,210,.12)}
    .slw-page.slw-ads .sfn-package h3{font-size:19px;margin:0}
    .sfn-package-price{display:flex;align-items:baseline;gap:6px;margin:14px 0 2px}
    .sfn-package-price b{font:800 40px 'Plus Jakarta Sans','Inter',sans-serif;letter-spacing:-0.03em;color:#1F1F1E}
    .sfn-package-price span{color:#64748b;font-size:14px}
    .sfn-package-under{margin:0;font-size:13px;color:#475569}
    .sfn-pill{display:inline-block;align-self:flex-start;background:#f3e3fb;color:#8a07b0;border-radius:8px;padding:5px 10px;font:600 12.5px 'Inter',sans-serif;margin:10px 0 4px}
    .sfn-package ul{list-style:none;padding:0;margin:12px 0 18px;display:flex;flex-direction:column;gap:10px;font-size:14px;flex:1}
    .sfn-package li{display:flex;gap:8px;align-items:flex-start}
    .sfn-guarantee{display:flex;gap:18px;align-items:center;background:#eaf7ef;border-radius:18px;padding:20px 22px;margin:24px 0 0}
    .sfn-guarantee-badge{width:72px;height:72px;border-radius:50%;border:3px solid #15803d;background:#fff;color:#15803d;display:flex;flex-direction:column;align-items:center;justify-content:center;flex:none;line-height:1}
    .sfn-guarantee-badge b{font:800 20px 'Plus Jakarta Sans','Inter',sans-serif}
    .sfn-guarantee-badge small{font-size:10px;font-weight:700;letter-spacing:.05em}
    .sfn-guarantee b,.sfn-agent b{font-size:17px}
    .sfn-guarantee p,.sfn-agent p{margin:4px 0 0;color:#334155;font-size:14.5px}
    .sfn-agent{display:flex;gap:16px;align-items:center;background:#f5ecfb;border:1px solid #ead7f6;border-radius:18px;padding:20px 22px;margin:16px 0 0;color:#A409D2}
    .sfn-agent b{color:#1F1F1E}
    .slw-page:has(.sfn-bar){padding-bottom:92px}
    .sfn-bar{position:fixed;left:0;right:0;bottom:0;z-index:60;padding:0 20px 14px;pointer-events:none}
    .sfn-bar-inner{max-width:1060px;margin:0 auto;background:#fff;border:1px solid #ece4f3;border-radius:16px;box-shadow:0 12px 40px rgba(31,32,36,.16);display:flex;align-items:center;justify-content:space-between;gap:16px;padding:12px 12px 12px 20px;pointer-events:auto}
    .sfn-bar-copy{display:flex;flex-wrap:wrap;align-items:baseline;gap:0 4px;min-width:0;font-size:14.5px}
    .sfn-bar-address{color:#475569;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:46ch}
    .sfn-bar-copy small{flex-basis:100%;display:flex;align-items:center;gap:4px;color:#15803d;font-weight:600;font-size:12.5px}
    .sfn-bar .sfn-btn{width:auto;padding:13px 22px;white-space:nowrap}
    .sfn-modal{position:fixed;inset:0;z-index:100;background:rgba(17,17,17,.6);display:flex;align-items:center;justify-content:center;padding:20px}
    .sfn-modal-box{background:#fff;border-radius:16px;width:min(920px,100%);height:min(88vh,1100px);display:flex;flex-direction:column;overflow:hidden}
    .sfn-modal-head{display:flex;justify-content:space-between;align-items:center;padding:12px 16px;border-bottom:1px solid #ececf1}
    .sfn-modal-head button{background:none;border:none;font-size:28px;line-height:1;cursor:pointer;color:#334155}
    .sfn-modal-head small{font-weight:500;color:#64748b;font-size:13px;margin-left:6px}
    .sfn-modal-pages{flex:1;overflow-y:auto;-webkit-overflow-scrolling:touch;overscroll-behavior:contain;background:#eef0f3;padding:14px;display:flex;flex-direction:column;gap:14px}
    .sfn-modal-pages img{display:block;width:100%;height:auto;background:#fff;border-radius:6px;box-shadow:0 4px 16px rgba(31,32,36,.12)}
    @media (max-width:860px){.sfn-modal{padding:10px}.sfn-modal-box{height:92vh}.sfn-modal-pages{padding:8px;gap:8px}}
    @media (max-width:860px){
      .sfn-confirm-card,.sfn-top,.sfn-property,.sfn-findings,.sfn-included,.sfn-reviews,.sfn-packages{grid-template-columns:1fr}
      .sfn-confirm-photo{min-height:200px}
      .sfn-confirm-body{padding:20px 18px}
      .sfn-property-photo{min-height:180px}
      .sfn-tiles{grid-template-columns:1fr 1fr}
      .sfn-trust-share{border-left:none;padding-left:0}
      .sfn-stack{display:none}
      .slw-page.slw-ads .sfn-h2{font-size:24px}
      .slw-page.slw-ads .sfn-confirm>h1,.slw-page.slw-ads .sfn-assess>h1{font-size:30px}
      .sfn-bar-address{display:none}
      .sfn-bar .sfn-btn{padding:12px 16px}
    }
  `}</style>
);
