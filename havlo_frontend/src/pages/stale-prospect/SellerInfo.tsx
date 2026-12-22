import { useEffect, useState, type FormEvent, type MouseEvent } from 'react';
import { Navigate, useNavigate, useSearchParams } from 'react-router-dom';
import { usePageMeta } from '../../hooks/usePageMeta';
import { reportPrice } from '../../lib/yearEnd';
import type { AdsChannel } from './api';
import { USUAL_PRICE } from './offer';
import { formatGbp } from './types';
import { Footer, Header, WizardStyles } from './StaleProspectWizard';
import { TrustpilotLine } from './SellerFunnel';

// The seller pages of the Meta and Rightmove funnels (/assess/seller,
// /assess/promo, /assess/campaign, /rm/seller) have their own "How it works",
// "Faq" and "Pricing" links (Dec 2026), from the design the user shared
// (claude.ai artifact "Havlo StaleListings – free preview and £29 pricing"):
// How it works is a section of the seller page after the three feature boxes,
// Faq is the questions at its foot, and Pricing is a page of its own
// (/assess/pricing, /rm/pricing). Every other wizard page keeps the links to
// /stale-listings.

export type SellerNav = { howItWorks: string; faq: string; pricing: string };

/** Where a funnel's seller page is, for the channels that have these pages. */
function sellerLanding(channel: AdsChannel): { base: string; landing: string; from: string } | null {
  if (channel === 'meta') return { base: '/assess', landing: '/assess/seller', from: '' };
  if (channel === 'promo' || channel === 'campaign') {
    return { base: '/assess', landing: `/assess/${channel}`, from: `?from=${channel}` };
  }
  if (channel === 'rm') return { base: '/rm', landing: '/rm/seller', from: '' };
  return null;
}

export function sellerNavFor(channel: AdsChannel): SellerNav | null {
  const s = sellerLanding(channel);
  if (!s) return null;
  return { howItWorks: `${s.landing}#how-it-works`, faq: `${s.landing}#faq`, pricing: `${s.base}/pricing${s.from}` };
}

/** A link to a section of the seller page: scrolls there when it's on this page. */
export const goToSection = (id: string) => (e: MouseEvent<HTMLAnchorElement>) => {
  const el = document.getElementById(id);
  if (!el) return;
  e.preventDefault();
  el.scrollIntoView({ behavior: 'smooth', block: 'start' });
};

/** Arriving from another page's link (…/seller#faq, #how-it-works). */
function useHashScroll(id: string) {
  useEffect(() => {
    if (window.location.hash !== `#${id}`) return undefined;
    const t = window.setTimeout(() => document.getElementById(id)?.scrollIntoView({ block: 'start' }), 150);
    return () => window.clearTimeout(t);
  }, [id]);
}

/** Puts the visitor in the seller page's listing-link box. */
const goToLinkBox = (e: MouseEvent<HTMLAnchorElement>) => {
  const box = document.getElementById('listing-link');
  if (!box) return;
  e.preventDefault();
  box.scrollIntoView({ behavior: 'smooth', block: 'center' });
  box.querySelector('input')?.focus({ preventScroll: true });
};

// A listing link typed on the pricing page, carried to the seller page's box.
const PREFILL_KEY = 'havlo_listing_prefill';
export function takeListingPrefill(): string {
  try {
    const value = sessionStorage.getItem(PREFILL_KEY) || '';
    sessionStorage.removeItem(PREFILL_KEY);
    return value;
  } catch {
    return '';
  }
}

const price = () => formatGbp(reportPrice(USUAL_PRICE));

