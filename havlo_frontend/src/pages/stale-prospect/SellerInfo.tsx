import { useEffect, useState, type FormEvent, type MouseEvent } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { usePageMeta } from '../../hooks/usePageMeta';
import { reportPrice } from '../../lib/yearEnd';
import type { AdsChannel } from './api';
import { USUAL_PRICE } from './offer';
import { formatGbp } from './types';
import { Footer, Header, WizardStyles } from './StaleProspectWizard';

// The seller pages of the Meta and Rightmove funnels (/assess/seller,
// /assess/promo, /assess/campaign, /rm/seller) have their own "How it works",
// "Faq" and "Pricing" links (Dec 2026): How it works and Pricing are pages of
// their own (/assess/how-it-works, /assess/pricing, /rm/...), and Faq is the
// questions at the foot of the seller page. Every other wizard page keeps the
// links to /stale-listings.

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
  return { howItWorks: `${s.base}/how-it-works${s.from}`, faq: `${s.landing}#faq`, pricing: `${s.base}/pricing${s.from}` };
}

/** The Faq link: scrolls to the questions when they're on this page. */
export function goToFaq(e: MouseEvent<HTMLAnchorElement>) {
  const faq = document.getElementById('faq');
  if (!faq) return;
  e.preventDefault();
  faq.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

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

/** The line under the seller page's listing-link box. */
export const PreviewPriceNote = () => (
  <p className="sli-preview-note">
    Your preview is <b>free</b>. Unlock the full report for <b className="slw-accent">{price()}</b>.
  </p>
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
  // Arriving from the Faq link on another page (…/seller#faq).
  useEffect(() => {
    if (window.location.hash !== '#faq') return undefined;
    const t = window.setTimeout(() => document.getElementById('faq')?.scrollIntoView({ block: 'start' }), 150);
    return () => window.clearTimeout(t);
  }, []);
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
    <span className="sli-refund-icon" aria-hidden="true">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z" />
        <path d="m9 12 2 2 4-4" />
      </svg>
    </span>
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

export const SellerHowItWorksPage = ({ base }: { base: '/assess' | '/rm' }) => {
  usePageMeta({
    title: 'How It Works | Havlo StaleListings',
    description: 'Paste your Rightmove or Zoopla link, get your free Saleability Score, then unlock a full report with a clear plan to work through with your current agent.',
  });
  const { nav, landing } = useSellerPage(base);
  const p = price();
  const steps = [
    {
      title: 'Paste your listing link',
      text: 'Copy the link to your property on Rightmove or Zoopla and paste it in to start your analysis. No account or card needed.',
    },
    {
      title: 'Get personalised selling insights',
      text: 'We analyse your home against property data, buyer trends and similar listings nearby to show you what could improve your sale. Your free preview, with your Saleability Score, is ready within 5 minutes.',
    },
    {
      title: 'Improve your chances of a faster sale',
      text: `Get your full report the moment you unlock it, with clear recommendations you can act on straight away with your current estate agent. The full report is ${p}, a one-off payment.`,
    },
  ];
  return (
    <div className="slw-page slw-ads">
      <Header nav={nav} />
      <main className="sli-main">
        <section className="sli-hero">
          <h1>How Havlo StaleListings <span className="slw-accent">works</span></h1>
          <p>Home not selling? Find out exactly what&rsquo;s putting buyers off, and what to change, so you can sell faster without switching agents.</p>
        </section>

        <section className="sli-steps">
          {steps.map((s, i) => (
            <div key={s.title} className="sli-step">
              <span className="sli-step-pill">Step {i + 1}</span>
              <h2>{s.title}</h2>
              <p>{s.text}</p>
            </div>
          ))}
        </section>

        <section className="sli-includes">
          <h2>What your full report includes</h2>
          <ul>
            <li><Check /> Why your home may have remained unsold</li>
            <li><Check /> The changes most likely to improve its chances, in order of what matters most</li>
            <li><Check /> A practical 30-day action plan</li>
            <li><Check /> Built to share with your current agent</li>
          </ul>
          <p className="sli-index-line">Havlo StaleListings runs on the Havlo Index, our own scoring model. It finds out why your listing isn&rsquo;t selling, then gives you a clear plan to get it moving again.</p>
        </section>

        <div className="sli-narrow"><RefundBanner /></div>

        <section className="sli-cta">
          <h2>See what&rsquo;s holding your sale back. <span className="slw-accent">Free.</span></h2>
          <div className="sli-cta-actions">
            <a className="sli-btn" href={`${landing}#listing-link`}>Get My Free Preview</a>
            {nav && <a className="sli-btn sli-btn-light" href={nav.pricing}>See pricing</a>}
          </div>
          <PreviewPriceNote />
        </section>
      </main>
      <Footer />
      <WizardStyles />
      <SellerInfoStyles />
    </div>
  );
};

export const SellerInfoStyles = () => (
  <style>{`
    .sli-preview-note{margin:12px 0 0;text-align:center;font-family:'Inter',sans-serif;font-size:14px;color:#334155}
    .sli-preview-note b{color:#202124}
    .sli-preview-note b.slw-accent{color:#A409D2}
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
    .sli-plan li,.sli-includes li{display:flex;gap:10px;align-items:flex-start}
    .sli-plan li svg,.sli-includes li svg{flex-shrink:0;margin-top:3px;color:#16a34a}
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
    .sli-cta-actions{display:flex;gap:12px;justify-content:center;margin-top:28px;flex-wrap:wrap}
    .sli-steps{display:flex;flex-direction:column;gap:20px;margin:56px auto 0;max-width:820px}
    .sli-step{background:#f3f3f6;border-radius:24px;padding:32px 36px}
    .sli-step-pill{display:inline-block;background:#0a0a0a;color:#fff;border-radius:999px;padding:8px 16px;font-size:13px;font-weight:700}
    .slw-page.slw-ads .sli-step h2{font-size:30px;margin:20px 0 12px}
    .sli-step p{margin:0;font-size:17px;line-height:1.55;color:#202124;max-width:640px}
    .sli-includes{max-width:820px;margin:56px auto 0}
    .slw-page.slw-ads .sli-includes h2{font-size:28px;margin:0 0 20px}
    .sli-includes ul{list-style:none;padding:0;margin:0;display:flex;flex-direction:column;gap:12px;font-size:16px;color:#202124}
    .sli-index-line{margin:28px 0 0;font-size:15px;line-height:1.55;color:#334155}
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
      .sli-plans,.sli-wait-grid{grid-template-columns:1fr}
      .sli-wait-grid{gap:24px}
      .slw-page.slw-ads .sli-wait h2,.slw-page.slw-ads .sli-cta h2,.slw-page.slw-ads .sli-faq h2{font-size:28px}
      .sli-step{padding:24px 20px}
      .slw-page.slw-ads .sli-step h2{font-size:24px}
      .sli-cta-form{flex-direction:column}
      .sli-stats-card .slw-stats{gap:20px}
    }
  `}</style>
);