const ShieldIcon = ({ size = 14 }: { size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z" />
    <path d="m9 12 2 2 4-4" />
  </svg>
);

/** The line under the seller page's listing-link box, with the refund line under it. */
export const PreviewPriceNote = ({ refund }: { refund?: boolean }) => (
  <>
    <p className="sli-preview-note">
      Your preview is <b>free</b>. Unlock the full report for <b className="slw-accent">{price()}</b>.
    </p>
    {refund && <p className="sli-refund-line"><ShieldIcon /> Fewer than 2 issues found? Full refund.</p>}
    {/* The seller pages' Trustpilot line (the design of 22 Dec 2026), not linked. */}
    {refund && <TrustpilotLine />}
  </>
);

// ── Faq: the questions at the foot of the seller page ───────────────────────

const sellerFaqs = (p: string) => [
  ['Is the preview really free?', 'Yes. Your Saleability Score, the main things weakening your buyer appeal and how you compare with competing listings are all free. You don’t need a card. You only pay if you want the full report.'],
  [`What do I get for ${p}?`, 'The full report explains why your home may not have sold, the specific changes most likely to improve your chances, and a practical 30-day action plan you can work through with your estate agent. It’s a one-off payment, not a subscription.'],
  ['What if there’s nothing wrong with my listing?', 'Then you shouldn’t pay for it. If your full report doesn’t find at least two issues holding your listing back, we’ll give you a full refund.'],
  [`Why should I pay ${p}?`, `Every extra month on the market means another month of mortgage, bills and uncertainty, and often a bigger price cut later. ${p} is less than most sellers spend in a week on a home that isn’t selling. If the report helps you avoid a single unnecessary price drop, it has paid for itself many times over.`],
  ['My estate agent already advises me. Why do I need this?', 'Your agent is valuable, but they’re juggling many listings and have a reason to keep you upbeat. Havlo gives you an independent second opinion, based on how your listing compares with the market right now. You don’t replace your agent. You go to them with clear, specific questions.'],
  ['Do I have to switch agents?', 'No. Havlo works alongside your current agent. You don’t need to change anything about who’s selling your home.'],
  ['Will my agent mind?', 'Not if they want to sell your home. The report is for you, and you choose whether to share it. Most of the recommendations are things you and your agent can act on straight away, so it gives you both something concrete to work on.'],
  ['Does anyone contact me, my agent or buyers?', 'No. We never contact your agent, buyers or anyone else about your property. Your report is for you, and you decide whether to share it.'],
  ['Is this just an AI guess?', 'It’s not a guess. Your listing is checked against 300+ market signals and compared with similar homes nearby. Your recommendations come from the Havlo Index, our own scoring model built to work out why a listing isn’t selling and what’s most likely to fix it.'],
  ['How long does it take?', 'Your free preview is ready within 5 minutes. Your full report is available as soon as you unlock it.'],
  ['Will it just tell me to drop the price?', 'No. Price is only one of many things that affect whether a home sells, and it’s rarely the only issue. Your report shows exactly what’s holding your listing back and what to change first, so you’re not cutting the price when something else is the real problem.'],
  ['I’ve already reduced the price. Is it too late?', 'No. If a price reduction hasn’t worked, that’s a strong sign something else is holding the sale back. The report helps you find out what, before you cut again.'],
  ['What if my home is unusual?', 'Unusual homes are often the ones that need the clearest positioning. The analysis shows how buyers are likely to compare you with what’s available, and where your listing isn’t making the case for what makes your home different.'],
  ['How do I find my listing link?', 'Open your property on Rightmove or Zoopla, copy the web address from your browser, and paste it into the box. The 15-second video at the top of the page shows you how.'],
  ['My home isn’t on Rightmove or Zoopla.', 'At the moment, Havlo works with Rightmove and Zoopla listings only. Most UK homes for sale are listed on at least one of them, so check with your agent before you assume yours isn’t.'],
  ['I don’t have my link right now.', 'Click “Email me a reminder” and we’ll send you a link so you can come back when you’re ready.'],
];

const FAQ_SHOWN = 5;

export const SellerFaq = () => {
  const faqs = sellerFaqs(price());
  const [open, setOpen] = useState<number | null>(null);
  const [all, setAll] = useState(false);
  useHashScroll('faq');
  return (
    <section id="faq" className="sli-faq">
      <h2>Frequently asked questions</h2>
      <div className="sli-faq-list">
        {(all ? faqs : faqs.slice(0, FAQ_SHOWN)).map(([q, a], i) => (
          <div key={q} className={`sli-faq-item${open === i ? ' is-open' : ''}`}>
            <button type="button" aria-expanded={open === i} onClick={() => setOpen(open === i ? null : i)}>
              <span>{q}</span>
              <span className="sli-faq-sign" aria-hidden="true">{open === i ? '−' : '+'}</span>
            </button>
            {open === i && <p>{a}</p>}
          </div>
        ))}
      </div>
      {faqs.length > FAQ_SHOWN && (
        <button type="button" className="sli-faq-more" onClick={() => setAll((v) => !v)}>
          {all ? 'See less' : 'See more questions'}
        </button>
      )}
    </section>
  );
};

// ── The Pricing and How it works pages ──────────────────────────────────────

function useSellerPage(base: '/assess' | '/rm') {
  const [params] = useSearchParams();
  const from = params.get('from');
  const channel: AdsChannel = base === '/rm' ? 'rm' : from === 'promo' || from === 'campaign' ? from : 'meta';
  const s = sellerLanding(channel)!;
  return { nav: sellerNavFor(channel), landing: s.landing };
}

const Check = () => (
  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M20 6 9 17l-5-5" />
  </svg>
);

const RefundBanner = () => (
  <div className="sli-refund">
    <span className="sli-refund-icon"><ShieldIcon size={18} /></span>
    <div>
      <b>Fewer than 2 issues found? Full refund.</b>
      <p>If your full report doesn&rsquo;t find at least two issues holding your listing back, you get every penny back.</p>
    </div>
  </div>
);

const StatsBand = () => (
  <div className="sli-stats-band">
    <div className="sli-stats-card">
      <div className="slw-stats">
        <div><b>10K+</b><span>Listings<br />Analysed</span></div>
        <div><b>91K+</b><span>Seller<br />Recommendations</span></div>
        <div><b>300+</b><span>Market Signals<br />Analysed</span></div>
      </div>
      <p>Powered by the Havlo Index, our own model for why listings don&rsquo;t sell.</p>
    </div>
  </div>
);

export const SellerPricingPage = ({ base }: { base: '/assess' | '/rm' }) => {
  usePageMeta({
    title: 'Pricing | Free Preview, Full Report | Havlo StaleListings',
    description: 'See where your listing stands for free, then unlock the full report with the changes most likely to help it sell. One-off payment, no subscription.',
  });
  const { nav, landing } = useSellerPage(base);
  const navigate = useNavigate();
  const [url, setUrl] = useState('');
  const p = price();
  const start = (e?: FormEvent) => {
    e?.preventDefault();
    try { if (url.trim()) sessionStorage.setItem(PREFILL_KEY, url.trim()); } catch { /* the box just starts empty */ }
    navigate(`${landing}#listing-link`);
  };
  return (
    <div className="slw-page slw-ads">
      <Header nav={nav} />
      <main className="sli-main">
        <section className="sli-hero">
          <h1>Find out what&rsquo;s wrong for free.<br /><span className="slw-accent">Fix it for {p}.</span></h1>
          <p>No subscription. No switching agents. Just a clear answer to why your home isn&rsquo;t selling, and what to do about it.</p>
        </section>

        <section className="sli-plans">
          <div className="sli-plan">
            <h3>Free preview</h3>
            <p className="sli-plan-price"><b>£0</b> <span>no card needed</span></p>
            <p className="sli-plan-lead">See where your listing stands in under 5 minutes.</p>
            <ul>
              <li><Check /> Your Saleability Score out of 100</li>
              <li><Check /> What&rsquo;s weakening your buyer appeal</li>
              <li><Check /> How you compare to competing listings</li>
            </ul>
            <button type="button" className="sli-btn sli-btn-light" onClick={() => start()}>Get My Free Preview</button>
          </div>
          <div className="sli-plan sli-plan-main">
            <h3>Full report</h3>
            <p className="sli-plan-price"><b>{p}</b> <span>one-off payment</span></p>
            <p className="sli-plan-lead">Ready the moment you unlock it.</p>
            <ul>
              <li><Check /> Everything in the free preview</li>
              <li><Check /> <b>Why it may have remained unsold</b></li>
              <li><Check /> <b>The changes most likely to improve its chances</b></li>
              <li><Check /> <b>A practical 30-day action plan</b></li>
              <li><Check /> Built to share with your current agent</li>
            </ul>
            <button type="button" className="sli-btn" onClick={() => start()}>Start Free, Unlock for {p}</button>
          </div>
        </section>
        <div className="sli-narrow"><RefundBanner /></div>

        <section className="sli-wait">
          <h2>Waiting costs more than {p}.</h2>
          <div className="sli-wait-grid">
            <div>
              <h3>Another month of bills</h3>
              <p>Mortgage, council tax, utilities. Every month unsold costs you far more than the report.</p>
            </div>
            <div>
              <h3>A bigger price cut later</h3>
              <p>The longer a home sits, the more buyers assume something&rsquo;s wrong, and the harder they negotiate.</p>
            </div>
            <div>
              <h3>Cutting for the wrong reason</h3>
              <p>Price is rarely the only problem. Know what&rsquo;s really holding you back before you drop again.</p>
            </div>
          </div>
        </section>

        <StatsBand />

        <section className="sli-questions">
          <h2>Pricing questions</h2>
          <dl>
            <dt>Is the preview really free?</dt>
            <dd>Yes. Your score, your main weak spots and how you compare with competing listings cost nothing, and you don&rsquo;t need a card.</dd>
            <dt>Is it a subscription?</dt>
            <dd>No. {p} is a one-off payment for your full report. Nothing renews.</dd>
            <dt>What if there&rsquo;s nothing wrong with my listing?</dt>
            <dd>Then you shouldn&rsquo;t pay for it. If your full report doesn&rsquo;t find at least two issues holding your listing back, we&rsquo;ll give you a full refund.</dd>
            <dt>Do I have to switch agents?</dt>
            <dd>No. Havlo works alongside your current agent, and we never contact them or anyone else about your property.</dd>
          </dl>
        </section>

        <section className="sli-cta">
          <h2>See what&rsquo;s holding your sale back. <span className="slw-accent">Free.</span></h2>
          <p className="sli-cta-label">Paste your property listing to get started</p>
          <form className="sli-cta-form" onSubmit={start}>
            <input
              type="url"
              inputMode="url"
              placeholder="Rightmove or Zoopla URL"
              aria-label="Rightmove or Zoopla URL"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
            />
            <button type="submit" className="sli-btn">Get My Free Preview</button>
          </form>
          <PreviewPriceNote />
        </section>
      </main>
      <Footer />
      <WizardStyles />
      <SellerInfoStyles />
    </div>
  );
};

// ── How it works: the section after the seller page's three feature boxes ──

const icon = (d: string[]) => (
  <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {d.map((path) => <path key={path} d={path} />)}
  </svg>
);
const LinkIcon = () => icon(['M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71', 'M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71']);
const ChartIcon = () => icon(['M3 3v18h18', 'm7 15 4-5 3 3 5-6']);
const EyeIcon = () => icon(['M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z', 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z']);
const UnlockIcon = () => icon(['M5 11h14v10H5z', 'M8 11V7a4 4 0 0 1 7.9-1']);
const HouseIcon = () => icon(['M3 10.5 12 3l9 7.5', 'M5 9.5V21h14V9.5']);

export const SellerHowItWorks = () => {
  useHashScroll('how-it-works');
  const p = price();
  return (
    <section id="how-it-works" className="sli-how">
      <div className="sli-how-head">
        <div>
          <p className="sli-eyebrow"><i />How it works</p>
          <h2>From listing link to a clear plan in <span className="slw-accent">four steps.</span></h2>
        </div>
        <p>No forms, no calls, no switching agents. Just paste your link and see what&rsquo;s holding your sale back.</p>
      </div>
      <div className="sli-how-grid">
        <div className="sli-how-card">
          <div className="sli-how-top"><LinkIcon /><span>01</span></div>
          <h3>Paste your listing link</h3>
          <p>Copy your Rightmove or Zoopla link into the box. It takes 15 seconds.</p>
        </div>
        <div className="sli-how-card">
          <div className="sli-how-top"><ChartIcon /><span>02</span></div>
          <h3>The Havlo Index gets to work</h3>
          <p>Our own scoring model checks your listing against the market and competing homes nearby.</p>
        </div>
        <div className="sli-how-card">
          <div className="sli-how-top"><EyeIcon /><span>03</span></div>
          <h3>See your free preview</h3>
          <span className="sli-tag sli-tag-free">Free</span>
          <p>Within 5 minutes, get your Saleability Score and the main things weakening your buyer appeal. No card needed.</p>
        </div>
        <div className="sli-how-card sli-how-card-paid">
          <div className="sli-how-top"><UnlockIcon /><span>04</span></div>
          <h3>Unlock your full report</h3>
          <span className="sli-tag sli-tag-paid">{p}</span>
          <p>Why it hasn&rsquo;t sold, the changes most likely to help, and a 30-day action plan. Ready instantly.</p>
        </div>
      </div>
      <div className="sli-how-notes">
        <div className="sli-how-note">
          <span className="sli-how-note-icon"><HouseIcon /></span>
          <div>
            <b>Not listed yet?</b>
            {/* This page takes listing links only: the address check is on /stale-listings/seller. */}
            <p><a href="/stale-listings/seller">Enter your property address instead.</a> Our property team reviews your home and your report is ready within 3 days.</p>
          </div>
        </div>
        <RefundBanner />
      </div>
      <div className="sli-how-cta">
        <a className="sli-btn" href="#listing-link" onClick={goToLinkBox}>Get My Free Preview</a>
        <PreviewPriceNote />
      </div>
    </section>
  );
};

/** The old /…/how-it-works address: the section on the seller page. */
export const SellerHowItWorksRedirect = ({ base }: { base: '/assess' | '/rm' }) => {
  const { landing } = useSellerPage(base);
  return <Navigate to={{ pathname: landing, hash: '#how-it-works' }} replace />;
};

export const SellerInfoStyles = () => (
  <style>{`
    .sli-preview-note{margin:12px 0 0;text-align:center;font-family:'Inter',sans-serif;font-size:14px;color:#334155}
    .sli-preview-note b{color:#202124}
    .sli-preview-note b.slw-accent{color:#A409D2}
    .sli-refund-line{margin:6px 0 0;display:flex;align-items:center;justify-content:center;gap:6px;font-family:'Inter',sans-serif;font-size:13px;font-weight:600;color:#15803d}
    .sli-tag{display:inline-block;border-radius:999px;padding:2px 8px;font:700 11px/1.5 'Inter',sans-serif;vertical-align:1px}
    .sli-tag-paid{background:#f3e3fb;color:#8a07b0}
    .sli-tag-free{background:#e7f7ec;color:#15803d;text-transform:uppercase;letter-spacing:.04em}
    .slw-nav a.slw-nav-current{color:#A409D2}
    .sli-how{padding:24px 4px 80px;scroll-margin-top:24px}
    .sli-how-head{display:flex;justify-content:space-between;align-items:flex-end;gap:40px}
    .sli-how-head>p{max-width:360px;margin:0;font-size:15px;line-height:1.55;color:#334155}
    .sli-eyebrow{display:flex;align-items:center;gap:8px;margin:0 0 14px;font:700 12px 'Inter',sans-serif;letter-spacing:.08em;text-transform:uppercase;color:#334155}
    .sli-eyebrow i{width:8px;height:8px;border-radius:50%;background:#16a34a}
    .slw-page.slw-ads .sli-how h2{font-size:40px;margin:0;max-width:620px}
    .sli-how-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:16px;margin:40px 0 0}
    .sli-how-card{border:1px solid #e5e5ea;border-radius:18px;padding:22px;background:#fff}
    .sli-how-card-paid{border:1.5px solid #A409D2;background:#fbf6fe}
    .sli-how-top{display:flex;justify-content:space-between;align-items:center;color:#A409D2;margin-bottom:20px}
    .sli-how-top span{font:800 28px 'Plus Jakarta Sans','Inter',sans-serif;color:#e8cff3;letter-spacing:-0.02em}
    .slw-page.slw-ads .sli-how-card h3{font-size:17px;margin:0 0 8px}
    .sli-how-card .sli-tag{margin:0 0 10px}
    .sli-how-card p{margin:0;font-size:14px;line-height:1.55;color:#334155}
    .sli-how-notes{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin:16px 0 0}
    .sli-how-note{display:flex;gap:14px;align-items:flex-start;background:#f5f3fa;border-radius:14px;padding:16px 20px}
    .sli-how-note-icon{color:#A409D2;flex-shrink:0;margin-top:1px}
    .sli-how-note b{font-size:14px;color:#1F1F1E}
    .sli-how-note p{margin:2px 0 0;font-size:13px;line-height:1.5;color:#334155}
    .sli-how-note a{color:inherit}
    .sli-how-notes .sli-refund{align-items:flex-start}
    .sli-how-cta{text-align:center;margin:40px 0 0}
    .sli-main{width:min(calc(100% - 32px),1040px);margin:0 auto;padding:64px 0 88px;flex:1}
    .sli-hero{text-align:center;max-width:760px;margin:0 auto}
    .sli-hero h1{font-size:52px;margin:0}
    .sli-hero p{font-size:17px;line-height:1.55;color:#334155;margin:20px auto 0;max-width:560px}
    .sli-plans{display:grid;grid-template-columns:1fr 1fr;gap:20px;max-width:820px;margin:48px auto 0}
    .sli-plan{border:1px solid #e5e5ea;border-radius:20px;padding:28px;display:flex;flex-direction:column;background:#fff}
    .sli-plan-main{border:1.5px solid #A409D2;background:#fbf6fe}
    .slw-page.slw-ads .sli-plan h3{font-size:16px;margin:0}
    .sli-plan-price{margin:14px 0 0;display:flex;align-items:baseline;gap:8px}
    .sli-plan-price b{font-family:'Plus Jakarta Sans','Inter',sans-serif;font-size:44px;font-weight:800;letter-spacing:-0.03em;color:#1F1F1E}
    .sli-plan-price span{font-size:13px;color:#64748b}
    .sli-plan-lead{font-size:14px;color:#334155;margin:10px 0 0}
    .sli-plan ul{list-style:none;padding:0;margin:18px 0 24px;display:flex;flex-direction:column;gap:12px;font-size:14px;color:#202124;flex:1}
    .sli-plan li{display:flex;gap:10px;align-items:flex-start}
    .sli-plan li svg{flex-shrink:0;margin-top:3px;color:#16a34a}
    .sli-plan-main li svg{color:#A409D2}
    .sli-btn{display:inline-flex;align-items:center;justify-content:center;background:#0a0a0a;color:#fff;border:1.5px solid #0a0a0a;border-radius:8px;padding:14px 22px;font:600 15px 'Inter',sans-serif;cursor:pointer;text-decoration:none;white-space:nowrap}
    .sli-btn-light{background:#fff;color:#0a0a0a}
    .sli-plan .sli-btn{width:100%}
    .sli-narrow{max-width:820px;margin:20px auto 0}
    .sli-refund{display:flex;gap:14px;align-items:center;background:#effaf3;border:1px solid #d3f0dd;border-radius:14px;padding:16px 20px}
    .sli-refund-icon{width:36px;height:36px;border-radius:50%;background:#fff;color:#15803d;display:flex;align-items:center;justify-content:center;flex-shrink:0}
    .sli-refund-icon svg{width:18px;height:18px}
    .sli-refund b{font-size:14px;color:#166534}
    .sli-refund p{margin:2px 0 0;font-size:13px;color:#166534}
    .sli-wait{margin:80px 0 0}
    .slw-page.slw-ads .sli-wait h2{font-size:32px;margin:0 0 32px}
    .sli-wait-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:32px}
    .slw-page.slw-ads .sli-wait h3{font-size:17px;margin:0 0 10px}
    .sli-wait p{margin:0;font-size:15px;line-height:1.55;color:#334155}
    .sli-stats-band{margin:72px calc(50% - 50vw) 0;padding:48px 16px;background:linear-gradient(180deg,#fff 0%,#efe7fb 45%,#f6cfdc 100%)}
    .sli-stats-card{max-width:560px;margin:0 auto;background:rgba(255,255,255,.75);border-radius:20px;padding:28px 24px;text-align:center;box-shadow:0 12px 40px rgba(17,17,17,.08)}
    .sli-stats-card p{margin:18px 0 0;font-size:13px;font-weight:600;color:#202124}
    .sli-questions{max-width:640px;margin:72px auto 0}
    .slw-page.slw-ads .sli-questions h2{font-size:30px;text-align:center;margin:0 0 28px}
    .sli-questions dl{margin:0;border-top:1px solid #e5e5ea}
    .sli-questions dt{font-weight:700;font-size:15px;color:#202124;padding:20px 0 6px}
    .sli-questions dd{margin:0;padding:0 0 20px;font-size:14px;line-height:1.55;color:#334155;border-bottom:1px solid #e5e5ea}
    .sli-cta{text-align:center;margin:80px auto 0;max-width:640px}
    .slw-page.slw-ads .sli-cta h2{font-size:34px;margin:0}
    .sli-cta-label{font-weight:700;font-size:14px;margin:24px 0 10px;color:#202124}
    .sli-cta-form{display:flex;gap:10px}
    .sli-cta-form input{flex:1;min-width:0;border:none;background:#f1f1f4;border-radius:8px;padding:14px 16px;font:15px 'Inter',sans-serif}
    .sli-faq{max-width:820px;margin:24px auto 0;padding:0 0 16px;scroll-margin-top:32px}
    .slw-page.slw-ads .sli-faq h2{font-size:34px;text-align:center;margin:0 0 28px}
    .sli-faq-list{border-top:1px solid #e5e5ea}
    .sli-faq-item{border-bottom:1px solid #e5e5ea}
    .sli-faq-item button{width:100%;display:flex;justify-content:space-between;align-items:center;gap:16px;background:none;border:none;padding:20px 0;font:700 16px 'Plus Jakarta Sans','Inter',sans-serif;color:#1F1F1E;text-align:left;cursor:pointer}
    .sli-faq-sign{font-size:22px;font-weight:400;line-height:1}
    .sli-faq-item p{margin:0 0 20px;font-size:15px;line-height:1.6;color:#334155}
    .sli-faq-more{display:block;margin:28px auto 0;background:#0a0a0a;color:#fff;border:none;border-radius:8px;padding:13px 22px;font:600 15px 'Inter',sans-serif;cursor:pointer}
    @media (max-width:760px){
      .sli-main{padding-top:40px}
      .sli-hero h1{font-size:36px}
      .sli-plans,.sli-wait-grid,.sli-how-notes{grid-template-columns:1fr}
      .sli-how-head{flex-direction:column;align-items:flex-start;gap:16px}
      .slw-page.slw-ads .sli-how h2{font-size:30px}
      .sli-how-grid{grid-template-columns:1fr 1fr;gap:12px}
      .sli-how-card{padding:18px}
      .sli-wait-grid{gap:24px}
      .slw-page.slw-ads .sli-wait h2,.slw-page.slw-ads .sli-cta h2,.slw-page.slw-ads .sli-faq h2{font-size:28px}
      .sli-cta-form{flex-direction:column}
      .sli-stats-card .slw-stats{gap:20px}
    }
  `}</style>
);
