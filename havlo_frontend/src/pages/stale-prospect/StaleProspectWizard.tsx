import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { CountryCodeSelect } from '../../components/shared/CountryCodeSelect';
import { Footer as SiteFooter } from '../../components/shared/Footer';
import { journeyGtmId, loadGtmContainer, pushGtmEventOnce, type Journey } from '../../lib/gtm';
import { setMetaUserData, trackMetaCustomEvent, trackMetaPixelEvent } from '../../lib/metaPixel';
import { listingErrorType, sendMetaFunnelEvent } from './metaFunnel';
import { AgentFullReport, AgentTeaser, readAgentFee } from './AgentReport';
import {
  ExpandableText,
  RecommendationContent,
  SaleabilityGauge,
  SCORE_LABELS,
  ScoreBar,
  SoldPricesList,
  firstSentence,
  scoresFromFactors,
  splitIntoThree,
} from './reportParts';
import { readAgencyToken } from './agentSession';
import { FactorFigures } from './FactorFigures';
import { goToSection, PreviewPriceNote, SellerFaq, SellerHowItWorks, SellerInfoStyles, sellerNavFor, type SellerNav } from './SellerInfo';
import { PACKAGE_ADDONS, packageExtras, SellerAssessment, SellerConfirmStep, SellerFunnelStyles, TrustFootnote, TrustpilotLine, type PackageKey } from './SellerFunnel';
import {
  createProspectCheckout,
  downloadAgentReportPdf,
  downloadReportPdf,
  getAgencyPortfolioToken,
  getProspectComparables,
  getProspectDashboardLink,
  getProspectPaymentStatus,
  getProspectPreview,
  retryProspectReport,
  getProspectReport,
  getUrlReminder,
  lookupProspect,
  recordCheckoutVisit,
  startAdsAssessment,
  MANUAL_DETAILS_NEEDED,
  submitProspectDetails,
  type AdsAudience,
  type AdsChannel,
  type ManualListingDetails,
} from './api';
import { ADS_COPY, AdsAnalysingStep, AdsListingForm, AdsSellerSummary, AdsStyles, ViewsNotice } from './AdsLanding';
import { OFFER_PRICE, USUAL_PRICE } from './offer';
import { reportPrice } from '../../lib/yearEnd';
import { RecentAssessmentsStrip } from './RecentAssessmentsStrip';
import { API_BASE } from '../../lib/api';
import {
  ReviewDetailsStep,
  ReviewInProgressStep,
  ReviewPreviewPayStep,
  ReviewScanStep,
  ReviewStepper,
  ReviewStyles,
} from './ReviewFunnel';
import {
  formatGbp,
  formatReducedDate,
  stepperIndexFor,
  prospectPrice,
  reportReady,
  STEPPER_ITEMS,
  type ActiveCompetitor,
  type ComparableSale,
  type FullReportData,
  type ProspectPreview,
  type ProspectReport,
  type ReportAction,
  type SoldComparable,
  type ThirtyDayPlanWeek,
  type WizardStep,
} from './types';

// ── Small shared bits ──────────────────────────────────────────────────────

// Same icon set as the "Homes that sit too long..." section on
// StaleListingsLanding.tsx, which this section's copy was taken from —
// reused verbatim rather than re-drawn so the house/bulb/handshake marks
// are pixel-identical to the rest of the site instead of rough approximations.
const PURPLE = '#A409D2';
export const HouseIcon = () => (
  <svg width="28" height="28" viewBox="0 0 40 40" fill="none" xmlns="http://www.w3.org/2000/svg">
    <path d="M5 19.9825V24.1665C5 29.6662 5 32.416 6.70855 34.1247C8.41708 35.8332 11.1669 35.8332 16.6667 35.8332H23.3333C28.833 35.8332 31.5828 35.8332 33.2915 34.1247C35 32.416 35 29.6662 35 24.1665V19.9825C35 17.1803 35 15.7794 34.4068 14.5666C33.8137 13.3538 32.7078 12.4936 30.496 10.7734L27.1627 8.18075C23.7218 5.50459 22.0015 4.1665 20 4.1665C17.9985 4.1665 16.2782 5.50459 12.8374 8.18075L9.50402 10.7734C7.29222 12.4936 6.18632 13.3538 5.59317 14.5666C5 15.7794 5 17.1803 5 19.9825Z" stroke={PURPLE} strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
    <path d="M28.333 29.1667V22.5" stroke={PURPLE} strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);
export const BulbIcon = () => (
  <svg width="28" height="28" viewBox="0 0 40 40" fill="none" xmlns="http://www.w3.org/2000/svg">
    <path d="M10.149 24.9986C9.51836 23.5809 9.16675 22.0038 9.16675 20.3418C9.16675 14.1692 14.017 9.16528 20.0001 9.16528C25.9832 9.16528 30.8334 14.1692 30.8334 20.3418C30.8334 22.0038 30.4818 23.5809 29.8511 24.9986" stroke={PURPLE} strokeWidth="3" strokeLinecap="round" />
    <path d="M20 3.33191V4.99858" stroke={PURPLE} strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
    <path d="M36.6667 19.9988H35" stroke={PURPLE} strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
    <path d="M4.99992 19.9988H3.33325" stroke={PURPLE} strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
    <path d="M31.784 8.21313L30.6055 9.39165" stroke={PURPLE} strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
    <path d="M9.39458 9.39324L8.21606 8.21472" stroke={PURPLE} strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
    <path d="M24.1951 32.1759C25.8791 31.6313 26.5544 30.0899 26.7444 28.5396C26.8011 28.0764 26.4201 27.6923 25.9534 27.6923L14.1282 27.6926C13.6455 27.6926 13.2579 28.1023 13.3155 28.5814C13.5016 30.1288 13.9713 31.2591 15.7558 32.1759M24.1951 32.1759C24.1951 32.1759 16.0496 32.1759 15.7558 32.1759M24.1951 32.1759C23.9926 35.4176 23.0564 36.7014 20.0114 36.6654C16.7544 36.7256 16.0051 35.1388 15.7558 32.1759" stroke={PURPLE} strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);
export const HandshakeIcon = () => (
  <svg width="28" height="28" viewBox="0 0 40 40" fill="none" xmlns="http://www.w3.org/2000/svg">
    <path d="M36.6663 11.2498H32.0182C31.0163 11.2498 30.5153 11.2498 30.043 11.1068C29.5707 10.9638 29.1538 10.6859 28.3202 10.1302C27.0698 9.29655 25.6433 8.34559 24.9347 8.13104C24.2262 7.9165 23.4747 7.9165 21.9718 7.9165C19.9282 7.9165 18.6108 7.9165 17.692 8.2971C16.7732 8.6777 16.0506 9.40029 14.6055 10.8454L13.3337 12.1172C13.008 12.4429 12.8451 12.6058 12.7446 12.7665C12.3719 13.3625 12.4132 14.1283 12.8478 14.6807C12.9651 14.8297 13.1445 14.9741 13.5033 15.2629C14.8296 16.3302 16.7417 16.2237 17.9427 15.0155L19.9997 12.9463H21.6663L31.6663 23.0058C32.5868 23.9318 32.5868 25.433 31.6663 26.359C30.7458 27.285 29.2535 27.285 28.333 26.359L27.4997 25.5206M22.4997 27.1973L24.1663 28.8738C25.0868 29.7998 26.5792 29.7998 27.4997 28.8738C28.4202 27.948 28.4202 26.4466 27.4997 25.5206L22.4997 20.491M19.1663 23.864L22.4997 27.1973C23.4202 28.1231 23.4202 29.6245 22.4997 30.5505C21.5792 31.4763 20.0868 31.4763 19.1663 30.5505L16.6663 28.0355M3.33301 24.5831H3.86457C5.24647 24.5831 5.93744 24.5831 6.55692 24.8435C7.17641 25.104 7.65992 25.5975 8.62696 26.5846L13.333 31.3888C14.2535 32.3146 15.7459 32.3146 16.6663 31.3888C17.5868 30.4628 17.5868 28.9615 16.6663 28.0355L15.833 27.1973" stroke={PURPLE} strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
    <path d="M36.6667 24.5835H32.5" stroke={PURPLE} strokeWidth="3" strokeLinecap="round" />
    <path d="M14.1663 11.25H3.33301" stroke={PURPLE} strokeWidth="3" strokeLinecap="round" />
  </svg>
);

// `nav`: the Meta and Rightmove seller pages' own How it works, Faq and
// Pricing (SellerInfo.tsx); every other page links to /stale-listings.
export const Header = ({ nav }: { nav?: SellerNav | null } = {}) => {
  const [menuOpen, setMenuOpen] = useState(false);
  const links = nav ?? { howItWorks: '/stale-listings', faq: '/stale-listings', pricing: '/stale-listings' };
  const onFaq = nav ? goToSection('faq') : undefined;
  const onHow = nav ? goToSection('how-it-works') : undefined;
  const here = typeof window === 'undefined' ? '' : window.location.pathname;
  const current = (href: string) => (nav && href.split('?')[0] === here ? 'slw-nav-current' : undefined);
  return (
    <header className="slw-header">
      <a href="/stale-listings" className="slw-logo-link"><img src="/stale-listings-prospect-logo.png" alt="Havlo StaleListings" className="slw-logo-mark" /></a>
      <nav className="slw-nav slw-noprint">
        <a href={links.howItWorks} onClick={onHow}>How it works</a>
        <a href={links.faq} onClick={onFaq}>Faq</a>
        <a href={links.pricing} className={current(links.pricing)}>Pricing</a>
      </nav>
      <button
        type="button"
        className="slw-burger slw-noprint"
        aria-label="Open menu"
        onClick={() => setMenuOpen((v) => !v)}
      >
        <span /><span /><span />
      </button>
      {menuOpen && (
        <nav className="slw-mobile-nav">
          <a href={links.howItWorks} onClick={(e) => { setMenuOpen(false); onHow?.(e); }}>How it works</a>
          <a href={links.faq} onClick={(e) => { setMenuOpen(false); onFaq?.(e); }}>Faq</a>
          <a href={links.pricing} className={current(links.pricing)}>Pricing</a>
        </nav>
      )}
    </header>
  );
};

// Wrapped in slw-noprint (same as Header's nav) so the full marketing
// footer - newsletter, socials, nav links, disclaimer - never shows up in
// the "Download PDF Report" print output, only on the live wizard pages.
export const Footer = () => (
  <div className="slw-noprint">
    <SiteFooter hideNewsletter />
  </div>
);

export const GoBack = ({ onClick }: { onClick: () => void }) => (
  <button type="button" className="slw-goback slw-noprint" onClick={onClick}>
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
      <path d="M11 17l-5-5 5-5M6 12h12" />
    </svg>
    Go Back
  </button>
);

/** On an agency's property pages: back to all the agency's listings. */
const BackToListings = ({ onClick }: { onClick: () => void }) => (
  <button type="button" className="slw-back-listings slw-noprint" onClick={onClick}>
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <rect x="3" y="4" width="7" height="7" rx="1.5" /><rect x="14" y="4" width="7" height="7" rx="1.5" />
      <rect x="3" y="14" width="7" height="7" rx="1.5" /><rect x="14" y="14" width="7" height="7" rx="1.5" />
    </svg>
    Back to all your listings
  </button>
);

// The ads landing pages start from a listing link rather than a letter's code.
const ADS_STEPPER_LABELS: Partial<Record<string, string>> = {
  landing: 'Add Listing Link',
  finding: 'Analysing Listing',
};

const Stepper = ({ step, ads }: { step: WizardStep; ads?: boolean }) => {
  const activeIndex = stepperIndexFor(step);
  const activeRef = useRef<HTMLLIElement | null>(null);

  // On narrow viewports the stepper scrolls horizontally instead of
  // wrapping (matches the mobile design, which shows the active step
  // centered with neighbours peeking at both edges) — without this, later
  // steps render off-screen to the right with no indication to scroll.
  useEffect(() => {
    activeRef.current?.scrollIntoView({ behavior: 'smooth', inline: 'center', block: 'nearest' });
  }, [activeIndex]);

  return (
    <div className="slw-stepper-wrap slw-noprint">
      <ol className="slw-stepper">
        {STEPPER_ITEMS.map((item, index) => (
          <li
            key={item.key}
            ref={index === activeIndex ? activeRef : undefined}
            className={
              index === activeIndex ? 'slw-step-active' : index < activeIndex ? 'slw-step-done' : ''
            }
          >
            <span>{(ads && ADS_STEPPER_LABELS[item.key]) || item.label}</span>
            {index < STEPPER_ITEMS.length - 1 && <i className="slw-step-sep" />}
          </li>
        ))}
      </ol>
    </div>
  );
};

export const Spinner = () => <div className="slw-spinner" />;

export const CheckIconGreen = () => (
  <svg width="18" height="18" viewBox="0 0 18 18" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <path d="M15 5L7 13L3.5 9.5" stroke="#16A34A" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);

// ── Step: Landing (Enter Property ID) ──────────────────────────────────────

const LandingStep = ({
  onSubmit,
  loading,
  error,
  heading,
  copy,
  form,
  discover,
  value,
  afterForm,
  beforeStats,
  afterValue,
  hideRating = false,
}: {
  onSubmit: (code: string) => void;
  loading: boolean;
  error: string;
  /** The /offer page: its limited-time price under the form, and the
   * recently-assessed strip above the stats and rating card. */
  afterForm?: ReactNode;
  beforeStats?: ReactNode;
  // The ads landing pages (AdsLanding.tsx) swap in their own heading, copy,
  // listing-link form, "What you'll discover" list and value section; the
  // rest of the page is shared.
  heading?: ReactNode;
  copy?: ReactNode;
  form?: ReactNode;
  discover?: string[];
  value?: { heading: ReactNode; cards: { title: string; text: string }[] };
  /** Straight after the three feature boxes (the seller pages' How it works). */
  afterValue?: ReactNode;
  /** The seller pages show their Trustpilot line instead of "Excellent ★★★★★". */
  hideRating?: boolean;
}) => {
  const [code, setCode] = useState('');
  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (code.trim()) onSubmit(code.trim());
  };
  const handleCodeChange = (value: string) => {
    const next = value.replace(/\D/g, '').slice(0, 4);
    setCode(next);
    if (next.length === 4 && !loading) {
      window.setTimeout(() => onSubmit(next), 80);
    }
  };
  return (
    <>
      <section className="slw-hero">
        <h1>
          {heading ?? (
            <>
              Your Property Has Been Analysed. See{' '}
              <span className="slw-accent">What Could Be Holding</span> Back Its Sale
            </>
          )}
        </h1>
        <p className="slw-hero-copy">
          {copy ?? (
            <>
              We analysed your property&rsquo;s market positioning, listing presentation and buyer
              appeal to identify potential barriers to sale — and the changes that could help.
            </>
          )}
        </p>
        {form ?? <form className="slw-id-form" onSubmit={handleSubmit}>
          <label className="slw-id-input">
            <svg width="16" height="16" viewBox="0 0 16 16" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
              <path d="M7.26562 7H9.23438L8.73438 9H6.76562L7.26562 7ZM14 3V13C14 13.2652 13.8946 13.5196 13.7071 13.7071C13.5196 13.8946 13.2652 14 13 14H3C2.73478 14 2.48043 13.8946 2.29289 13.7071C2.10536 13.5196 2 13.2652 2 13V3C2 2.73478 2.10536 2.48043 2.29289 2.29289C2.48043 2.10536 2.73478 2 3 2H13C13.2652 2 13.5196 2.10536 13.7071 2.29289C13.8946 2.48043 14 2.73478 14 3ZM13 6.5C13 6.36739 12.9473 6.24021 12.8536 6.14645C12.7598 6.05268 12.6326 6 12.5 6H10.5156L10.985 4.12125C11.0146 3.99351 10.9929 3.85926 10.9244 3.7474C10.856 3.63555 10.7464 3.55504 10.6192 3.52324C10.492 3.49144 10.3574 3.51088 10.2444 3.57738C10.1313 3.64388 10.049 3.7521 10.015 3.87875L9.48438 6H7.51562L7.985 4.12125C8.01462 3.99351 7.99287 3.85926 7.92445 3.7474C7.85602 3.63555 7.7464 3.55504 7.61919 3.52324C7.49198 3.49144 7.35737 3.51088 7.24436 3.57738C7.13135 3.64388 7.04898 3.7521 7.015 3.87875L6.48438 6H4C3.86739 6 3.74021 6.05268 3.64645 6.14645C3.55268 6.24021 3.5 6.36739 3.5 6.5C3.5 6.63261 3.55268 6.75979 3.64645 6.85355C3.74021 6.94732 3.86739 7 4 7H6.23438L5.73438 9H3.5C3.36739 9 3.24021 9.05268 3.14645 9.14645C3.05268 9.24021 3 9.36739 3 9.5C3 9.63261 3.05268 9.75979 3.14645 9.85355C3.24021 9.94732 3.36739 10 3.5 10H5.48438L5.015 11.8787C4.98286 12.0074 5.00313 12.1435 5.07134 12.2572C5.13956 12.3709 5.25013 12.4528 5.37875 12.485C5.41963 12.4952 5.46162 12.5002 5.50375 12.5C5.61514 12.4998 5.72329 12.4625 5.81104 12.3939C5.89879 12.3253 5.96111 12.2293 5.98812 12.1213L6.51562 10H8.48438L8.015 11.8787C7.98286 12.0074 8.00313 12.1435 8.07134 12.2572C8.13956 12.3709 8.25013 12.4528 8.37875 12.485C8.41842 12.4949 8.45913 12.4999 8.5 12.5C8.61139 12.4998 8.71954 12.4625 8.80729 12.3939C8.89504 12.3253 8.95736 12.2293 8.98438 12.1213L9.51562 10H12C12.1326 10 12.2598 9.94732 12.3536 9.85355C12.4473 9.75979 12.5 9.63261 12.5 9.5C12.5 9.36739 12.4473 9.24021 12.3536 9.14645C12.2598 9.05268 12.1326 9 12 9H9.76562L10.2656 7H12.5C12.6326 7 12.7598 6.94732 12.8536 6.85355C12.9473 6.75979 13 6.63261 13 6.5Z" fill="#333E48" />
            </svg>
            <input
              type="text"
              inputMode="numeric"
              autoComplete="one-time-code"
              placeholder="Enter property ID"
              value={code}
              maxLength={4}
              onChange={(e) => handleCodeChange(e.target.value)}
            />
          </label>
          <p className="slw-id-hint">
            <span className="slw-info-dot">i</span> Your code is unique to your property and can be found on the letter you received from Havlo.
          </p>
          {error && <p className="slw-error">{error}</p>}
          <button type="submit" className="slw-btn-black slw-id-submit" disabled={loading} aria-label="Find my property">
            {loading ? 'Searching…' : 'Find My Property'}
          </button>
        </form>}
        {afterForm}
        <h2 className="slw-discover-title">What you&rsquo;ll discover</h2>
        <ul className="slw-discover-grid">
          {discover ? (
            discover.map((item) => <li key={item}><CheckIconGreen /> <span>{item}</span></li>)
          ) : (
            <>
              <li><CheckIconGreen /> What&rsquo;s weakening your buyer appeal</li>
              <li><CheckIconGreen /> How you compare to competing listings</li>
              <li><CheckIconGreen /> Why it may have remained unsold</li>
              <li><CheckIconGreen /> Changes that could improve its chances</li>
              <li className="slw-discover-full"><CheckIconGreen /> A practical 30-day action plan</li>
            </>
          )}
        </ul>
      </section>
      {beforeStats}
      <div className="slw-hero-image">
        <div className="slw-hero-stats-card">
          <div className="slw-stats">
            <div><b>10K+</b><span>Listings<br />Analyzed</span></div>
            <div><b>91K+</b><span>Seller<br />Recommendations</span></div>
            <div><b>300+</b><span>Market Signals<br />Analyzed</span></div>
          </div>
          {!hideRating && (
          <div className="slw-rating">
            <span>Excellent</span>
            <span className="slw-trustpilot-stars" aria-hidden="true">
              {Array.from({ length: 5 }).map((_, i) => <i key={i}>★</i>)}
            </span>
            <b>Based on verified customer feedback</b>
          </div>
          )}
        </div>
      </div>
      {value ? (
        <section className="slw-value-section">
          <h2>{value.heading}</h2>
          <div className="slw-value-grid">
            {value.cards.map((card, i) => (
              <div key={card.title}>
                {[<HouseIcon key="h" />, <BulbIcon key="b" />, <HandshakeIcon key="s" />][i % 3]}
                <h3>{card.title}</h3>
                <p>{card.text}</p>
              </div>
            ))}
          </div>
        </section>
      ) : (
      <section className="slw-value-section">
        <h2>
          Homes that sit too long lose
          <br />
          buyer attention. Yours doesn&rsquo;t
          <br />
          have to.
        </h2>
        <div className="slw-value-grid">
          <div>
            <HouseIcon />
            <h3>Spot What Buyers Notice</h3>
            <p>Uncover the small issues that can reduce buyer interest and slow down your sale.</p>
          </div>
          <div>
            <BulbIcon />
            <h3>Smart Selling Insights</h3>
            <p>See exactly what&rsquo;s putting buyers off and what to fix first, based on how your listing performs against the market.</p>
          </div>
          <div>
            <HandshakeIcon />
            <h3>Works With Your Current Agent</h3>
            <p>Use our recommendations alongside your existing estate agent, no switching required.</p>
          </div>
        </div>
      </section>
      )}
      {afterValue}
    </>
  );
};

// ── Step: Finding Property (brief loading transition) ──────────────────────

const FindingStep = () => (
  <section className="slw-finding">
    <Spinner />
    <p>Finding your property…</p>
  </section>
);

// ── Step: No Property found ────────────────────────────────────────────────

const NotFoundStep = ({ onTryAgain }: { onTryAgain: () => void }) => (
  <section className="slw-not-found">
    <img src="/stale-listings/property-not-found.png" alt="" className="slw-not-found-illustration" />
    <h1>We couldn&rsquo;t find your property</h1>
    <p>Please check the Property ID on your Havlo letter and try again.</p>
    <button type="button" className="slw-btn-black" onClick={onTryAgain}>Try Again</button>
    <a href="mailto:myhavloservices@gmail.com" className="slw-help-link">Need help finding your Property ID?</a>
  </section>
);

// ── Step: Confirm Property ──────────────────────────────────────────────────
// The property found for their code, with the details form where a yes/no
// question used to be: submitting it is what opens the assessment.

const ConfirmStep = ({
  prospect,
  onSubmit,
  loading,
  error,
  initial,
}: {
  prospect: ProspectPreview;
  onSubmit: (fields: { full_name: string; email: string; mobile_number: string }) => void;
  loading: boolean;
  error: string;
  // Already known, e.g. from an ads visitor's "email me a reminder" request.
  initial?: { first_name?: string; email?: string };
}) => {
  const snapshot = prospect.listing_snapshot || {};
  const image = snapshot.image || (snapshot.images && snapshot.images[0]) || '';
  const totalFactors = totalFactorsFor(prospect);
  const [fullName, setFullName] = useState(initial?.first_name || '');
  const [email, setEmail] = useState(initial?.email || '');
  const [dialCode, setDialCode] = useState('+44');
  const [mobile, setMobile] = useState('');

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    onSubmit({
      full_name: fullName.trim(),
      email: email.trim(),
      mobile_number: `${dialCode} ${mobile.trim()}`.trim(),
    });
  };

  return (
    <section className="slw-confirm">
      <h1>{prospect.audience === 'agent' ? 'We Found Your Listing' : 'We Found Your Property'}</h1>
      <p className="slw-confirm-copy">
        {prospect.audience === 'agent'
          ? 'See what may be holding this listing back, with recommendations you can take to your vendor.'
          : 'See what may be holding your property back. Share our recommendations with your agent or implement them yourself.'}
      </p>
      <div className="slw-confirm-card">
        <div className="slw-confirm-image" style={image ? { backgroundImage: `url(${image})` } : undefined} />
        <div className="slw-confirm-details">
          <h2>{prospect.property_address}</h2>
          <div className="slw-confirm-price-row">
            {prospect.asking_price ? (
              <div>
                <div className="slw-confirm-price">{formatGbp(prospect.asking_price)}</div>
                <span className="slw-badge">Asking Price</span>
              </div>
            ) : null}
            <div className="slw-confirm-facts">
              {prospect.bedrooms ? (
                <span>
                  <svg width="20" height="20" viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg">
                    <path d="M29.3332 23.334H2.6665" stroke="#A409D2" strokeWidth="2.66667" strokeLinecap="round" strokeLinejoin="round" />
                    <path d="M29.3332 28V21.3333C29.3332 18.8192 29.3332 17.5621 28.5521 16.7811C27.771 16 26.514 16 23.9998 16H7.99984C5.48568 16 4.2286 16 3.44756 16.7811C2.6665 17.5621 2.6665 18.8192 2.6665 21.3333V28" stroke="#A409D2" strokeWidth="2.66667" strokeLinecap="round" strokeLinejoin="round" />
                    <path d="M14.6667 16V13.6179C14.6667 13.1103 14.5904 12.9405 14.1996 12.7405C13.386 12.3239 12.3982 12 11.3333 12C10.2685 12 9.28073 12.3239 8.467 12.7405C8.07628 12.9405 8 13.1103 8 13.6179V16" stroke="#A409D2" strokeWidth="2.66667" strokeLinecap="round" />
                    <path d="M24.0002 16V13.6179C24.0002 13.1103 23.9239 12.9405 23.5331 12.7405C22.7195 12.3239 21.7318 12 20.6668 12C19.6019 12 18.6142 12.3239 17.8006 12.7405C17.4098 12.9405 17.3335 13.1103 17.3335 13.6179V16" stroke="#A409D2" strokeWidth="2.66667" strokeLinecap="round" />
                    <path d="M28 16V9.81409C28 8.89191 28 8.43081 27.7439 7.99537C27.4876 7.55993 27.1227 7.33455 26.3925 6.88377C23.4492 5.06637 19.8657 4 16 4C12.1342 4 8.55085 5.06637 5.60744 6.88377C4.87739 7.33455 4.51236 7.55993 4.25617 7.99537C4 8.43081 4 8.89191 4 9.81409V16" stroke="#A409D2" strokeWidth="2.66667" strokeLinecap="round" />
                  </svg>
                  {prospect.bedrooms} Bedrooms
                </span>
              ) : null}
              {prospect.bathrooms ? (
                <span>
                  <svg width="20" height="20" viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg">
                    <path d="M25.3333 13.334H6.66667C5.19391 13.334 4 14.5279 4 16.0007C4 20.4189 7.58172 24.0007 12 24.0007H20C24.4183 24.0007 28 20.4189 28 16.0007C28 14.5279 26.8061 13.334 25.3333 13.334Z" stroke="#A409D2" strokeWidth="2.66667" strokeLinecap="round" strokeLinejoin="round" />
                    <path d="M6.6665 13.3327V8.66602C6.6665 7.56144 7.56193 6.66602 8.6665 6.66602C9.77108 6.66602 10.6665 7.56144 10.6665 8.66602V9.33268" stroke="#A409D2" strokeWidth="2.66667" strokeLinecap="round" strokeLinejoin="round" />
                    <path d="M9.33333 24L8 25.3333M22.6667 24L24 25.3333" stroke="#A409D2" strokeWidth="2.66667" strokeLinecap="round" strokeLinejoin="round" />
                  </svg>
                  {prospect.bathrooms} Bathrooms
                </span>
              ) : null}
            </div>
          </div>
          <div className="slw-confirm-signals">
            <div>
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z" />
                <path d="M12 9v4M12 17h.01" />
              </svg>
              {reportReady(prospect)
                ? <span>We found <b>{totalFactors} factors</b> that might be delaying the sale</span>
                : <span>We&rsquo;re checking the factors that might be delaying the sale</span>}
            </div>
            {prospect.reduced_date != null ? (
              <div>
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <circle cx="12" cy="12" r="9" />
                  <path d="M12 7v5l3 2" />
                </svg>
                {prospect.reduced_date ? (
                  <span>Price reduced on <b className="slw-days">{formatReducedDate(prospect.reduced_date)}</b></span>
                ) : (
                  <span>Price <b className="slw-days">recently reduced</b></span>
                )}
              </div>
            ) : prospect.listing_duration_days ? (
              <div>
                <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <circle cx="12" cy="12" r="9" />
                  <path d="M12 7v5l3 2" />
                </svg>
                <span><b className="slw-days">{prospect.listing_duration_days} days</b> on the market</span>
              </div>
            ) : null}
          </div>
          <form className="slw-details-form slw-confirm-form" onSubmit={handleSubmit}>
            <h3 className="slw-confirm-form-heading">Where should we send your assessment, and what should we call you?</h3>
            <label>
              Name
              <input type="text" placeholder="e.g John Doe" value={fullName} onChange={(e) => setFullName(e.target.value)} required />
            </label>
            <label>
              Email
              <input type="email" placeholder="name@email.com" value={email} onChange={(e) => setEmail(e.target.value)} required />
            </label>
            <label>
              Mobile Number
              <div className="slw-phone-input">
                <CountryCodeSelect value={dialCode} onChange={setDialCode} />
                <input type="tel" placeholder="0000 000 0000 .000" value={mobile} onChange={(e) => setMobile(e.target.value)} required />
              </div>
            </label>
            <p className="slw-consent">
              <span className="slw-info-dot">i</span> Your details help us personalise your assessment and send you your property
              insights. We may also contact you with recommendations relevant to your property.
            </p>
            {error && <p className="slw-error">{error}</p>}
            <button type="submit" className="slw-btn-black" disabled={loading}>
              {loading ? 'Saving…' : 'Reveal My Assessment'}
            </button>
          </form>
        </div>
      </div>
    </section>
  );
};

// comparable_sales now only ever holds HM Land Registry sales (the backend's
// report_comparable_rows), shown in their own "Comparable sold prices" card.
function soldComparablesFrom(comparableSales?: ComparableSale[]): SoldComparable[] {
  return (comparableSales || [])
    .filter((sale) => !sale.is_subject && sale.sold_price && sale.sold_date)
    .map((sale) => ({
      address: sale.address || '',
      property_type: sale.property_type || '',
      price: sale.sold_price as number,
      date: sale.sold_date as string,
    }));
}

// Older reports never generated thirty_day_plan either. action_plan is
// always present and already ordered URGENT -> HIGH -> MEDIUM, so bucket
// those same real actions into four weeks instead of showing an empty
// section — every word is still something the report actually said.
function deriveThirtyDayPlanFromActions(actions?: ReportAction[]): ThirtyDayPlanWeek[] {
  const list = (actions || []).filter((a) => a.title);
  if (!list.length) return [];
  const weekCount = Math.min(4, list.length);
  const weeks: ThirtyDayPlanWeek[] = [];
  // Distribute evenly across exactly weekCount weeks (never fewer): taking a
  // flat ceil(list.length / weekCount) per week only works when it divides
  // evenly - e.g. 6 actions over 4 weeks gives ceil(6/4)=2/week, which uses
  // up all 6 actions in 3 weeks and leaves week 4 with nothing to slice, so
  // it silently got dropped instead of shown. Recomputing the chunk size
  // from what's left before each week guarantees every week gets at least
  // one item.
  let idx = 0;
  for (let i = 0; i < weekCount; i++) {
    const remainingWeeks = weekCount - i;
    const take = Math.ceil((list.length - idx) / remainingWeeks);
    const chunk = list.slice(idx, idx + take);
    idx += take;
    weeks.push({ week: i + 1, title: chunk.map((a) => a.title).join(' and ') });
  }
  return weeks;
}

// ── Step: the report still being written ───────────────────────────────────
// The ads funnels write the report in the background after the listing link,
// while the visitor confirms the property and gives their details. A step
// that needs it (the preview, the review scan, payment) shows this until
// it's in, or a "Try again" if writing it failed.
const ReportPendingStep = ({
  failed,
  retrying,
  onRetry,
}: {
  failed: boolean;
  retrying: boolean;
  onRetry: () => void;
}) => (
  <section className="slw-finding slw-report-pending" aria-live="polite">
    {failed ? (
      <>
        <p><b>We couldn&rsquo;t finish your assessment just now.</b></p>
        <p>Something went wrong while we were preparing it. Please try again.</p>
        <button type="button" className="slw-btn-black" onClick={onRetry} disabled={retrying}>
          {retrying ? 'Trying again…' : 'Try again'}
        </button>
      </>
    ) : (
      <>
        <div className="slw-spinner" />
        <p>Finishing your assessment…</p>
        <small>It&rsquo;ll appear here by itself in a moment.</small>
      </>
    )}
  </section>
);

// ── Step: Assessment (locked preview) ──────────────────────────────────────

const LOCKED_FINDINGS = [
  { title: 'Recommended Pricing Range', description: 'See the optimal price range for your market.' },
  { title: 'Detailed Competitor Analysis', description: 'Understand how your listing compares.' },
  { title: 'Buyer Perception Analysis', description: 'See how buyers may perceive your property online.' },
  { title: 'Listing Performance Analysis', description: 'A full review of your portal performance and visibility.' },
  { title: 'Photography Assessment', description: 'In-depth review with examples.' },
  { title: '30-Day Action Plan', description: 'A step-by-step plan to improve buyer interest.' },
  { title: 'Property Positioning Strategy', description: 'How to position your property for the right buyers.' },
  { title: 'Recommended Changes', description: 'Practical recommendations you can share with your agent or implement yourself.' },
];

// The Assessment page's headline count ("We've identified N potential
// factors"); Confirm Property quotes the same number.
const totalFactorsFor = (prospect: ProspectPreview) =>
  prospect.preview?.version === 2
    ? (prospect.preview?.total_factors ?? 20)
    : (prospect.preview?.key_issues || []).length + LOCKED_FINDINGS.length;

// A short label for a 20-factor verdict (version 2 preview and full report).
const VERDICT_TAG: Record<string, { label: string; className: string }> = {
  problem: { label: 'Problem', className: 'slw-tag-problem' },
  working_well: { label: 'Working well', className: 'slw-tag-good' },
  check_with_agent: { label: 'Check with your agent', className: 'slw-tag-check' },
};

// Problems first, then check-with-agent, then working-well, on the full report.
const V2_VERDICT_ORDER = ['problem', 'check_with_agent', 'working_well'];

// A problem factor as a 30-day-plan task (mirrors listing_monitor.FACTOR_TASKS).
const PLAN_TASK: Record<string, string> = {
  visibility: 'Move to the next search price step',
  asking_price: 'Get evidence for your asking price',
  pricing_range: 'Agree your price plan and its trigger',
  comparable_sold: 'Get sales of homes like yours',
  active_competition: "Check your price against what's for sale",
  buyer_demand: 'Review buyer demand with your agent',
  time_on_market: 'Reset the listing',
  reduction_history: 'Decide your next price move',
  photography: 'Fix the photos, starting with the lead image',
  description: 'Fill the gaps in your description',
  floor_plan: 'Add or improve the floor plan',
  positioning: 'Lead with your best features',
  target_buyer: 'Aim the marketing at the right buyers',
  buyer_objections: "Answer buyers' doubts before they view",
  agent_marketing: 'Upgrade the marketing',
  condition_readiness: 'Gather your sale paperwork now',
  affordability: "Make the price work for buyers' budgets",
  net_proceeds: "Work out what you'll walk away with",
};

const FULL_REPORT_INCLUDES = [
  'Detailed property analysis', 'Pricing analysis', 'Comparable property analysis',
  'Local competition', 'Listing assessment', 'Buyer appeal analysis',
  'Photography and presentation assessment', 'Key issues affecting the listing',
  'Recommended improvements', 'Recommended positioning', '30-day action plan',
  'Supporting data and evidence',
];

// "Prepared specifically for <address>." under the unlock and pay buttons.
const PreparedFor = ({ address }: { address: string }) => (
  <p className="slw-prepared-for">
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z" />
      <path d="m9 12 2 2 4-4" />
    </svg>
    <span>Prepared specifically for <b>{address.replace(/\.$/, '')}</b>.</span>
  </p>
);

const SoldComparablesCard = ({ access }: { access: { token?: string; code?: string } }) => {
  const [state, setState] = useState<{ loading: boolean; sales: SoldComparable[]; attribution: string | null }>({
    loading: true, sales: [], attribution: null,
  });
  useEffect(() => {
    if (!access.token && !access.code) return;
    let cancelled = false;
    getProspectComparables(access)
      .then((res) => { if (!cancelled) setState({ loading: false, sales: res.sales || [], attribution: res.attribution ?? null }); })
      .catch(() => { if (!cancelled) setState({ loading: false, sales: [], attribution: null }); });
    return () => { cancelled = true; };
  }, [access.token, access.code]);
  if (!state.loading && state.sales.length === 0) return null;
  return <SoldPricesList sales={state.sales} attribution={state.attribution} loading={state.loading} />;
};

const LockIcon = ({ size = 16 }: { size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><rect x="5" y="11" width="14" height="9" rx="2" /><path d="M8 11V7a4 4 0 0 1 8 0v4" /></svg>
);

// The Tawk chat bubble sits where the pay bar is, so it's hidden for the
// assessment step and shown again when the step closes. Tawk may still be
// loading when the step opens, hence also hiding it from its onLoad.
type TawkApi = { hideWidget?: () => void; showWidget?: () => void; onLoad?: (...args: unknown[]) => void };

export function useHideChatWidget() {
  useEffect(() => {
    const w = window as unknown as { Tawk_API?: TawkApi };
    const api: TawkApi = (w.Tawk_API = w.Tawk_API || {});
    let hidden = true;
    const hide = () => { try { api.hideWidget?.(); } catch { /* not ready */ } };
    const previousOnLoad = api.onLoad;
    api.onLoad = (...args: unknown[]) => {
      previousOnLoad?.(...args);
      if (hidden) hide();
    };
    hide();
    return () => {
      hidden = false;
      api.onLoad = previousOnLoad;
      try { api.showWidget?.(); } catch { /* not ready */ }
    };
  }, []);
}

// The same, for a step that only sometimes hides it (/assess/seller's checkout,
// whose floating pay button the bubble would cover).
const HideChatWidget = () => {
  useHideChatWidget();
  return null;
};

// Pinned to the bottom of the screen for the whole assessment step, so the
// way to pay is always one tap away however far down they've read.
// A limited-time offer price (the /offer page's £59): the usual price
// crossed out before it, and an offer badge. Plain price for everyone else.
const offerWasPrice = (prospect: ProspectPreview): number | null => {
  const was = prospect.offer_was_price;
  return was && was > prospectPrice(prospect) ? was : null;
};

const OfferPrice = ({ prospect }: { prospect: ProspectPreview }) => {
  const was = offerWasPrice(prospect);
  return (
    <>
      {was ? <><s className="slw-was-price">{formatGbp(was)}</s>{' '}</> : null}
      {formatGbp(prospectPrice(prospect))}
    </>
  );
};

const OfferPill = ({ prospect, save = false }: { prospect: ProspectPreview; save?: boolean }) => {
  const was = offerWasPrice(prospect);
  if (!was) return null;
  return (
    <span className="slw-offer-pill">
      Limited-time offer{save ? <> &middot; save {formatGbp(was - prospectPrice(prospect))}</> : null}
    </span>
  );
};

const StickyPayBar = ({ price, offer, locked, address, onUnlock, expert = false }: {
  price: ReactNode; offer?: ReactNode; locked: number; address: string; onUnlock: () => void; expert?: boolean;
}) => (
  <div className="slw-paybar">
    <div className="slw-paybar-inner">
      <div className="slw-paybar-copy">
        <LockIcon />
        <span><b>{locked} findings locked</b><span className="slw-paybar-address"> &middot; {address}</span></span>
      </div>
      <div className="slw-paybar-cta">
        {offer}
        <button type="button" className="slw-btn-pay" onClick={onUnlock}>
          <span className="slw-paybar-long">{expert ? 'Get Expert Review & Recommendation' : 'View Full Assessment'} &ndash; {price}</span>
          <span className="slw-paybar-short">{expert ? 'Get Expert Review' : 'Unlock full report'} &ndash; {price}</span>
        </button>
      </div>
    </div>
  </div>
);

// The /offer page sells an expert-reviewed report: who reviews it, how
// soon, and how it arrives (Nov 2026 brief: "for them to see that it's a
// human assessment").
const ExpertReviewBanner = ({ hours = 72 }: { hours?: number }) => (
  <div className="slw-expert-banner">
    <span className="slw-expert-icon" aria-hidden="true">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
        <circle cx="9" cy="8" r="3.2" />
        <path d="M3 19.5v-.8A4.7 4.7 0 0 1 7.7 14h2.6a4.7 4.7 0 0 1 4.7 4.7v.8" />
        <circle cx="17" cy="9.5" r="2.5" />
        <path d="M16.2 14.1h1.4a3.9 3.9 0 0 1 3.9 3.9v1.5" />
      </svg>
    </span>
    <div className="slw-expert-copy">
      <p>
        <b>Our team of listing intelligence experts</b> will review your listing and share the factors identified and how
        to improve them. Our report can be shared with your agent.
      </p>
      <div className="slw-expert-chips">
        <span>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <rect x="3" y="4.5" width="18" height="16" rx="2.5" /><path d="M3 9.5h18M8 2.5v4M16 2.5v4" />
            <path d="M7.5 13.5h.01M12 13.5h.01M16.5 13.5h.01M7.5 17h.01M12 17h.01" />
          </svg>
          Expert review in <b>{hours} hours</b>
        </span>
        <span>
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <rect x="2.5" y="5" width="19" height="14" rx="2.5" /><path d="m3 6.5 9 6.5 9-6.5" />
          </svg>
          Report delivered by email
        </span>
      </div>
    </div>
  </div>
);

const AssessmentStep = ({
  prospect,
  access,
  onUnlock,
  expert = false,
}: {
  prospect: ProspectPreview;
  access: { token?: string; code?: string };
  onUnlock: () => void;
  /** The /offer page: an expert-reviewed report (ExpertReviewBanner, the
   * views line, "Get Expert Review & Recommendation"). */
  expert?: boolean;
}) => {
  const snapshot = prospect.listing_snapshot || {};
  const image = snapshot.image || (snapshot.images && snapshot.images[0]) || '';
  const preview = prospect.preview || {};
  const isV2 = preview.version === 2;
  const revealed = isV2
    ? (preview.revealed || []).map((f) => ({
        title: f.name, description: f.found, verdict: f.verdict, icon: undefined as string | undefined,
        _photo_verified: f.key === 'photography' && f.verdict !== 'check_with_agent',
      }))
    : (preview.key_issues || []);
  const lockedList = isV2
    ? (preview.locked || []).map((f) => ({ title: f.name || '', description: f.subtext || '' }))
    : LOCKED_FINDINGS;
  const totalFactors = totalFactorsFor(prospect);
  const price = <OfferPrice prospect={prospect} />;
  useHideChatWidget();

  return (
    <section className="slw-assessment">
      <h1>Your Havlo property assessment</h1>
      <div className="slw-assess-top">
        <div className="slw-assess-property">
          <div className="slw-assess-image" style={image ? { backgroundImage: `url(${image})` } : undefined} />
          <div className="slw-assess-property-info">
            <h2>{prospect.property_address}</h2>
            <div className="slw-assess-facts">
              <div><span>Asking Price</span><b className="slw-accent">{formatGbp(prospect.asking_price)}</b></div>
              {prospect.reduced_date != null ? (
                <div><span>Date Reduced</span><b className="slw-fact-date slw-hl">{formatReducedDate(prospect.reduced_date)}</b></div>
              ) : (
                <div><span>Days on Market</span><b className="slw-hl">{prospect.listing_duration_days ?? '—'} days</b></div>
              )}
            </div>
            {expert && <ViewsNotice className="slw-views-notice-assess" />}
          </div>
        </div>
        <div className="slw-assess-gauge-card">
          <SaleabilityGauge score={preview.overall_score ?? 50} />
          <b>Property Saleability Score</b>
          <p>Our assessment identified several factors that may be affecting your property&rsquo;s ability to attract and convert buyers.</p>
          <OfferPill prospect={prospect} />
          <button type="button" className="slw-btn-pay slw-gauge-pay" onClick={onUnlock}>See all {totalFactors} factors &ndash; {price}</button>
        </div>
      </div>

      <h2 className="slw-assess-heading">We&rsquo;ve identified {totalFactors} potential factors</h2>
      {expert ? (
        <ExpertReviewBanner />
      ) : (
        <p className="slw-assess-subheading"><span className="slw-hl">{revealed.length}</span> revealed &middot; <span className="slw-hl">{lockedList.length}</span> remain locked in your full report.</p>
      )}

      <div className="slw-assess-findings-grid">
        <div>
          <h3 className="slw-accent">{revealed.length} findings revealed</h3>
          {revealed.map((finding, i) => (
            <div className="slw-finding-card" key={i}>
              <span className="slw-finding-icon">{FINDING_ICONS[finding.icon || 'timing'] || '●'}</span>
              <div>
                <b>{finding.title}</b>
                {(() => { const v = (finding as { verdict?: string }).verdict; return v && VERDICT_TAG[v] ? (
                  <span className={`slw-verdict-tag ${VERDICT_TAG[v].className}`}>{VERDICT_TAG[v].label}</span>
                ) : null; })()}
                {finding._photo_verified && (
                  <span className="slw-photo-badge">
                    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/></svg>
                    Based on your photos
                  </span>
                )}
                <ExpandableText text={finding.description} maxChars={150} />
              </div>
            </div>
          ))}
        </div>
        <div>
          <div className="slw-locked-head">
            <h3>{lockedList.length} findings locked</h3>
            <span className="slw-locked-unlock-wrap">
              <OfferPill prospect={prospect} />
              <button type="button" className="slw-locked-unlock" onClick={onUnlock}>Unlock all &ndash; {price} &rarr;</button>
            </span>
          </div>
          <div className="slw-locked-grid">
            {lockedList.map((finding) => (
              <button type="button" className="slw-locked-card slw-locked-card-btn" key={finding.title} onClick={onUnlock}>
                <LockIcon />
                <div className="slw-locked-text">
                  <span className="slw-locked-title">{finding.title}</span>
                  <span className="slw-locked-desc">{finding.description}</span>
                </div>
                <span className="slw-locked-cta">Unlock &rarr;</span>
              </button>
            ))}
          </div>
          <div className="slw-rating">
            <span>Excellent</span>
            <span className="slw-trustpilot-stars" aria-hidden="true">
              {Array.from({ length: 5 }).map((_, i) => <i key={i}>★</i>)}
            </span>
            <b>Based on verified customer feedback</b>
          </div>
        </div>
      </div>

      <div className="slw-agent-note">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <circle cx="7.5" cy="6.5" r="3" />
          <circle cx="16.5" cy="8.5" r="2.4" />
          <path d="M2.5 20.5v-1.6a4.4 4.4 0 0 1 4.4-4.4h1.2a4.4 4.4 0 0 1 4.4 4.4v1.6z" />
          <path d="M13.4 14.6a4 4 0 0 1 2.3-.7h1.6a4.2 4.2 0 0 1 4.2 4.2v2.4h-9" />
        </svg>
        {prospect.audience === 'agent' ? (
          <div>
            <h3>Take it to your vendor.</h3>
            <p>An independent view of why this listing has stalled and what could move it &mdash; evidence to back up the changes you recommend in your next conversation with the vendor.</p>
          </div>
        ) : (
          <div>
            <h3>Keep your estate agent.</h3>
            <p>Havlo works alongside your existing agent &mdash; not instead of them. Share your assessment and recommendations with your agent, or implement the changes yourself.</p>
          </div>
        )}
      </div>

      {prospect.audience === 'agent' && <AgentTeaser access={access} onUnlock={onUnlock} reducedDate={prospect.reduced_date} />}

      <div className="slw-unlock-cta">
        <div className="slw-unlock-cta-copy">
          <div className="slw-market-alert">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <circle cx="12" cy="13" r="8" />
              <path d="M12 9v4l2 2M5 3 2 6M22 6l-3-3M6.4 18.7 4 21M17.6 18.7 20 21" />
            </svg>
            <div>
              <strong>Your property is currently on the market.</strong>
              <p>The sooner you understand what&rsquo;s potentially limiting buyer appeal, the sooner you and your agent can decide which changes are worth making.</p>
            </div>
          </div>
          <SoldComparablesCard access={access} />
          <h2>Unlock the complete assessment for your property</h2>
          <p>You&rsquo;ve seen <b className="slw-hl">{revealed.length}</b> of the <b className="slw-hl">{totalFactors}</b> potential factors we&rsquo;ve identified. Unlock the remaining findings, recommendations and your step-by-step action plan.</p>
          <div className="slw-price-box">
            <OfferPill prospect={prospect} save />
            <button type="button" className="slw-btn-pay slw-btn-pay-lg" onClick={onUnlock}>
              {expert ? 'Get Expert Review & Recommendation' : 'View Full Assessment'} &ndash; {price}
            </button>
          </div>
          <PreparedFor address={prospect.property_address} />
        </div>
        <div className="slw-unlock-cta-includes">
          <b>Full report includes</b>
          <ul>
            {FULL_REPORT_INCLUDES.map((item) => (
              <li key={item}>
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4.5 12.5l5 5L19.5 7" /></svg>
                {item}
              </li>
            ))}
          </ul>
          <div className="slw-report-callout">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M14 2.5H7A2.5 2.5 0 0 0 4.5 5v14A2.5 2.5 0 0 0 7 21.5h10a2.5 2.5 0 0 0 2.5-2.5V8z" />
              <path d="M14 2.5V8h5.5" />
              <path d="M8.5 9h2M8.5 12.5h7M8.5 16h7" />
            </svg>
            <div>
              <strong>A detailed, actionable report</strong>
              <p>Practical recommendations so you can make informed decisions and help attract the right buyers.</p>
            </div>
          </div>
        </div>
      </div>

      <StickyPayBar price={price} offer={<OfferPill prospect={prospect} save />} locked={lockedList.length} address={prospect.property_address} onUnlock={onUnlock} expert={expert} />
    </section>
  );
};

const FINDING_ICONS: Record<string, string> = {
  price: '£', photos: '📷', description: '✏️', location: '📍', marketing: '●', condition: '🏠', timing: '⏱',
};

// ── Step: Payment ───────────────────────────────────────────────────────────

const CardMethodIcon = () => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke={PURPLE} strokeWidth="1.8"><rect x="2" y="5" width="20" height="14" rx="2.5" /><path d="M2 10h20" /><path d="M6 15h4" /></svg>
);
const BankMethodIcon = () => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke={PURPLE} strokeWidth="1.8"><path d="M3 10l9-6 9 6" /><path d="M4 10v9M9 10v9M15 10v9M20 10v9" /><path d="M2 21h20" /></svg>
);
const PromoMethodIcon = () => (
  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke={PURPLE} strokeWidth="1.8"><path d="M20.5 12.79V6a1 1 0 0 0-1-1h-6.79a1 1 0 0 0-.7.29l-8 8a1 1 0 0 0 0 1.42l6.79 6.79a1 1 0 0 0 1.42 0l8-8a1 1 0 0 0 .28-.71z" /><circle cx="16" cy="8" r="1.4" fill={PURPLE} stroke="none" /></svg>
);

// ── The /assess/seller checkout's reassurance (£79 from Nov 19 2026) ──────
// A money-back guarantee, how many listings Havlo has assessed
// (recent_assessments.listings_assessed, hidden while it's small) and a
// page from a real report (The Coppice, Poynton: Rightmove 174771671, the
// agent's name and the postcode taken out).
const MIN_ASSESSED_SHOWN = 50;
const SAMPLE_PAGE = '/sample-report/three-actions.webp';

const ListingsAssessed = () => {
  const [label, setLabel] = useState<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    fetch(`${API_BASE}/stale-listings/assess/listings-assessed`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { if (!cancelled && d && d.count >= MIN_ASSESSED_SHOWN) setLabel(d.label); })
      .catch(() => { /* no count: the page reads fine without it */ });
    return () => { cancelled = true; };
  }, []);
  if (!label) return null;
  return (
    <p className="slw-sellers-count">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <path d="M3 10.5 12 3l9 7.5" /><path d="M5 9v11h14V9" /><path d="m9 14.5 2 2 4-4" />
      </svg>
      {/* Listings, not sellers: most were found by our own searches. */}
      <span>Join <b>6,000+ sellers</b> who've checked their property listings with Havlo.</span>
    </p>
  );
};

const MoneyBackGuarantee = () => (
  <div className="slw-guarantee">
    <span className="slw-guarantee-icon" aria-hidden="true">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z" />
        <path d="M9.5 12.5h5M12 10v5" />
      </svg>
    </span>
    <div>
      <b>Money-back guarantee</b>
      {/* The design's wording (Dec 2026), as on the seller pages and pricing page. */}
      <p>If your full report doesn&rsquo;t find at least two issues holding your listing back, you get every penny back.</p>
    </div>
  </div>
);

const SampleReportPage = () => {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open]);
  const alt = 'A page from a real Havlo report: "Your three most important actions", on repositioning the asking price, refreshing the advert and floor plan, and finding where buyers are dropping out.';
  return (
    <figure className="slw-sample">
      <figcaption>
        <b>See what you&rsquo;ll get</b>
        <span>A page from a real Havlo report on a 4-bed detached house in Poynton, Cheshire (the agent&rsquo;s name removed).</span>
      </figcaption>
      <button type="button" className="slw-sample-page" onClick={() => setOpen(true)} aria-label="Enlarge the sample report page">
        <img src={SAMPLE_PAGE} alt={alt} width={1200} height={957} loading="lazy" />
        <span className="slw-sample-zoom-hint">Tap to enlarge</span>
      </button>
      {open && (
        <div className="slw-sample-overlay" role="dialog" aria-modal="true" aria-label="Sample report page" onClick={() => setOpen(false)}>
          <img src={SAMPLE_PAGE} alt={alt} />
          <button type="button" className="slw-sample-close" onClick={() => setOpen(false)}>Close</button>
        </div>
      )}
    </figure>
  );
};

const PaymentStep = ({
  prospect,
  onPayCard,
  onPayBankTransfer,
  onApplyPromo,
  bankDetails,
  loading,
  error,
  expert = false,
  reassure = false,
  guarantee = false,
  codeLink = false,
  extras = [],
}: {
  /** The /offer page's expert-reviewed report: say so, and when it comes. */
  expert?: boolean;
  /** /assess/seller: the money-back guarantee, listings-assessed count and sample page. */
  reassure?: boolean;
  /** The money-back guarantee on its own: /rm/seller's checkout (Dec 2026). */
  guarantee?: boolean;
  /** Add-ons bought with the report (the seller pages' packages, SellerFunnel.tsx). */
  extras?: { label: string; amount: number }[];
  /** /assess/seller and /assess/campaign (the marketing team, Dec 2026): no
   * promo-code box beside Card, which sent people looking for a code before
   * paying. A small "Have a code?" link opens a screen of its own for it. */
  codeLink?: boolean;
  prospect: ProspectPreview;
  onPayCard: () => void;
  onPayBankTransfer: () => void;
  onApplyPromo: (code: string) => void;
  bankDetails: { reference: string; accountName: string; accountNumber: string; bankName: string } | null;
  loading: boolean;
  error: string;
}) => {
  const [method, setMethod] = useState<'card' | 'promo'>('card');
  const [promoCode, setPromoCode] = useState('');
  const [codeScreen, setCodeScreen] = useState(false);
  const snapshot = prospect.listing_snapshot || {};
  const image = snapshot.image || (snapshot.images && snapshot.images[0]) || '';
  const reportPrice = prospectPrice(prospect);
  // The package's total: the report plus any add-ons chosen with it.
  const price = reportPrice + extras.reduce((sum, line) => sum + line.amount, 0);

  const handlePayClick = () => {
    if (method === 'card') onPayCard();
    else if (promoCode.trim()) onApplyPromo(promoCode.trim());
  };
  const payDisabled = loading || (method === 'promo' && !promoCode.trim());
  const payLabel = loading
    ? 'Processing…'
    : method === 'card'
      ? `Pay ${formatGbp(price)} & ${expert ? 'Get My Expert Review' : 'View My Report'}`
      : `Apply Code & ${expert ? 'Get My Expert Review' : 'View My Report'}`;

  // /assess/seller on a phone: a floating pay button (as on the assessment
  // step) while the real one is off screen, so it's never two at once.
  const payButtonRef = useRef<HTMLButtonElement>(null);
  const [payButtonSeen, setPayButtonSeen] = useState(true);
  useEffect(() => {
    const button = payButtonRef.current;
    if (!reassure || !button || typeof IntersectionObserver === 'undefined') return;
    const observer = new IntersectionObserver(([entry]) => setPayButtonSeen(entry.isIntersecting), { threshold: 0.5 });
    observer.observe(button);
    return () => observer.disconnect();
  }, [reassure, bankDetails, codeScreen]);

  // Each screen starts at the top, like the wizard's steps.
  const firstRender = useRef(true);
  useEffect(() => {
    if (firstRender.current) { firstRender.current = false; return; }
    window.scrollTo(0, 0);
  }, [codeScreen]);

  if (codeLink && codeScreen && !bankDetails) {
    const applyCode = (e: FormEvent) => {
      e.preventDefault();
      if (promoCode.trim() && !loading) onApplyPromo(promoCode.trim());
    };
    return (
      <section className="slw-payment slw-code-page">
        {reassure && <HideChatWidget />}
        <h1>Enter your promo code</h1>
        <p className="slw-code-lead">Your code unlocks the full property assessment for {prospect.property_address}.</p>
        {extras.length > 0 && (
          <p className="slw-code-lead">A code covers the assessment. You can add the Listing Rewrite or Relaunch Strategy once your report is open.</p>
        )}
        <form className="slw-code-card" onSubmit={applyCode}>
          <label htmlFor="slw-code-input">Promo code</label>
          <div className="slw-method slw-method-active">
            <span className="slw-method-icon"><PromoMethodIcon /></span>
            <input
              id="slw-code-input"
              type="text"
              className="slw-promo-inline-input"
              placeholder="Enter promo code"
              value={promoCode}
              onChange={(e) => setPromoCode(e.target.value.toUpperCase())}
              autoCapitalize="characters"
              autoComplete="off"
              autoFocus
            />
          </div>
          {error && <p className="slw-error">{error}</p>}
          <button type="submit" className="slw-btn-black slw-pay-btn" disabled={loading || !promoCode.trim()}>
            {loading ? 'Processing…' : `Apply Code & ${expert ? 'Get My Expert Review' : 'View My Report'}`}
          </button>
          <button type="button" className="slw-code-back" onClick={() => setCodeScreen(false)}>
            &larr; Back to card payment
          </button>
        </form>
      </section>
    );
  }

  return (
    <section className="slw-payment">
      <h1 className={reassure ? 'slw-payment-h1-tight' : undefined}>Unlock your full property assessment</h1>
      {reassure && <ListingsAssessed />}
      {reassure && <HideChatWidget />}
      <div className="slw-payment-grid">
        <div className="slw-payment-methods">
          <b>Select a payment method to continue.</b>
          <button type="button" className={`slw-method ${method === 'card' ? 'slw-method-active' : ''}`} onClick={() => setMethod('card')}>
            <span className="slw-method-icon"><CardMethodIcon /></span>
            <span><b>Card</b><small>Visa, Amex, MasterCard, Verve</small></span>
          </button>
          {codeLink ? (
            <button type="button" className="slw-code-link" onClick={() => { setMethod('card'); setCodeScreen(true); }}>
              Have a code?
            </button>
          ) : method === 'promo' ? (
            // Selecting Promo Code transforms this card in place into the
            // input, rather than adding a separate field below it.
            <div className="slw-method slw-method-active">
              <span className="slw-method-icon"><PromoMethodIcon /></span>
              <input
                type="text"
                className="slw-promo-inline-input"
                placeholder="Enter promo code"
                value={promoCode}
                onChange={(e) => setPromoCode(e.target.value.toUpperCase())}
                autoCapitalize="characters"
                autoFocus
              />
            </div>
          ) : (
            <button type="button" className="slw-method" onClick={() => setMethod('promo')}>
              <span className="slw-method-icon"><PromoMethodIcon /></span>
              <span><b>Promo Code</b><small>Have a code? Redeem it here</small></span>
            </button>
          )}
        </div>
        <div className="slw-payment-summary">
          <div className="slw-payment-image" style={image ? { backgroundImage: `url(${image})` } : undefined} />
          <h2>{prospect.property_address}</h2>
          <div className="slw-payment-breakdown">
            <OfferPill prospect={prospect} save />
            <div><span>{expert ? 'Expert Review & Recommendation' : 'Havlo Property Assessment'}</span><b><OfferPrice prospect={prospect} /></b></div>
            {extras.map((line) => (
              <div key={line.label}><span>{line.label}</span><b>{line.amount < 0 ? `\u2212${formatGbp(-line.amount)}` : formatGbp(line.amount)}</b></div>
            ))}
            <div className="slw-payment-total"><span>Total due today</span><b>{formatGbp(price)}</b></div>
            {/* Right under the total, where people decide (the marketing team, Dec 2026). */}
            {(reassure || guarantee) && <MoneyBackGuarantee />}
            {guarantee && <TrustpilotLine stacked />}
          </div>
        </div>
      </div>

      {bankDetails ? (
        <div className="slw-bank-details">
          <b>Bank transfer details</b>
          <p>Transfer {formatGbp(price)} using the details below, including the reference &mdash; your report unlocks once we confirm the payment.</p>
          <div className="slw-bank-details-grid">
            <div><span>Account Name</span><b>{bankDetails.accountName}</b></div>
            <div><span>Account Number</span><b>{bankDetails.accountNumber}</b></div>
            <div><span>Bank</span><b>{bankDetails.bankName}</b></div>
            <div><span>Reference (required)</span><b>{bankDetails.reference}</b></div>
          </div>
        </div>
      ) : (
        <>
          {error && <p className="slw-error">{error}</p>}
          <button
            ref={payButtonRef}
            type="button"
            className="slw-btn-black slw-pay-btn"
            disabled={payDisabled}
            onClick={handlePayClick}
          >
            {payLabel}
          </button>
          {reassure && !payButtonSeen && (
            <div className="slw-paybar slw-checkout-paybar">
              <div className="slw-paybar-inner">
                <div className="slw-paybar-cta">
                  <button type="button" className="slw-btn-pay" disabled={payDisabled} onClick={handlePayClick}>{payLabel}</button>
                </div>
              </div>
            </div>
          )}
          {expert && (
            <p className="slw-expert-pay-note">
              A Havlo listing expert reviews your property and emails your report and recommendations within 72 hours.
            </p>
          )}
          {reassure && <div className="slw-checkout-strip"><RecentAssessmentsStrip wide /></div>}
          <PreparedFor address={prospect.property_address} />
          {reassure && <SampleReportPage />}
        </>
      )}
    </section>
  );
};

// ── Step: Success ───────────────────────────────────────────────────────────

const SuccessStep = ({
  prospect,
  onViewReport,
  onDownloadPdf,
  onOpenDashboard,
  error,
  pdfBusy = false,
}: {
  prospect: ProspectPreview;
  onViewReport: () => void;
  onDownloadPdf: () => void;
  onOpenDashboard: () => void;
  error?: string;
  pdfBusy?: boolean;
}) => (
  <section className="slw-success">
    <svg className="slw-success-check" width="80" height="80" viewBox="0 0 80 80" fill="none">
      <path
        d="M40 4l4.7 6.2 7.4-2.6 2.4 7.5 7.8.4-.4 7.8 7.5 2.4-2.6 7.4L73 40l-6.2 4.7 2.6 7.4-7.5 2.4-.4 7.8-7.8-.4-2.4 7.5-7.4-2.6L40 73l-4.7-6.2-7.4 2.6-2.4-7.5-7.8-.4.4-7.8-7.5-2.4 2.6-7.4L4 40l6.2-4.7-2.6-7.4 7.5-2.4.4-7.8 7.8.4 2.4-7.5 7.4 2.6L40 4z"
        fill="#d1fae5"
      />
      <path d="M27 41l9 9 17-17" stroke="#059669" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
    <h1>{prospect.audience === 'agent' ? 'Your agent report is ready' : 'Your full assessment is ready'}</h1>
    <p>
      {prospect.audience === 'agent'
        ? <>The full agent report for {prospect.property_address} has been unlocked.</>
        : <>Your complete Havlo Property Assessment for {prospect.property_address} has been unlocked.</>}
    </p>
    <button type="button" className="slw-btn-black" onClick={onViewReport}>
      {prospect.audience === 'agent' ? 'View the Agent Report' : 'View My Property Assessment Report'}
    </button>
    <button type="button" className="slw-btn-outline" onClick={onOpenDashboard}>
      {(() => {
        const days = prospect.preview?.version === 2 ? 30 : 90;
        return prospect.audience === 'agent' ? `Open the ${days}-Day Instruction Watch` : `Open my ${days}-Day Listing Dashboard`;
      })()}
    </button>
    {prospect.preview?.version === 2 && (
      <p className="slw-success-note">
        {prospect.audience === 'agent'
          ? 'Your report’s actions as a 30-day to-do list, with the listing and the homes around it checked daily.'
          : 'Your report’s actions as a 30-day to-do list. We check your listing every day and the homes around it every week, and tick things off as you change them.'}
      </p>
    )}
    <button type="button" className="slw-btn-outline" onClick={onDownloadPdf} disabled={pdfBusy}>
      {pdfBusy ? 'Preparing your PDF…' : 'Download PDF Report'}
    </button>
    {error && <p className="slw-error">{error}</p>}
  </section>
);

// ── Step: Full Report ───────────────────────────────────────────────────────

// ── The paid report's price comparison: sold nearby vs for sale now ──────
const daysSince = (iso?: string) => {
  if (!iso) return null;
  const t = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso).getTime();
  return Number.isNaN(t) ? null : Math.max(0, Math.round((Date.now() - t) / 86_400_000));
};

const PriceComparison = ({
  asking, sold, competition, attribution,
}: {
  asking?: number | null;
  sold: SoldComparable[];
  competition?: FullReportData['competition'];
  attribution?: string | null;
}) => {
  const prices = sold.map((s) => s.price).filter((p) => p > 0).sort((a, b) => a - b);
  const median = prices.length
    ? (prices.length % 2 ? prices[(prices.length - 1) / 2] : (prices[prices.length / 2 - 1] + prices[prices.length / 2]) / 2)
    : null;
  const diff = (price: number) => {
    if (!asking) return null;
    const d = asking - price;
    const pct = Math.round((d / price) * 1000) / 10;
    // Your price relative to theirs, as the report states the gap.
    return d === 0 ? 'Same as yours' : `Yours is ${formatGbp(Math.abs(d))} (${Math.abs(pct)}%) ${d > 0 ? 'higher' : 'lower'}`;
  };
  const listings = competition?.listings || [];
  return (
    <div className="slw-compare">
      <div className="slw-compare-card">
        <div className="slw-compare-head"><b>Sold nearby</b><span>HM Land Registry recorded sales</span></div>
        {asking ? (
          <div className="slw-compare-row slw-compare-you">
            <div><b>Your asking price</b></div>
            <div className="slw-compare-price"><b>{formatGbp(asking)}</b></div>
          </div>
        ) : null}
        {sold.length === 0 && <p className="slw-compare-empty">No recorded sales of similar homes nearby yet.</p>}
        {sold.map((s) => (
          <div className="slw-compare-row" key={`${s.address}-${s.date}`}>
            <div>
              <b>{s.address.replace(/ (\d[A-Z]{2})$/, '\u00a0$1')}</b>
              <span>{[s.property_type, s.date ? `Sold ${new Date(`${s.date}T00:00:00`).toLocaleDateString('en-GB', { month: 'short', year: 'numeric' })}` : null].filter(Boolean).join(' · ')}</span>
            </div>
            <div className="slw-compare-price"><b>{formatGbp(s.price)}</b>{diff(s.price) && <span>{diff(s.price)}</span>}</div>
          </div>
        ))}
        {median && sold.length > 1 ? (
          <div className="slw-compare-row slw-compare-median">
            <div><b>Median of these sales</b></div>
            <div className="slw-compare-price"><b>{formatGbp(median)}</b>{diff(median) && <span>{diff(median)}</span>}</div>
          </div>
        ) : null}
        {attribution && sold.length > 0 && <small className="slw-compare-attr">{attribution}</small>}
      </div>
      <div className="slw-compare-card">
        <div className="slw-compare-head">
          <b>For sale now</b>
          <span>{competition?.compared_with ? `${competition.compared_with}${competition.area ? ` ${competition.area}` : ''}` : 'Homes buyers are comparing with yours'}</span>
        </div>
        {!competition && <p className="slw-compare-empty">We couldn&rsquo;t check the homes for sale around you this time.</p>}
        {competition && listings.length === 0 && (
          <p className="slw-compare-empty">
            {competition.for_sale_now
              ? `${competition.for_sale_now} similar ${competition.for_sale_now === 1 ? 'home is' : 'homes are'} for sale nearby, but none within 15% of your price.`
              : 'No similar homes are for sale nearby right now.'}{' '}
            Buyers at your level have little to compare you with, so if they aren&rsquo;t buying, it&rsquo;s the price or the home itself rather than the competition.
          </p>
        )}
        {listings.map((c, i) => {
          const days = daysSince(c.first_listed);
          return (
            <div className="slw-compare-row" key={`${c.address}-${i}`}>
              <div>
                <b>{c.address || 'Nearby listing'}</b>
                <span>{[c.bedrooms ? `${c.bedrooms} bed` : null, c.type, typeof c.distance === 'number' ? `${c.distance.toFixed(1)} mi` : c.distance, c.status && c.status !== 'for_sale' ? String(c.status).replace(/_/g, ' ') : null].filter(Boolean).join(' · ')}</span>
              </div>
              <div className="slw-compare-price">
                <b>{c.price ? formatGbp(c.price) : '—'}</b>
                {days != null && <span>{days} days listed</span>}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};

const FullReportStep = ({
  report,
  access,
  onReportChange,
  onOpenRecommendation,
  onDownloadPdf,
  onOpenDashboard,
  pdfState = { busy: false, error: '' },
  nextStepsPath = '/stale-listings/prospect/next-steps',
}: {
  report: ProspectReport;
  access: { token?: string; code?: string };
  onReportChange: (report: ProspectReport) => void;
  onOpenRecommendation: () => void;
  onDownloadPdf: () => void;
  onOpenDashboard: () => void;
  pdfState?: { busy: boolean; error: string };
  /** /rm/next-steps on the Rightmove pages. */
  nextStepsPath?: string;
}) => {
  const data: FullReportData = report.report_data || {};
  const snapshot = report.listing_snapshot || {};
  const image = snapshot.image || (snapshot.images && snapshot.images[0]) || '';
  const scores = data.scores || {};

  // The property card is a float (see the layout comment below), so a
  // plain grid/flex align-items:stretch can't make the executive summary
  // card match its height anymore — nothing in CSS can size one float's
  // sibling off the float's own height. Measuring it directly is the only
  // way to get "own card, same height as the property card at rest" back
  // while keeping the float's "text flows past it once expanded" behaviour:
  // min-height only ever acts as a floor, so once Read More grows the text
  // taller than this, the card simply grows past it exactly as before.
  const propertyCardRef = useRef<HTMLDivElement>(null);
  const [propertyCardHeight, setPropertyCardHeight] = useState<number | undefined>(undefined);
  useEffect(() => {
    const el = propertyCardRef.current;
    if (!el) return;
    const update = () => setPropertyCardHeight(el.getBoundingClientRect().height);
    update();
    const observer = new ResizeObserver(update);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);
  const heroFindings = (data.key_findings || []).filter((f) => f.type === 'issue').slice(0, 2);
  if (heroFindings.length < 2) {
    for (const f of data.key_findings || []) {
      if (heroFindings.length >= 2) break;
      if (!heroFindings.includes(f)) heroFindings.push(f);
    }
  }

  // Older reports never generated thirty_day_plan, so fall back to the
  // report's own action_plan rather than showing an empty section. Sold
  // prices are not competition, so they're no longer borrowed for it.
  const competitionItems = (data.active_competition || []) as ActiveCompetitor[];
  const soldComparables = soldComparablesFrom(data.comparable_sales);
  const thirtyDayPlan = (data.thirty_day_plan || []).length > 0
    ? (data.thirty_day_plan as ThirtyDayPlanWeek[])
    : deriveThirtyDayPlanFromActions(data.action_plan);

  // The 20-factor report (version 2) renders every factor in full, grouped by
  // verdict, instead of the old key_findings/action_plan sections.
  const isV2 = data.version === 2 || (Array.isArray(data.factors) && data.factors.length > 0);
  if (isV2) {
    if (report.payment_status === 'completed' && report.report_expanded === false) {
      // Paid, and the full write is still running (about a minute): show that,
      // not the free preview's shorter text. The wizard polls and swaps it in.
      return (
        <section className="slw-report slw-report-preparing">
          <Spinner />
          <h1>We&rsquo;re finishing your full report</h1>
          <p>We&rsquo;re writing up all 20 factors for {report.property_address} with the live market data around it: what we found, why it matters and exactly what to do. This usually takes about a minute, and it&rsquo;ll appear here by itself.</p>
        </section>
      );
    }
    const factors = (data.factors || []).filter((f) => f && f.name);
    const counts = { problem: 0, working_well: 0, check_with_agent: 0 } as Record<string, number>;
    factors.forEach((f) => { if (f.verdict && counts[f.verdict] !== undefined) counts[f.verdict] += 1; });
    // The cards run 1 to 20; problems stand out by their tag and border.
    const ordered = [...factors].sort((a, b) => (a.num ?? 0) - (b.num ?? 0));
    const bySeverity = [...factors].sort((a, b) =>
      (V2_VERDICT_ORDER.indexOf(a.verdict || 'working_well') - V2_VERDICT_ORDER.indexOf(b.verdict || 'working_well'))
      || ((b.severity ?? 0) - (a.severity ?? 0)) || ((a.num ?? 0) - (b.num ?? 0)));
    const areaScores = scoresFromFactors(factors);
    const topActions = (data.top_actions || []).filter((t) => t && t.title);
    const problemFactors = bySeverity.filter((f) => f.verdict === 'problem');
    const box1 = topActions.length ? topActions.map((t) => t.title) : problemFactors.slice(0, 3).map((f) => PLAN_TASK[f.key || ''] || f.name || '');
    // Once the agent's figures are in (FactorFigures), getting them isn't a task.
    const haveFigures = factors.some((f) => f.key === 'engagement' && f.owner_figures);
    const box2 = [...(haveFigures ? [] : ['Get your listing figures from your agent']), 'Get written feedback after every viewing',
      // The three most serious problems are what the top actions (box 1) cover.
      ...problemFactors.slice(3).map((f) => PLAN_TASK[f.key || ''] || f.name || '')]
      .filter((t, i, all) => t && all.indexOf(t) === i && !box1.includes(t)).slice(0, 5);
    const summaryBits: string[] = [];
    if (counts.problem) summaryBits.push(`${counts.problem} ${counts.problem === 1 ? 'problem' : 'problems'}`);
    if (counts.check_with_agent) summaryBits.push(`${counts.check_with_agent} to check with your agent`);
    if (counts.working_well) summaryBits.push(`${counts.working_well} working well`);
    return (
      <section className="slw-report slw-report-v2">
        <div className="slw-report-head">
          <h1>Full Property Assessment</h1>
          <div className="slw-report-head-actions">
            <button type="button" className="slw-btn-black slw-pdf-btn" onClick={onOpenDashboard}>30-Day Dashboard</button>
            <button type="button" className="slw-btn-outline slw-pdf-btn" onClick={onDownloadPdf} disabled={pdfState.busy}>
              {pdfState.busy ? 'Preparing PDF…' : 'Download PDF Report'}
            </button>
          </div>
        </div>
        {pdfState.error && <p className="slw-error slw-pdf-error">{pdfState.error}</p>}

        <div className="slw-report-summary-row">
          <div className="slw-report-property-card" ref={propertyCardRef}>
            <div className="slw-report-image" style={image ? { backgroundImage: `url(${image})` } : undefined} />
            <div className="slw-report-property-text">
              <h2>{report.property_address}</h2>
              <div className="slw-assess-facts">
                <div><span>Asking Price</span><b className="slw-accent">{formatGbp(report.asking_price)}</b></div>
                {report.reduced_date != null ? (
                  <div><span>Date Reduced</span><b className="slw-fact-date">{formatReducedDate(report.reduced_date)}</b></div>
                ) : (
                  <div><span>Days on Market</span><b>{report.listing_duration_days ?? '—'} days</b></div>
                )}
              </div>
            </div>
          </div>
          <div className="slw-report-summary-card" style={propertyCardHeight ? { minHeight: propertyCardHeight } : undefined}>
            <b>Executive summary</b>
            <ExpandableText text={data.executive_summary} maxChars={320} />
          </div>
        </div>

        <h2 className="slw-section-heading">Saleability Score</h2>
        <div className="slw-score-row">
          <div className="slw-score-gauge-card">
            <SaleabilityGauge score={data.overall_score ?? 50} />
            <b>Property Saleability Score</b>
            <p>Our assessment identified several factors that may be affecting your property&rsquo;s ability to attract and convert buyers.</p>
          </div>
          <div className="slw-score-bars-card slw-factor-summary-card">
            {summaryBits.length > 0 && (
              <div className="slw-factor-summary-counts">
                {counts.problem > 0 && <span className="slw-verdict-tag slw-tag-problem">{counts.problem} problem{counts.problem === 1 ? '' : 's'}</span>}
                {counts.check_with_agent > 0 && <span className="slw-verdict-tag slw-tag-check">{counts.check_with_agent} to check</span>}
                {counts.working_well > 0 && <span className="slw-verdict-tag slw-tag-good">{counts.working_well} working well</span>}
              </div>
            )}
            {data.pricing_line ? <p className="slw-factor-summary-pricing">{data.pricing_line}</p> : null}
            <div className="slw-factor-summary-bars">
              {Object.entries(SCORE_LABELS).filter(([key]) => areaScores[key] != null).map(([key, label]) => (
                <ScoreBar key={key} label={label} value={areaScores[key]} />
              ))}
            </div>
          </div>
        </div>

        <h2 className="slw-section-heading">How your price compares</h2>
        <PriceComparison asking={report.asking_price} sold={soldComparables} competition={data.competition}
          attribution={report.sold_comparables_attribution} />

        {topActions.length > 0 && (
          <>
            <h2 className="slw-section-heading">Your three most important actions</h2>
            <ol className="slw-top-actions">
              {topActions.map((t, i) => (
                <li key={i}>
                  <span className="slw-top-num">{i + 1}</span>
                  <div><b>{t.title}</b><p>{t.detail}</p></div>
                </li>
              ))}
            </ol>
          </>
        )}

        <h2 className="slw-section-heading">Your 30-day plan</h2>
        {/* Each box opens the dashboard, where the plan is a live checklist. */}
        <div className="slw-plan30">
          {[
            { days: <>Days 1&ndash;10</>, title: 'Fix the fundamentals', items: box1 },
            { days: <>Days 11&ndash;20</>, title: 'Build momentum', items: box2 },
            { days: <>Days 21&ndash;30</>, title: 'Decide the next move', items: [
              'Compare viewings and feedback with before your changes',
              'Hold, change the price or relaunch, using the pricing scenarios below',
            ] },
          ].map((box) => (
            <button type="button" className="slw-plan30-box" key={box.title} onClick={onOpenDashboard}
              aria-label={`${box.title}: open your 30-day dashboard`}>
              <span>{box.days}</span>
              <b>{box.title}</b>
              <ul>{box.items.map((t) => <li key={t}>{t}</li>)}</ul>
              <em className="slw-plan30-open slw-noprint">Open in your dashboard &rarr;</em>
            </button>
          ))}
        </div>
        <div className="slw-plan30-cta slw-noprint">
          <p>Your dashboard turns this plan into a checklist. We check your listing every day and the homes around it every week, and tick things off when we see you&rsquo;ve made a change.</p>
          <button type="button" className="slw-btn-black" onClick={onOpenDashboard}>Open your 30-day dashboard</button>
        </div>

        <h2 className="slw-section-heading">All {factors.length} factors</h2>
        <div className="slw-factor-grid">
          {ordered.map((f, index) => {
            const v = VERDICT_TAG[f.verdict || 'check_with_agent'] || VERDICT_TAG.check_with_agent;
            return (
              <div className={`slw-factor-card slw-factor-${f.verdict || 'check_with_agent'}`} key={f.key || f.num || index}>
                <div className="slw-factor-head">
                  <span className="slw-factor-num">{f.num ?? index + 1}</span>
                  <div className="slw-factor-titles">
                    <h3>{f.name}</h3>
                    <span className={`slw-verdict-tag ${v.className}`}>{v.label}</span>
                  </div>
                </div>
                <div className="slw-factor-body">
                  {f.found ? <div><span className="slw-factor-label">What we found</span><ExpandableText text={f.found} maxChars={900} /></div> : null}
                  {f.why ? <div><span className="slw-factor-label">Why it matters</span><ExpandableText text={f.why} maxChars={900} /></div> : null}
                  {f.action ? <div className="slw-factor-action"><span className="slw-factor-label">What to do</span><ExpandableText text={f.action} maxChars={900} /></div> : null}
                  <FactorFigures factor={f} report={report} access={access} onUpdated={onReportChange} />
                </div>
              </div>
            );
          })}
        </div>

        {/* Print only: the PDF can't carry the live Next Steps basket, so it
            closes with the optional services as text instead (replaces the old
            standing "Premium Digital Buyer Acquisition" action in the PDF). */}
        <div className="slw-print-nextsteps">
          <h2 className="slw-section-heading">Havlo Optional Property Improvement Services</h2>
          <p className="slw-print-nextsteps-intro">If you&rsquo;d like us to act on this report for you, three optional services are available. Open your report online and choose <b>Explore Next Steps</b> to order.</p>
          <div className="slw-print-nextsteps-item">
            <b>Listing Rewrite &mdash; £199</b>
            <p>We refresh your listing with a stronger headline, a clearer, more compelling description and a recommended photo order based on your report findings. Delivered by email in 3&ndash;7 working days.</p>
          </div>
          <div className="slw-print-nextsteps-item">
            <b>Relaunch Strategy &mdash; £299</b>
            <p>A complete plan to give your property renewed momentum, including pricing guidance, timing, where to advertise and a week-by-week action plan. Delivered by email in 3&ndash;7 working days.</p>
          </div>
          <div className="slw-print-nextsteps-item">
            <b>30-Day Monitoring &mdash; Included</b>
            <p>Your dashboard tracks your listing, the changes you make and the homes around you for 30 days &mdash; free with every report.</p>
          </div>
          <div className="slw-print-nextsteps-item slw-print-share">
            <b>Sharing this report with your agent</b>
            <p>You&rsquo;re welcome to share this report with your estate agent, in full or in part, so they can put its recommendations into practice. Forward this PDF or send them the link to your online report, and go through the actions together at your next review.</p>
          </div>
        </div>

        {/* Screen only: the floating bar to the optional-services basket. */}
        <a className="slw-nextsteps-bar slw-noprint" href={`${nextStepsPath}?code=${encodeURIComponent(report.property_code)}`}>
          <span className="slw-nextsteps-bar-text">
            <b>Want us to act on this report?</b>
            <span>Listing Rewrite, Relaunch Strategy &amp; more &mdash; one payment.</span>
          </span>
          <span className="slw-nextsteps-bar-cta">Explore Next Steps &rarr;</span>
        </a>
      </section>
    );
  }

  return (
    <section className="slw-report">
      <div className="slw-report-head">
        <h1>Full Property Assessment</h1>
        <div className="slw-report-head-actions">
          <button type="button" className="slw-btn-black slw-pdf-btn" onClick={onOpenDashboard}>90-Day Dashboard</button>
          <button type="button" className="slw-btn-outline slw-pdf-btn" onClick={onDownloadPdf}>Download PDF Report</button>
        </div>
      </div>

      <div className="slw-report-summary-row">
        {/* Property card is floated and comes first in source order so the
            executive summary text below wraps around it at the top and,
            once the text runs taller than the image/price block, keeps
            going at the row's full width underneath — a float is the only
            way to get that "narrow beside it, full-width once past it"
            reflow with plain CSS; a grid can't do it since both columns
            are always the same fixed width top to bottom. */}
        <div className="slw-report-property-card" ref={propertyCardRef}>
          <div className="slw-report-image" style={image ? { backgroundImage: `url(${image})` } : undefined} />
          <div className="slw-report-property-text">
            <h2>{report.property_address}</h2>
            <div className="slw-assess-facts">
              <div><span>Asking Price</span><b className="slw-accent">{formatGbp(report.asking_price)}</b></div>
              {report.reduced_date != null ? (
                <div><span>Date Reduced</span><b className="slw-fact-date">{formatReducedDate(report.reduced_date)}</b></div>
              ) : (
                <div><span>Days on Market</span><b>{report.listing_duration_days ?? '—'} days</b></div>
              )}
            </div>
          </div>
        </div>
        <div className="slw-report-summary-card" style={propertyCardHeight ? { minHeight: propertyCardHeight } : undefined}>
          <b>Executive summary</b>
          <ExpandableText text={data.executive_summary} maxChars={320} />
        </div>
      </div>

      <h2 className="slw-section-heading">Saleability Score</h2>
      <div className="slw-score-row">
        <div className="slw-score-gauge-card">
          <SaleabilityGauge score={data.overall_score ?? 50} />
          <b>Property Saleability Score</b>
          <p>Our assessment identified several factors that may be affecting your property&rsquo;s ability to attract and convert buyers.</p>
        </div>
        <div className="slw-score-bars-card">
          {Object.entries(SCORE_LABELS).map(([key, label]) => (
            <ScoreBar key={key} label={label} value={scores[key as keyof typeof scores] ?? 50} />
          ))}
        </div>
      </div>

      <h2 className="slw-section-heading">Why your property may not be selling</h2>
      <div className="slw-why-not-selling">
        {heroFindings.map((finding, i) => {
          // Reports generated before evidence/impact/recommend existed only
          // ever stored one long description — derive the three-way split
          // from it instead of rendering three labels with nothing under them.
          const hasStructured = finding.evidence && finding.impact && finding.recommend;
          const [ev, im, rec] = hasStructured
            ? [finding.evidence as string, finding.impact as string, finding.recommend as string]
            : splitIntoThree(finding.description || '');
          return (
            <div className="slw-why-card" key={i}>
              <h3>{String(i + 1).padStart(2, '0')} &mdash; {finding.title}</h3>
              <div><span className="slw-why-label slw-why-evidence">EVIDENCE</span><ExpandableText text={ev} maxChars={180} /></div>
              <div><span className="slw-why-label slw-why-impact">IMPACT</span><ExpandableText text={im} maxChars={180} /></div>
              <div><span className="slw-why-label slw-why-recommend">RECOMMEND</span><ExpandableText text={rec} maxChars={180} /></div>
            </div>
          );
        })}
      </div>

      <div className={`slw-report-two-col ${competitionItems.length === 0 ? 'slw-report-two-col-single' : ''}`}>
        {competitionItems.length > 0 && (
          <div className="slw-competition-card">
            <b>Competition analysis</b>
            <p>Properties currently competing for the same buyers:</p>
            {competitionItems.map((c, i) => (
              <div className="slw-competitor-row" key={i}>
                <div>
                  <b>{c.address}</b>
                  <span>{[c.beds ? `${c.beds} bed` : null, c.distance, c.differentiator].filter(Boolean).join(' · ')}</span>
                </div>
                <div className="slw-competitor-price">
                  <b>{c.price}</b>
                  {c.days_listed != null && <span>{c.days_listed} days listed</span>}
                </div>
              </div>
            ))}
          </div>
        )}
        <div className="slw-actions-card">
          <b>Recommended actions</b>
          {/* Two highlighted headline points, not the full write-up — this
              card sits next to Competition analysis (a handful of short
              comparable rows) and used to run every action's full
              paragraph-length description, making it several times taller
              than its neighbour. The complete list with full detail lives
              one click away in the Recommendation modal. */}
          {(data.action_plan || []).slice(0, 2).map((action, i) => {
            const highlight = action.why_it_matters || firstSentence(action.description || '');
            return (
              <div className="slw-action-highlight" key={i}>
                <b>{action.title}</b>
                {highlight && <p>{highlight}</p>}
              </div>
            );
          })}
          {(data.action_plan || []).length > 2 && (
            <button type="button" className="slw-actions-see-all" onClick={onOpenRecommendation}>
              See all {data.action_plan!.length} recommended actions →
            </button>
          )}
        </div>
      </div>

      {soldComparables.length > 0 && (
        <div className="slw-report-sold-comps">
          <SoldPricesList sales={soldComparables} attribution={report.sold_comparables_attribution} />
        </div>
      )}

      {thirtyDayPlan.length > 0 && (
        <>
          <h2 className="slw-section-heading">30-day action plan</h2>
          <div className="slw-thirty-day-grid">
            {thirtyDayPlan.map((week) => (
              <div className="slw-week-card" key={week.week}>
                <span>Week {week.week}</span>
                <b>{week.title}</b>
              </div>
            ))}
          </div>
        </>
      )}

      {/* On screen this is just a callout with a button that opens the modal
          below — meaningless once printed (a button can't be clicked on
          paper, and the modal is never in the DOM unless it's actually
          open), which is exactly why the printed/downloaded report never
          contained the recommendations at all. slw-noprint hides this;
          .slw-print-recommendation right after it is the opposite - hidden
          on screen, shown only in print - and renders the same full detail
          the modal does, so the PDF actually contains it. */}
      <div className="slw-recommendation-callout slw-noprint">
        <b>Havlo Stale Listing Recommendation</b>
        <button type="button" className="slw-btn-black" onClick={onOpenRecommendation}>View full recommendation</button>
      </div>
      <div className="slw-print-recommendation">
        <h2 className="slw-section-heading">Havlo Stale Listing Recommendation</h2>
        <div className="slw-modal-body">
          <RecommendationContent contactName={report.contact_name || ''} actions={data.action_plan || []} />
        </div>
      </div>
    </section>
  );
};

// ── Recommendation modal ────────────────────────────────────────────────────

const RecommendationModal = ({
  contactName,
  actions,
  onClose,
}: {
  contactName: string;
  actions: ReportAction[];
  onClose: () => void;
}) => (
  <div className="slw-modal-overlay" onClick={onClose}>
    <div className="slw-modal" onClick={(e) => e.stopPropagation()}>
      <div className="slw-modal-head">
        <h2>Havlo Stale Listing Recommendation</h2>
        <button type="button" className="slw-modal-close" onClick={onClose} aria-label="Close">✕</button>
      </div>
      <div className="slw-modal-scroll">
      <div className="slw-modal-body">
        <RecommendationContent contactName={contactName} actions={actions} />
      </div>
      </div>
    </div>
  </div>
);

// How someone paid shows in the address they end up on, so ad and analytics
// tools (a Meta custom conversion, a Google goal) can count real payments
// apart from promo-code unlocks: SumUp's "back to merchant" link comes back
// with ?paid=card, and a promo-code unlock lands on ?paid=promo. The page
// itself is the same either way.
type PaidHow = 'card' | 'promo';

// On the Meta ads pages that address is /assess/complete for owners and agents
// alike (/rm/complete on their /rm/ copies); elsewhere the page's own address.
// `step` is a one-shot instruction for the page's first load and never
// belongs on the way back from paying.
function paidAddress(href: string, how: PaidHow, completePath: string | null): URL {
  const url = new URL(href);
  url.hash = '';
  if (completePath) url.pathname = completePath;
  url.searchParams.delete('step');
  url.searchParams.set('paid', how);
  return url;
}

function withPaidMarker(href: string, how: PaidHow, completePath: string | null = null): string {
  return paidAddress(href, how, completePath).toString();
}

// A "Lead" is this specific prospect actually being found (a real letter
// code/QR token resolving to a real property) — not just landing on /check
// or /stale-listings/prospect, which the sitewide pixel in index.html
// already covers via its own automatic PageView. Fired from both ways a
// prospect can be found: the boot effect (token/code already in the URL,
// e.g. a QR scan) and handleLandingSubmit (typed into the landing form).
// sessionStorage-gated per property_code so refreshing or resuming
// mid-wizard — the boot effect re-runs on every reload — doesn't re-fire it.
function fireProspectLeadPixel(data: ProspectPreview, contentName = 'Stale Listing Prospect Letter Lookup') {
  try {
    const key = `sl_prospect_lead_pixel_${data.property_code}`;
    if (sessionStorage.getItem(key)) return;
    sessionStorage.setItem(key, '1');
  } catch {
    // Storage unavailable (private mode, etc.) — fire once for this load
    // rather than not at all.
  }
  trackMetaPixelEvent('Lead', {
    content_name: contentName,
    content_category: 'stale_listings_prospect',
    content_ids: [data.property_code],
    value: prospectPrice(data),
    currency: 'GBP',
  }, `sl_prospect_lead_${data.property_code}`);
}

// A "Purchase" is a customer who paid by card on a Meta ads page: fired when
// "Your full assessment is ready" shows after SumUp sends them back
// (/assess/complete?...&paid=card), never for a promo-code unlock
// (?paid=promo), so Meta counts paying customers only. Gated per property in
// sessionStorage, and given a fixed event id so Meta drops a repeat.
// The address alone isn't trusted: SumUp's "back to merchant" link adds
// ?paid=card even when nothing was paid, and a tester can then unlock with the
// promo code. So the server must also say it's a real card sale
// (count_as_sale: paid by card, no promo code, not an internal address).
// value and currency for InitiateCheckout and AddPaymentInfo (the server's
// copy reads its own from the prospect).
function checkoutPixelParams(data: ProspectPreview) {
  return { value: prospectPrice(data), currency: 'GBP', content_ids: [data.property_code], content_type: 'product' };
}

function fireProspectPurchasePixel(data: ProspectPreview, audience: AdsAudience) {
  if (!data.count_as_sale) return;
  const key = `sl_prospect_purchase_pixel_${data.property_code}`;
  try {
    if (sessionStorage.getItem(key)) return;
  } catch {
    // Storage unavailable: the event id still lets Meta drop a repeat.
  }
  // The order ID as event_id, as the server's copy uses it
  // (app/services/meta_capi.purchase_event_id), so Meta keeps one. An agency's
  // report is AgentPurchase, kept apart from the seller sales.
  const params = {
    content_name: `Meta Ads ${audience === 'agent' ? 'Agent' : 'Seller'} Listing Assessment`,
    content_category: 'stale_listings_prospect',
    content_type: 'product',
    content_ids: [data.property_code],
    value: prospectPrice(data),
    currency: 'GBP',
    order_id: data.prospect_id,
  };
  const eventId = `order-${data.prospect_id}`;
  const fired = audience === 'agent'
    ? trackMetaCustomEvent('AgentPurchase', params, eventId)
    : trackMetaPixelEvent('Purchase', params, eventId);
  if (!fired) return;
  try {
    sessionStorage.setItem(key, '1');
  } catch {
    // ignore
  }
}

// The seller page (/sell) and the Rightmove pages (/rm/...) report to their
// own Google Tag Manager containers instead of Meta: "generate_lead" when a
// property is found, "purchase" when "Your full assessment is ready" shows
// after a card payment (?paid=card, never a promo-code unlock). Each once per
// property. `page` keeps the two funnels' once-keys apart.
function pushTagManagerLeadEvent(data: ProspectPreview, page: string) {
  pushGtmEventOnce(`${page}_lead_${data.property_code}`, 'generate_lead', {
    value: prospectPrice(data),
    currency: 'GBP',
    property_code: data.property_code,
  });
}

function pushTagManagerPurchaseEvent(data: ProspectPreview, page: string) {
  if (!data.count_as_sale) return; // a test order, or not confirmed as a card sale
  const value = prospectPrice(data);
  pushGtmEventOnce(`${page}_purchase_${data.property_code}`, 'purchase', {
    ecommerce: {
      transaction_id: `sl_prospect_purchase_${data.property_code}`,
      value,
      currency: 'GBP',
      items: [{ item_id: 'property_sale_assessment', item_name: 'Havlo Property Sale Assessment', price: value, quantity: 1 }],
    },
  });
}

// ── Main wizard ─────────────────────────────────────────────────────────────

// `ads` turns this into an ads landing page (Meta: /assess/seller,
// /assess/agent; Google, with channel="google": /g/seller, /g/agent):
// the visitor pastes their Rightmove link instead of a letter's property
// code. The Meta and Google pages then carry on through the same funnel as
// /check. channel="review" (/review/seller, /review/agent) is the
// analyst-review funnel (ReviewFunnel.tsx): Initial scan and Your details on
// 'confirm', Preview & pay on 'payment', and on 'success' the wait for the
// analyst until the report is released. `landing` replaces the ads landing
// step with a page of its own (the seller page, SellLanding.tsx), given what
// it needs to start the assessment from its own listing-link box.
export const StaleProspectWizard = ({
  ads,
  channel = 'meta',
  landing,
}: {
  ads?: AdsAudience;
  channel?: AdsChannel;
  landing?: (start: {
    onSubmit: (listingUrl: string, manual?: ManualListingDetails) => void;
    loading: boolean;
    error: string;
    listingUrl: string;
    manual: { url: string; message: string } | null;
  }) => ReactNode;
} = {}) => {
  const review = !!ads && channel === 'review';
  // The link last tried, so a page of its own (`landing`) can show it again
  // next to the error when it couldn't be read.
  const [lastListingUrl, setLastListingUrl] = useState('');
  // A Zoopla link we couldn't read: ask for the address and price (ManualDetailsFields).
  const [manualNeeded, setManualNeeded] = useState<{ url: string; message: string } | null>(null);
  const [params, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const [step, setStep] = useState<WizardStep>('landing');
  const [prospect, setProspect] = useState<ProspectPreview | null>(null);
  const [report, setReport] = useState<ProspectReport | null>(null);
  const [access, setAccess] = useState<{ token?: string; code?: string }>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [bootLoading, setBootLoading] = useState(true);
  const [bankDetails, setBankDetails] = useState<{ reference: string; accountName: string; accountNumber: string; bankName: string } | null>(null);
  const [showRecommendation, setShowRecommendation] = useState(false);
  const [pdfState, setPdfState] = useState<{ busy: boolean; error: string }>({ busy: false, error: '' });
  const [pollHandle, setPollHandle] = useState<number | null>(null);
  const [prefill, setPrefill] = useState<{ first_name?: string; email?: string }>({});
  const [welcomeName, setWelcomeName] = useState('');
  // The ads funnels' report, written in the background (ReportPendingStep):
  // asked about every few seconds until it's in; "timed out" after about
  // five minutes, when the step offers "Try again" instead of waiting on.
  const [reportTimedOut, setReportTimedOut] = useState(false);
  const [retryingReport, setRetryingReport] = useState(false);
  // Ads homeowners see a summary of the findings on Confirm Property first;
  // "See all findings" brings up the details form.
  // The analyst-review funnel starts owners and agents on its Initial scan.
  const [showDetailsForm, setShowDetailsForm] = useState(review ? false : ads !== 'owner');
  // The seller pages' package (SellerFunnel.tsx): the report alone by default.
  const [pkg, setPkg] = useState<PackageKey>('report');
  const leadPixelName = ads
    ? `${channel === 'review' ? 'Analyst Review' : channel === 'google' ? 'Google Ads' : channel === 'sell' ? 'Seller Page' : channel === 'rm' ? 'Rightmove Page' : channel === 'meta2' ? 'Meta2 Offer Page' : channel === 'promo' ? 'Promo Page' : channel === 'campaign' ? 'Campaign Page' : 'Meta Ads'} ${ads === 'agent' ? 'Agent' : 'Seller'} Listing Assessment`
    : undefined;
  // No Meta Pixel 'Lead' event on the Meta ads pages (/assess/...): the ads
  // agency sets up those events itself. The base pixel (PageView, in
  // index.html) still loads there as on every page. Nor on the seller page
  // (/sell), which has no Meta Pixel at all: it tells Tag Manager instead.
  const sellPage = !!ads && channel === 'sell';
  // The Rightmove pages (/rm/...) and the Meta2 offer page (/offer/...) have
  // no Meta Pixel either, and keep their whole journey under their own
  // directory with their own Tag Manager container (lib/gtm.ts).
  const journey: Journey | null = !ads ? null : channel === 'rm' ? 'rm' : channel === 'meta2' ? 'offer' : null;
  const tagManagerPage = sellPage ? 'sell' : journey;
  // The /offer page (Allen's Meta2 campaign, Nov 2026) sells an expert-reviewed
  // report: held for review like the /review/ pages (72 hours,
  // app/services/analyst_review.py), with the add-ons offered straight after
  // paying and "Your analyst is on it" after that.
  const expert = journey === 'offer';
  // The "Recently assessed on Havlo" strip above the stats card: the /offer
  // page and the Meta ads seller page (/assess/seller).
  // The promo-code page (/assess/promo, no tracking) and the year-end page
  // (/assess/campaign) are the same journey as /assess/seller (AdsPages.tsx).
  const sellerCopy = ads === 'owner' && (channel === 'promo' || channel === 'campaign');
  const showRecentStrip = expert || (ads === 'owner' && channel === 'meta') || sellerCopy;
  // /assess/seller's journey events for Meta (metaFunnel.ts; the marketing
  // team's tracking brief, Nov 2026), and /assess/campaign's the same way.
  const metaFunnel = ads === 'owner' && (channel === 'meta' || channel === 'campaign');
  // The Meta and Rightmove seller pages (/assess/seller, promo, campaign,
  // /rm/seller): their own How it works, Faq and Pricing, the free-preview
  // line under the link box and the questions at the foot (SellerInfo.tsx).
  const sellerNav = ads === 'owner' && channel ? sellerNavFor(channel) : null;
  // /assess/seller's checkout (£79, app/services/ads_funnel.SELLER_PRICES):
  // the money-back guarantee, listings-assessed count and a sample report page.
  const reassureAtCheckout = (ads === 'owner' && channel === 'meta') || sellerCopy;
  const firesLeadPixel = !(ads && (channel === 'meta' || sellerCopy || journey || sellPage));
  // Where payment ends on the Meta pages and the campaign journeys.
  const adsCompletePath = ads && channel === 'meta' ? '/assess/complete' : journey ? `/${journey}/complete` : null;
  const fireLeadEvents = (data: ProspectPreview) => {
    if (firesLeadPixel) fireProspectLeadPixel(data, leadPixelName);
    // Not for a report already paid for: /rm/report and /rm/complete reopened
    // later (from the dashboard or an email) would count the lead again.
    if (tagManagerPage && !data.is_unlocked) pushTagManagerLeadEvent(data, tagManagerPage);
  };

  // The Rightmove page's container when the visit didn't start on it
  // (index.html loads it on /rm/seller and /rm/agent): /rm/complete after
  // payment, /rm/report, or arriving from elsewhere on the site.
  useEffect(() => {
    if (journey) loadGtmContainer(journeyGtmId(journey));
  }, [journey]);

  useEffect(() => {
    // slw-prospect-active also drives an overflow-x:hidden rule (see the
    // <style> block below) unrelated to chat — kept. What used to live here
    // was a MutationObserver actively fighting to keep the Tawk.to widget
    // hidden on this page (hideWidget() + forcing display:none on its
    // injected iframe/#chat-bubble, re-applied on every DOM mutation).
    // Removed on request — letter/QR-code prospects going through this
    // wizard should have the same live-chat support available as everywhere
    // else on the site.
    document.body.classList.add('slw-prospect-active');
    return () => {
      document.body.classList.remove('slw-prospect-active');
    };
  }, []);

  // Card payment confirmed on a Meta ads page: tell Meta (see fireProspectPurchasePixel).
  useEffect(() => {
    if (step !== 'success' || !prospect || !ads || channel !== 'meta') return;
    if (params.get('paid') !== 'card') return;
    fireProspectPurchasePixel(prospect, ads);
  }, [step, prospect, params, ads, channel]);

  // The same on the seller and Rightmove pages, for Tag Manager.
  useEffect(() => {
    if (step !== 'success' || !prospect || !tagManagerPage || params.get('paid') !== 'card') return;
    pushTagManagerPurchaseEvent(prospect, tagManagerPage);
  }, [step, prospect, params, tagManagerPage]);

  // /offer, straight after paying (after the purchase event above): the
  // optional add-ons, which they can skip; either way they come back here to
  // "Your analyst is on it". Once per property per browser tab, so reopening
  // the page later shows the analyst page, not the add-ons again.
  useEffect(() => {
    if (!expert || step !== 'success' || !prospect?.report_on_hold) return;
    const how = params.get('paid');
    if (how !== 'card' && how !== 'promo') return;
    const key = `offer_addons_offered_${prospect.property_code}`;
    try {
      if (sessionStorage.getItem(key)) return;
      sessionStorage.setItem(key, '1');
    } catch {
      // Storage blocked: still offer them, once for this page load.
    }
    const q = access.token ? `token=${encodeURIComponent(access.token)}` : `code=${encodeURIComponent(prospect.property_code)}`;
    // On the next tick: the effect below that keeps token/code in the address
    // would otherwise replace this navigation with /offer/complete again.
    window.setTimeout(() => navigate(`/offer/next-steps?${q}&from=checkout`), 0);
  }, [expert, step, prospect, params, access.token, navigate]);

  const query = useMemo(() => {
    const token = params.get('token') || undefined;
    const code = params.get('code') || undefined;
    // Only one recognised value today: 'assessment', from the SMS
    // abandonment ladder's links — overrides the boot effect's normal
    // resume-where-you-left-off default (straight to Payment) so a
    // re-engagement text shows the free assessment snippet again first.
    // The boot effect strips `step` back out of the URL once it's acted on
    // it (see the setSearchParams call there) — otherwise, since the
    // access-sync effect below preserves whatever was already in the URL
    // when it adds token/code, a plain refresh later (e.g. after they've
    // since moved on to Payment themselves) would keep re-forcing
    // 'assessment' forever instead of applying just once.
    // 'payment' comes from the ads checkout-recovery emails ("Complete my
    // assessment"), for someone who has already given their details.
    const stepParam = params.get('step');
    const forceStep = stepParam === 'assessment' || stepParam === 'payment' ? stepParam : undefined;
    // An ads reminder email's link back to the listing-link box.
    const reminder = params.get('reminder') || undefined;
    return { token, code, forceStep, reminder };
  }, [params]);

  // Resume mid-flow on reload (or land straight into the right step after a
  // SumUp/bank-transfer redirect back to /stale-listings/prospect/complete)
  // using the has_contact_details/payment_status/is_unlocked flags the
  // backend already tracks: no details yet -> Confirm Property (where the
  // details form lives), details on file -> Assessment, or Payment only if
  // a checkout was actually started.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (!query.token && !query.code) {
        if (ads && query.reminder) {
          try {
            const lead = await getUrlReminder(query.reminder);
            if (!cancelled) {
              setWelcomeName(lead.first_name);
              setPrefill({ first_name: lead.first_name, email: lead.email });
            }
          } catch {
            // An old or mistyped link: the page works without the greeting.
          }
        }
        setBootLoading(false);
        return;
      }
      try {
        const data = await getProspectPreview(query);
        if (cancelled) return;
        setProspect(data);
        fireLeadEvents(data);
        setAccess({ token: query.token, code: data.property_code });
        if (query.forceStep) {
          // One-shot: consumed above by the payment_status branch below,
          // then removed here so it doesn't linger in the URL and keep
          // overriding the normal resume behaviour on every future reload
          // of this same link (see the query useMemo's comment).
          setSearchParams((prev) => {
            const next = new URLSearchParams(prev);
            next.delete('step');
            return next;
          }, { replace: true });
        }
        if (data.is_unlocked && data.report_on_hold) {
          // Paid on the analyst-review funnel; the review isn't finished.
          setStep('success');
        } else if (data.is_unlocked) {
          const reportData = await getProspectReport({ token: query.token, code: data.property_code });
          if (cancelled) return;
          setReport(reportData);
          setStep('report');
        } else if (data.has_contact_details && query.forceStep === 'payment') {
          setStep('payment');
        } else if (data.has_contact_details && data.checkout_started && data.payment_status === 'pending' && query.forceStep !== 'assessment') {
          // Started a checkout and isn't unlocked yet - either landed back
          // from a SumUp redirect while still checking out, or is revisiting
          // the same link after reaching Payment - either way, resume the
          // same polling the payment step itself would run. Contact details
          // alone aren't enough: they're collected on Confirm Property,
          // before the Assessment. Skipped when forceStep asks for the
          // assessment snippet instead (see the query useMemo).
          setStep('payment');
          const handle = window.setInterval(async () => {
            try {
              const status = await getProspectPaymentStatus({ token: query.token, code: data.property_code });
              if (status.payment_status === 'completed') {
                window.clearInterval(handle);
                const fresh = await getProspectPreview({ token: query.token, code: data.property_code });
                setProspect(fresh);
                if (!fresh.report_on_hold) setReport(await getProspectReport({ token: query.token, code: data.property_code }));
                setStep('success');
              }
            } catch {
              // ignore transient poll failures
            }
          }, 4000);
          setPollHandle(handle);
        } else {
          setStep(data.has_contact_details ? 'assessment' : 'confirm');
        }
      } catch {
        if (!cancelled) setStep('landing');
      } finally {
        if (!cancelled) setBootLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // While the report is being written, check on it every few seconds and take
  // the fresh preview (its findings, factor count, price) once it's in. The
  // screens before the preview don't need it; those that do wait on this.
  const reportStatus = prospect?.report_status;
  useEffect(() => {
    if (reportStatus !== 'pending' || reportTimedOut || !(access.token || access.code)) return undefined;
    let cancelled = false;
    let tries = 0;
    let handle: number | undefined;
    const check = async () => {
      try {
        const fresh = await getProspectPreview({ token: access.token, code: access.code });
        if (cancelled) return;
        if (fresh.report_status !== 'pending') {
          setProspect(fresh);
          return;
        }
      } catch {
        // A passing error: ask again.
      }
      if (cancelled) return;
      if (tries++ < 100) handle = window.setTimeout(check, 3000);
      else setReportTimedOut(true);
    };
    handle = window.setTimeout(check, 3000);
    return () => {
      cancelled = true;
      if (handle) window.clearTimeout(handle);
    };
  }, [reportStatus, reportTimedOut, access.token, access.code]);

  const handleRetryReport = async () => {
    setRetryingReport(true);
    try {
      const fresh = await retryProspectReport({ token: access.token, code: access.code });
      setReportTimedOut(false);
      setProspect(fresh);
    } catch {
      // Still failed: the button stays for another go.
    } finally {
      setRetryingReport(false);
    }
  };
  const waitingForReport = !!prospect && !reportReady(prospect);
  const reportPendingStep = (
    <ReportPendingStep
      failed={prospect?.report_status === 'failed' || reportTimedOut}
      retrying={retryingReport}
      onRetry={handleRetryReport}
    />
  );

  // Keep the URL's token/code in sync with access as the user progresses
  // through the wizard, so refreshing on any step (confirm, assessment,
  // payment...) has something for the resume-on-reload effect above to key
  // off — otherwise a refresh always lands back on 'landing'.
  useEffect(() => {
    if (!access.token && !access.code) return;
    setSearchParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (access.token) next.set('token', access.token);
        if (access.code) next.set('code', access.code);
        // An ads reminder link has done its job once the visitor has access.
        next.delete('reminder');
        return next;
      },
      { replace: true },
    );
  }, [access.token, access.code, setSearchParams]);

  const isAgencyProperty = prospect?.audience === 'agent' || report?.audience === 'agent';
  // Initial scan, Your details, Preview & pay, Analyst review, Full report.
  const reviewStepIndex =
    step === 'confirm' ? (showDetailsForm ? 2 : 1)
      : step === 'assessment' || step === 'payment' ? 3
        : step === 'success' && prospect?.report_on_hold ? 4
          : step === 'success' || step === 'report' ? 5
            : 1;
  // /offer: paid, and the expert review isn't finished ("Your analyst is on it").
  const heldForExpert = expert && step === 'success' && !!prospect?.report_on_hold;

  const handleBackToListings = async () => {
    const saved = readAgencyToken();
    if (saved) {
      navigate(`/check/agent?token=${encodeURIComponent(saved)}`);
      return;
    }
    try {
      if (access.token) {
        const { token } = await getAgencyPortfolioToken(access.token);
        navigate(`/check/agent?token=${encodeURIComponent(token)}`);
        return;
      }
    } catch {
      // Fall through to the code page.
    }
    navigate('/check/agent');
  };

  const handleGoBack = () => {
    if (review) {
      if (step === 'confirm' && showDetailsForm) setShowDetailsForm(false);
      else if (step === 'confirm' || step === 'not_found') setStep('landing');
      else if (step === 'payment' || step === 'assessment') {
        setShowDetailsForm(true);
        setStep('confirm');
      } else if (step === 'report') setStep('success');
      else navigate(-1);
      return;
    }
    // An agency's copy was opened from its /check/agent portfolio: back there.
    if (step === 'confirm' && prospect?.audience === 'agent' && !ads) navigate('/check/agent');
    else if (step === 'confirm' && ads === 'owner' && showDetailsForm && !sellerNav) setShowDetailsForm(false);
    else if (step === 'not_found' || step === 'confirm') setStep('landing');
    else if (step === 'assessment') setStep('confirm');
    else if (step === 'payment') setStep('assessment');
    else if (step === 'success') setStep('payment');
    else if (step === 'report') setStep('success');
    else navigate(-1);
  };

  const handleLandingSubmit = async (code: string) => {
    setLoading(true);
    setError('');
    setStep('finding');
    try {
      const data = await lookupProspect(code);
      setProspect(data);
      fireProspectLeadPixel(data);
      setAccess({ code: data.property_code });
      if (data.is_unlocked) {
        try {
          setReport(await getProspectReport({ code: data.property_code }));
          setStep('report');
        } catch {
          setStep('assessment');
        }
      } else {
        setStep(data.has_contact_details ? 'assessment' : 'confirm');
      }
    } catch {
      setStep('not_found');
    } finally {
      setLoading(false);
    }
  };

  const handleAdsSubmit = async (listingUrl: string, details?: ManualListingDetails) => {
    if (!ads) return;
    setLastListingUrl(listingUrl);
    setLoading(true);
    setError('');
    setStep('finding');
    try {
      const started = await startAdsAssessment({
        listing_url: listingUrl, audience: ads, channel, reminder_token: query.reminder,
        manual_address: details?.address, manual_price: details?.price,
      });
      setManualNeeded(null);
      if (started.prefill?.email) setPrefill(started.prefill);
      const data = await getProspectPreview({ token: started.token });
      setProspect(data);
      fireLeadEvents(data);
      setAccess({ token: started.token, code: data.property_code });
      if (metaFunnel) {
        sendMetaFunnelEvent('PropertyFound', { access: { token: started.token }, propertyCode: data.property_code,
          params: { content_ids: [data.property_code] } });
      }
      if (data.is_unlocked && data.report_on_hold) {
        setStep('success');
      } else if (data.is_unlocked) {
        try {
          setReport(await getProspectReport({ token: started.token }));
          setStep('report');
        } catch {
          setStep('assessment');
        }
      } else {
        setShowDetailsForm(review ? false : ads !== 'owner');
        setStep(data.has_contact_details ? (review ? 'payment' : 'assessment') : 'confirm');
      }
    } catch (e) {
      const message = (e as Error).message;
      if ((e as Error & { code?: string }).code === MANUAL_DETAILS_NEEDED) {
        setManualNeeded({ url: listingUrl.trim(), message });
        setError('');
        setStep('landing');
        return;
      }
      setManualNeeded(null);
      if (metaFunnel) sendMetaFunnelEvent('ListingLinkError', { errorType: listingErrorType(e) });
      setError(message && message !== 'request_failed'
        ? message
        : 'We couldn’t assess that listing just now. Please check the link and try again.');
      setStep('landing');
    } finally {
      setLoading(false);
    }
  };

  const handleDetailsSubmit = async (fields: { full_name: string; email: string; mobile_number: string; marketing_opt_in?: boolean }) => {
    setLoading(true);
    setError('');
    try {
      await submitProspectDetails({ ...fields, token: access.token, property_code: access.code });
      // From here on Meta gets their hashed contact details (metaPixel.setMetaUserData),
      // starting with the Lead itself.
      if (metaFunnel && prospect) {
        await setMetaUserData({ fullName: fields.full_name, email: fields.email, phone: fields.mobile_number,
          prospectId: prospect.prospect_id });
        sendMetaFunnelEvent('Lead', { access, propertyCode: prospect.property_code,
          params: { content_ids: [prospect.property_code], content_category: 'stale_listings_prospect' } });
      }
      // Functional, so a report that landed in the meantime (the poll above) isn't undone.
      setProspect((p) => (p ? { ...p, has_contact_details: true } : p));
      setStep(review ? 'payment' : 'assessment');
    } catch (e: any) {
      setError('We could not save your details. Please check them and try again.');
    } finally {
      setLoading(false);
    }
  };

  const loadReport = async () => {
    const data = await getProspectReport(access);
    setReport(data);
    return data;
  };

  // The full (paid) 20-factor write runs in the background after payment and
  // takes about a minute. Until it lands, keep checking, so the customer gets
  // the full report on this page rather than the free preview's text.
  const reportIsV2 = Boolean(report && (report.report_data?.version === 2 || (report.report_data?.factors || []).length));
  const reportPending = Boolean(report && reportIsV2 && report.payment_status === 'completed' && !report.report_expanded);
  useEffect(() => {
    if (!reportPending || !(access.token || access.code)) return;
    let cancelled = false;
    let tries = 0;
    let timer = 0;
    const tick = async () => {
      tries += 1;
      try {
        const fresh = await getProspectReport(access);
        if (cancelled) return;
        if (fresh.report_expanded || tries >= 60) {
          setReport({ ...fresh, report_expanded: true });
          return;
        }
      } catch {
        // keep trying; a network blip shouldn't strand the customer
      }
      if (!cancelled) timer = window.setTimeout(tick, 4000);
    };
    timer = window.setTimeout(tick, 3000);
    return () => { cancelled = true; window.clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reportPending, access.token, access.code]);

  // createProspectCheckout (unlike getProspectReport/getProspectPaymentStatus)
  // matches the backend schema field name property_code, not access's own
  // code field - spreading `access` straight into it sends a `code` key the
  // backend's checkout endpoint doesn't recognize, so every checkout call
  // must translate through this instead of `...access`.
  const checkoutAccess = () => (access.token ? { token: access.token } : { property_code: access.code });

  // Paid (or a promo code took the price to nothing). The analyst-review
  // funnel's report is usually still with the analyst, so it shows that wait rather
  // than the report.
  const afterUnlock = async () => {
    if (review || expert) {
      const fresh = await getProspectPreview(access.token ? { token: access.token } : { code: access.code });
      setProspect(fresh);
      if (!fresh.report_on_hold) await loadReport();
    } else {
      await loadReport();
    }
    setStep('success');
  };

  const handlePayCard = async () => {
    if (metaFunnel && prospect) {
      sendMetaFunnelEvent('AddPaymentInfo', { access, propertyCode: prospect.property_code, params: checkoutPixelParams(prospect) });
    }
    setLoading(true);
    setError('');
    try {
      const redirectUrl = withPaidMarker(window.location.href, 'card', adsCompletePath);
      const result = await createProspectCheckout({
        ...checkoutAccess(), payment_method: 'card', redirect_url: redirectUrl,
        addons: sellerNav ? PACKAGE_ADDONS[pkg] : undefined,
      });
      if (result.unlocked) {
        await afterUnlock();
      } else if (result.checkout_url) {
        window.location.href = result.checkout_url;
      }
    } catch {
      setError('We could not start checkout. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  const handleApplyPromo = async (code: string) => {
    setLoading(true);
    setError('');
    try {
      // payment_method here is a required field but irrelevant once a valid
      // promo_code is present — the backend unlocks on the code alone before
      // it ever looks at how payment would otherwise have been taken.
      const result = await createProspectCheckout({ ...checkoutAccess(), payment_method: 'card', promo_code: code });
      if (result.unlocked) {
        await afterUnlock();
        // A new address (a history entry, not a replacement, so page-view
        // tracking sees it) that says this unlock was a promo code.
        const address = paidAddress(window.location.href, 'promo', adsCompletePath);
        navigate({ pathname: address.pathname, search: address.search });
      } else {
        setError('That promo code is not valid. Please check it and try again.');
      }
    } catch (err) {
      // An agency code with no reports left, or turned off (app/services/agency_promo.py).
      const e = err as Error & { code?: string };
      setError(e.code === 'promo_used_up' || e.code === 'promo_inactive' ? e.message : 'We could not apply that code. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  const handlePayBankTransfer = async () => {
    setLoading(true);
    setError('');
    try {
      const result = await createProspectCheckout({ ...checkoutAccess(), payment_method: 'bank_transfer' });
      if (result.unlocked) {
        await afterUnlock();
        return;
      }
      setBankDetails({
        reference: result.bank_transfer_reference || '',
        accountName: result.bank_transfer_account_name || '',
        accountNumber: result.bank_transfer_account_number || '',
        bankName: result.bank_transfer_bank_name || '',
      });
      // Poll for the admin to mark the bank transfer paid, same idea as the
      // existing SumUp payment-status polling — check every 15s so the
      // homeowner doesn't have to manually refresh once it's confirmed.
      const handle = window.setInterval(async () => {
        try {
          const status = await getProspectPaymentStatus(access);
          if (status.payment_status === 'completed') {
            window.clearInterval(handle);
            setBankDetails(null);
            await afterUnlock();
          }
        } catch {
          // ignore transient poll failures
        }
      }, 15000);
      setPollHandle(handle);
    } catch {
      setError('We could not retrieve bank transfer details. Please try again.');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => () => {
    if (pollHandle) window.clearInterval(pollHandle);
  }, [pollHandle]);

  // The analyst-review funnel has no separate Assessment: its Preview & pay is the
  // page after the details (and where a returning visitor with details lands).
  useEffect(() => {
    if (review && step === 'assessment') setStep('payment');
  }, [review, step]);

  // Each step is a new screen: start it at the top rather than wherever the
  // button that led to it was.
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [step, showDetailsForm]);

  // Reaching Payment starts the ads leads' checkout-recovery emails if they
  // leave without paying (the backend keeps only the first visit).
  const paymentVisitRecorded = useRef(false);
  useEffect(() => {
    if (step !== 'payment' || paymentVisitRecorded.current || !(access.token || access.code)) return;
    paymentVisitRecorded.current = true;
    void recordCheckoutVisit(checkoutAccess());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step, access.token, access.code]);

  const handleViewReport = async () => {
    if (!report) {
      setLoading(true);
      try {
        await loadReport();
      } finally {
        setLoading(false);
      }
    }
    setStep('report');
  };

  const handleOpenDashboard = async () => {
    try {
      const { url } = await getProspectDashboardLink(access);
      navigate(url);
    } catch (err) {
      setError((err as Error).message || 'Could not open your dashboard. Please try again.');
    }
  };

  const handleDownloadPdf = async () => {
    if (isAgencyProperty) {
      // An agency's report is a PDF built on the server (all its figures,
      // laid out for A4), not a print of the page.
      try {
        await downloadAgentReportPdf(access, readAgentFee());
      } catch (err) {
        setError((err as Error).message);
      }
      return;
    }
    // The homeowner's report too: generated on the server (report_v2_pdf.py),
    // from the success step or the report, without opening the report first.
    setPdfState({ busy: true, error: '' });
    try {
      await downloadReportPdf(access);
      setPdfState({ busy: false, error: '' });
    } catch (err) {
      const message = (err as Error).message || 'We could not create the PDF just now. Please try again.';
      setPdfState({ busy: false, error: message });
      if (step === 'success') setError(message);
    }
  };

  if (bootLoading) {
    return (
      <div className="slw-page">
        <Header nav={sellerNav} />
        <FindingStep />
        <Footer />
        <WizardStyles />
        {ads && <AdsStyles />}
      </div>
    );
  }

  if (step === 'landing' && ads && landing) {
    return <>{landing({ onSubmit: handleAdsSubmit, loading, error, listingUrl: lastListingUrl, manual: manualNeeded })}</>;
  }

  return (
    <div className={`slw-page${isAgencyProperty ? ' slw-agent' : ''}${ads ? ' slw-ads' : ''}`}>
      <Header nav={sellerNav} />
      <div className="slw-shell">
        {step !== 'landing' && step !== 'finding' && !(review && step === 'success') && !heldForExpert && (
          <div className="slw-backrow">
            <GoBack onClick={handleGoBack} />
            {isAgencyProperty && !ads && <BackToListings onClick={handleBackToListings} />}
          </div>
        )}
        {step !== 'landing' && step !== 'finding' && !review && !heldForExpert && <Stepper step={step} ads={!!ads} />}
        {step !== 'landing' && step !== 'finding' && review && <ReviewStepper active={reviewStepIndex} />}
        {heldForExpert && <ReviewStepper active={4} />}
        <main className="slw-main">
          {step === 'landing' && !ads && <LandingStep onSubmit={handleLandingSubmit} loading={loading} error={error} />}
          {step === 'landing' && ads && (
            <LandingStep
              onSubmit={handleLandingSubmit}
              loading={loading}
              error={error}
              heading={ADS_COPY[ads].heading}
              copy={ADS_COPY[ads].copy}
              discover={ADS_COPY[ads].discover}
              afterValue={sellerNav ? <SellerHowItWorks /> : undefined}
              hideRating={Boolean(sellerNav)}
              value={ADS_COPY[ads].value}
              form={<AdsListingForm audience={ads} channel={channel} onSubmit={handleAdsSubmit} loading={loading} error={error} welcomeName={welcomeName} manual={manualNeeded} note={sellerNav ? <PreviewPriceNote refund /> : undefined} button={sellerNav ? 'Get My Free Preview' : undefined} />}
              afterForm={expert ? (
                <p className="slw-offer-line">
                  <span className="slw-offer-pill">Limited-time offer</span>
                  <span>Full report <s className="slw-was-price">{formatGbp(USUAL_PRICE)}</s> <b>{formatGbp(reportPrice(OFFER_PRICE))}</b></span>
                </p>
              ) : undefined}
              beforeStats={showRecentStrip ? <div className="slw-recent-strip"><RecentAssessmentsStrip wide anonymous={Boolean(sellerNav)} /></div> : undefined}
            />
          )}
          {step === 'landing' && sellerNav && <><SellerFaq /><TrustFootnote /></>}
          {step === 'finding' && (ads ? <AdsAnalysingStep /> : <FindingStep />)}
          {step === 'not_found' && <NotFoundStep onTryAgain={() => setStep('landing')} />}
          {review && step === 'confirm' && prospect && !showDetailsForm && waitingForReport && reportPendingStep}
          {review && step === 'confirm' && prospect && !showDetailsForm && !waitingForReport && (
            <ReviewScanStep
              prospect={prospect}
              access={access}
              totalFactors={totalFactorsFor(prospect)}
              onContinue={() => setShowDetailsForm(true)}
              onChangeLink={() => setStep('landing')}
            />
          )}
          {review && step === 'confirm' && prospect && showDetailsForm && (
            <ReviewDetailsStep
              prospect={prospect}
              totalFactors={totalFactorsFor(prospect)}
              onSubmit={handleDetailsSubmit}
              loading={loading}
              error={error}
              initial={prefill}
            />
          )}
          {review && step === 'payment' && prospect && waitingForReport && reportPendingStep}
          {review && step === 'payment' && prospect && !waitingForReport && (
            <ReviewPreviewPayStep
              prospect={prospect}
              totalFactors={totalFactorsFor(prospect)}
              onPay={handlePayCard}
              onApplyPromo={handleApplyPromo}
              loading={loading}
              error={error}
            />
          )}
          {(review || heldForExpert) && step === 'success' && prospect?.report_on_hold && (
            <ReviewInProgressStep
              prospect={prospect}
              totalFactors={totalFactorsFor(prospect)}
              notice={heldForExpert && params.get('addon') === 'paid'
                ? 'Your add-on order is confirmed too. Our team will email you about it.'
                : undefined}
            />
          )}
          {!review && step === 'confirm' && prospect && sellerNav && (
            <SellerConfirmStep
              prospect={prospect}
              onSubmit={handleDetailsSubmit}
              onBack={() => setStep('landing')}
              onStart={() => { if (metaFunnel) sendMetaFunnelEvent('AssessmentStarted', { access, propertyCode: prospect.property_code }); }}
              loading={loading}
              error={error}
              initial={prefill}
            />
          )}
          {!review && step === 'confirm' && prospect && ads === 'owner' && !showDetailsForm && !sellerNav && (
            <AdsSellerSummary
              prospect={prospect}
              access={access}
              totalFactors={totalFactorsFor(prospect)}
              onContinue={() => {
                setShowDetailsForm(true);
                if (metaFunnel) sendMetaFunnelEvent('AssessmentStarted', { access, propertyCode: prospect.property_code });
              }}
              expert={expert}
            />
          )}
          {!review && step === 'confirm' && prospect && showDetailsForm && !sellerNav && (
            <ConfirmStep prospect={prospect} onSubmit={handleDetailsSubmit} loading={loading} error={error} initial={prefill} />
          )}
          {!review && (step === 'assessment' || step === 'payment') && prospect && waitingForReport && reportPendingStep}
          {!review && step === 'assessment' && prospect && !waitingForReport && sellerNav && (
            <SellerAssessment
              prospect={prospect}
              access={access}
              onChoose={(choice) => {
                setPkg(choice);
                if (metaFunnel) {
                  sendMetaFunnelEvent('InitiateCheckout', { access, propertyCode: prospect.property_code, params: checkoutPixelParams(prospect) });
                }
                setStep('payment');
              }}
            />
          )}
          {!review && step === 'assessment' && prospect && !waitingForReport && !sellerNav && (
            <AssessmentStep
              prospect={prospect}
              access={access}
              onUnlock={() => {
                if (metaFunnel) {
                  sendMetaFunnelEvent('InitiateCheckout', { access, propertyCode: prospect.property_code, params: checkoutPixelParams(prospect) });
                }
                setStep('payment');
              }}
              expert={expert}
            />
          )}
          {!review && step === 'payment' && prospect && !waitingForReport && (
            <PaymentStep
              prospect={prospect}
              onPayCard={handlePayCard}
              onPayBankTransfer={handlePayBankTransfer}
              onApplyPromo={handleApplyPromo}
              bankDetails={bankDetails}
              loading={loading}
              error={error}
              expert={expert}
              reassure={reassureAtCheckout}
              guarantee={!!sellerNav}
              extras={sellerNav ? packageExtras(pkg) : []}
              codeLink={ads === 'owner' && (channel === 'meta' || channel === 'campaign')}
            />
          )}
          {step === 'success' && prospect && !((review || heldForExpert) && prospect.report_on_hold) && (
            <SuccessStep prospect={prospect} onViewReport={handleViewReport} onDownloadPdf={handleDownloadPdf} onOpenDashboard={handleOpenDashboard} error={error} pdfBusy={pdfState.busy} />
          )}
          {step === 'report' && report && report.audience === 'agent' && (
            <AgentFullReport
              access={access}
              report={report}
              onReportChange={setReport}
              onOpenRecommendation={() => setShowRecommendation(true)}
              onOpenDashboard={handleOpenDashboard}
            />
          )}
          {step === 'report' && report && report.audience !== 'agent' && (
            <FullReportStep report={report} access={access} onReportChange={setReport} onOpenRecommendation={() => setShowRecommendation(true)} onDownloadPdf={handleDownloadPdf} onOpenDashboard={handleOpenDashboard} pdfState={pdfState} nextStepsPath={journey ? `/${journey}/next-steps` : undefined} />
          )}
        </main>
      </div>
      <Footer />
      {showRecommendation && (
        <RecommendationModal
          contactName={report?.contact_name || ''}
          actions={report?.report_data?.action_plan || []}
          onClose={() => setShowRecommendation(false)}
        />
      )}
      <WizardStyles />
      {ads && <AdsStyles />}
      {sellerNav && <SellerInfoStyles />}
      {sellerNav && <SellerFunnelStyles />}
      {(review || expert) && <ReviewStyles />}
    </div>
  );
};

export const WizardStyles = () => (
  <style>{`
    .slw-page{font-family:'Inter','Plus Jakarta Sans',sans-serif;color:#1f2024;background:#fff;min-height:100vh;display:flex;flex-direction:column}
    /* An agency's pages use the Stale Listings type: Plus Jakarta Sans
       headings, Inter text (as /stale-listings/sellers), not Right Grotesk. */
    .slw-agent h1,.slw-agent h2,.slw-agent h3,.slw-agent h4,.slw-agent .slw-price-box b,.slw-agent .slw-report-summary-card b,
    .slw-agent .slw-recommendation-callout b,.slw-agent .slw-modal-head h2{font-family:'Plus Jakarta Sans','Inter',sans-serif!important;letter-spacing:-0.03em}
    .slw-agent .slw-hero h1,.slw-agent .slw-confirm h1,.slw-agent .slw-assessment h1,.slw-agent .slw-payment h1,.slw-agent .slw-success h1,
    .slw-agent .slw-not-found h1,.slw-agent .slw-portfolio-head h1,.slw-agent .lmd-h1{font-weight:800}
    .slw-agent .slw-assess-heading,.slw-agent .slw-agent-note h3,.slw-agent .slw-unlock-cta-copy h2,.slw-agent .lmd-h2,
    .slw-agent .slw-section-heading,.slw-agent .slw-recommendation-callout b{font-weight:700}
    /* The ads and analyst-review pages (/assess/..., /g/..., /review/...)
       use the /stale-listings home page's heading type on every step:
       Plus Jakarta Sans ExtraBold, -0.03em, 110% line height, #1F1F1E.
       ".slw-page.slw-ads" outranks each step's own heading rule. Property
       addresses keep their own Bricolage Grotesque style. */
    .slw-page.slw-ads h1,.slw-page.slw-ads h2,.slw-page.slw-ads h3,.slw-page.slw-ads h4,.slw-page.slw-ads .slw-price-box b,
    .slw-page.slw-ads .slw-report-summary-card b,.slw-page.slw-ads .slw-recommendation-callout b{font-family:'Plus Jakarta Sans','Inter',sans-serif;letter-spacing:-0.03em;color:#1F1F1E}
    .slw-page.slw-ads h1,.slw-page.slw-ads h2,.slw-page.slw-ads .slw-price-box b{font-weight:800;line-height:110%}
    .slw-page.slw-ads h3,.slw-page.slw-ads h4{font-weight:700;line-height:130%}
    .slw-page.slw-ads .slw-assess-heading,.slw-page.slw-ads .slw-unlock-cta-copy h2,.slw-page.slw-ads .slw-section-heading{font-size:34px;line-height:44px}
    .slw-page.slw-ads .slw-unlock-cta-copy h2,.slw-page.slw-ads .slw-modal-head h2{color:inherit}
    .slw-page.slw-ads .slw-confirm-details h2{font-family:'Bricolage Grotesque',sans-serif;font-weight:300;line-height:100%}
    .slw-page.slw-ads .slw-assess-property-info h2,.slw-page.slw-ads .slw-payment-summary h2{font-family:'Bricolage Grotesque',sans-serif;font-weight:500;line-height:100%}
    .slw-page.slw-ads .slw-discover-title{font-family:'Inter',sans-serif;font-weight:700;letter-spacing:-0.02em}
    .slw-page.slw-ads .slw-value-section h2{font-size:34px;line-height:44px}
    .slw-page.slw-ads .slw-value-grid h3{font-size:20px;line-height:130%;letter-spacing:-0.02em}
    @media (max-width:768px){
      .slw-page.slw-ads .slw-value-section h2{font-size:28px;line-height:36px}
      .slw-page.slw-ads .slw-value-grid h3{font-size:18px}
      .slw-page.slw-ads .slw-assess-heading,.slw-page.slw-ads .slw-unlock-cta-copy h2,.slw-page.slw-ads .slw-section-heading{font-size:28px;line-height:36px}
    }
    body.slw-prospect-active{overflow-x:hidden}
    .slw-page *{box-sizing:border-box}
    .slw-header{display:flex;align-items:center;justify-content:space-between;padding:16px max(24px,calc((100vw - 1240px)/2));border-bottom:1px solid #eee;position:relative}
    .slw-logo-link{display:inline-flex;align-items:center;text-decoration:none;color:inherit}
    .slw-footer{display:flex;align-items:center;justify-content:space-between;gap:20px;padding:24px max(24px,calc((100vw - 1240px)/2));border-top:1px solid #eee;color:#2f3034;font-size:13px;font-weight:700}
    .slw-footer-links{display:flex;gap:20px}
    .slw-footer-links a{color:#2f3034;text-decoration:none}
    .slw-logo-mark{width:137px;height:52px;display:block;object-fit:contain}
    .slw-nav{display:flex;gap:32px;font-weight:600;font-size:15px}
    .slw-nav a{color:#111;text-decoration:none}
    .slw-burger{display:none;flex-direction:column;gap:4px;background:none;border:none;cursor:pointer;padding:8px}
    .slw-burger span{width:22px;height:2px;background:#111;display:block}
    .slw-mobile-nav{position:absolute;top:100%;left:0;right:0;background:#fff;border-bottom:1px solid #eee;display:flex;flex-direction:column;padding:12px 20px;gap:14px;font-weight:600;z-index:20}
    .slw-mobile-nav a{color:#111;text-decoration:none}

    .slw-shell{max-width:1240px;margin:0 auto;width:min(calc(100% - 200px),1240px);flex:1}
    .slw-goback{display:flex;align-items:center;gap:8px;background:none;border:none;color:#666;font-size:14px;cursor:pointer;padding:58px 0 0;font-family:inherit}
    .slw-backrow{display:flex;align-items:flex-end;justify-content:space-between;gap:12px;flex-wrap:wrap}
    .slw-back-listings{display:flex;align-items:center;gap:8px;background:#f7ecfc;border:1px solid #ecd5f7;color:#A409D2;border-radius:999px;padding:9px 16px;font-size:14px;font-weight:700;cursor:pointer;font-family:inherit}
    .slw-back-listings:hover{background:#f1dcfb}
    .slw-stepper-wrap{overflow-x:auto;margin:48px 0 36px;-ms-overflow-style:none;scrollbar-width:none}
    .slw-stepper-wrap::-webkit-scrollbar{display:none}
    .slw-stepper{display:flex;align-items:center;justify-content:space-between;list-style:none;margin:0;padding:0;white-space:nowrap;font-size:15px;font-weight:700;color:#26313d}
    .slw-stepper li{display:flex;align-items:center;gap:24px}
    .slw-step-sep{width:56px;height:1px;background:#e2e4e8;margin:0}
    .slw-step-active{color:#A409D2}
    .slw-step-done{color:#111}
    .slw-main{padding:0 0 80px}

    .slw-accent{color:#A409D2}
    .slw-hero{text-align:center;max-width:760px;margin:48px auto 0;position:relative;z-index:2;padding-bottom:34px}
    .slw-hero h1{font-family:'Right Grotesk','Bricolage Grotesque',sans-serif;font-weight:900;font-size:56px;line-height:100%;letter-spacing:0;text-align:center;text-box-trim:both;text-box-edge:cap alphabetic;margin:0;color:#202124}
    .slw-hero-copy{font-family:'Inter',sans-serif;font-weight:500;color:#334155;font-size:16px;line-height:150%;letter-spacing:-0.02em;text-align:center;text-box-trim:both;text-box-edge:cap alphabetic;margin:18px auto 0;max-width:590px}
    .slw-id-form{margin:24px auto 0;max-width:560px}
    .slw-id-input{display:flex;align-items:center;gap:18px;background:#eef0f2;border-radius:12px;padding:16px 18px;color:#111}
    .slw-id-input input{border:none;background:none;outline:none;font-size:16px;flex:1;color:#111;font-family:inherit}
    .slw-id-input input::placeholder{color:#9aa0a6}
    .slw-id-hint{display:flex;align-items:center;justify-content:center;gap:8px;color:#334155;font-size:13px;margin:10px 0 0;white-space:nowrap}
    .slw-info-dot{display:inline-flex;align-items:center;justify-content:center;width:16px;height:16px;border-radius:50%;background:#A409D2;color:#fff;font-size:11px;font-style:italic;font-weight:700;flex:none}
    .slw-id-submit{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);clip-path:inset(50%);white-space:nowrap;padding:0;border:0}
    .slw-error{color:#c02626;font-size:14px;margin:10px 0 0}

    .slw-discover-title{font-family:'Inter',sans-serif;font-weight:700;font-size:18px;letter-spacing:-0.02em;text-align:center;color:#202124;margin:36px 0 18px}
    .slw-discover-grid{display:grid;grid-template-columns:1fr 1fr;column-gap:48px;row-gap:16px;list-style:none;padding:0;margin:0 auto;max-width:600px}
    .slw-discover-grid li{display:flex;align-items:center;justify-content:center;gap:10px;font-family:'Inter',sans-serif;font-size:14.5px;font-weight:500;color:#202124;text-align:left}
    .slw-discover-grid li svg{flex:none}
    .slw-discover-full{grid-column:1 / -1;justify-content:center}

    .slw-stats{display:flex;justify-content:center;gap:64px;margin:0}
    .slw-stats b{font-family:'Righteous',cursive;font-weight:400;font-size:32px;line-height:120%;letter-spacing:-0.03em;text-box-trim:both;text-box-edge:cap alphabetic;display:block;color:#202124}
    .slw-stats span{color:#334155;font-size:13px;line-height:1.55}
    .slw-rating{display:flex;align-items:center;justify-content:center;gap:10px;margin:20px 0 0;font-size:14px;font-weight:700}
    .slw-rating b{font-family:'Inter',sans-serif;font-weight:700;font-size:16px;line-height:150%;letter-spacing:-0.02em;text-box-trim:both;text-box-edge:cap alphabetic}
    .slw-trustpilot-stars{display:inline-flex;gap:3px}
    .slw-trustpilot-stars i{background:#00b67a;color:#fff;width:22px;height:22px;display:inline-flex;align-items:center;justify-content:center;font-style:normal;font-size:13px;border-radius:3px}

    .slw-hero-image{height:560px;border-radius:0;margin:-130px calc(50% - 50vw) 0;background:#fff;position:relative;overflow:hidden;z-index:1}
    .slw-hero-image::before{content:"";position:absolute;left:0;right:0;top:0;height:180px;background:linear-gradient(180deg,#fff 0%,rgba(255,255,255,.9) 30%,rgba(255,255,255,.4) 65%,rgba(255,255,255,0) 100%);z-index:2;pointer-events:none}
    /* background-size:cover on this specific image/container combo left
       ~zero vertical surplus (the image's own aspect ratio is close to
       the container's once scaled to cover), so the earlier fixed-pixel
       offset (-204px, from "move the image up 40%") pushed past the
       actual scaled image entirely — the container's own #fff fallback
       showed through at the bottom, which read as "the card isn't on
       the image". auto 140% forces real surplus height so any
       background-position-y percentage is always safe, regardless of
       viewport width, instead of a pixel value that can silently run
       out of image. */
    .slw-hero-image::after{content:"";position:absolute;inset:0;background:url('/stale-listings/hero-house.png') center 35% / auto 140% no-repeat;z-index:1}
    .slw-hero-stats-card{position:absolute;left:50%;top:62%;transform:translate(-50%,-50%);z-index:3;width:min(760px,90%);background:rgba(255,255,255,.62);backdrop-filter:blur(14px) saturate(140%);-webkit-backdrop-filter:blur(14px) saturate(140%);border-radius:20px;padding:32px 40px;box-shadow:0 24px 64px rgba(17,17,17,.18)}

    .slw-value-section{padding:72px 4px 64px}
    .slw-value-section h2{font-family:'Plus Jakarta Sans','Inter',sans-serif;font-weight:600;font-size:48px;line-height:120%;letter-spacing:-0.03em;text-box-trim:both;text-box-edge:cap alphabetic;margin:0 0 80px;color:#202124}
    .slw-value-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:46px}
    .slw-value-grid svg{color:#A409D2;margin-bottom:50px}
    .slw-value-grid h3{font-family:'Plus Jakarta Sans','Inter',sans-serif;font-size:32px;line-height:120%;letter-spacing:-0.03em;text-box-trim:both;text-box-edge:cap alphabetic;margin:0 0 14px;font-weight:600;color:#202124}
    .slw-value-grid p{color:#111;font-size:18px;line-height:1.45;margin:0}

    .slw-finding{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:20px;padding:120px 0;color:#555;font-size:16px}
    .slw-report-pending{gap:12px;text-align:center}
    .slw-report-pending p{margin:0;max-width:420px}
    .slw-report-pending b{color:#111}
    .slw-report-pending small{color:#777}
    .slw-report-pending .slw-btn-black{margin-top:8px;width:auto;min-width:220px;padding-left:40px;padding-right:40px}
    .slw-spinner{width:40px;height:40px;border-radius:50%;border:3px solid #eee;border-top-color:#A409D2;animation:slw-spin 0.8s linear infinite}
    @keyframes slw-spin{to{transform:rotate(360deg)}}

    .slw-confirm{max-width:none;margin:0 auto;text-align:center}
    .slw-confirm h1{font-family:'Right Grotesk','Bricolage Grotesque',sans-serif;font-weight:900;font-size:40px;line-height:100%;letter-spacing:-0.03em;text-align:center;text-box-trim:both;text-box-edge:cap alphabetic;margin:0 0 12px;color:#202124}
    .slw-confirm-copy{font-family:'Inter',sans-serif;font-weight:500;color:#334155;margin:0 0 38px;font-size:20px;line-height:150%;letter-spacing:-0.02em;text-box-trim:both;text-box-edge:cap alphabetic}
    .slw-confirm-card{display:grid;grid-template-columns:1fr 1fr;gap:0;border:1px solid #eee;border-radius:16px;overflow:hidden;text-align:left;background:#fff}
    .slw-confirm-image{min-height:542px;background-size:cover;background-position:center;background-color:#e5e7eb}
    .slw-confirm-details{padding:36px 40px;display:flex;flex-direction:column;justify-content:center}
    .slw-confirm-details h2{font-family:'Bricolage Grotesque',sans-serif;font-size:40px;font-weight:300;letter-spacing:-0.03em;text-box-trim:both;text-box-edge:cap alphabetic;margin:0 0 14px;line-height:100%;color:#202124}
    .slw-confirm-price{font-family:'Bricolage Grotesque',sans-serif;color:#A409D2;font-size:32px;font-weight:500;line-height:100%;letter-spacing:-0.03em;text-box-trim:both;text-box-edge:cap alphabetic}
    .slw-badge{display:inline-block;align-self:flex-start;background:#fbeaff;color:#A409D2;font-size:12px;font-weight:700;padding:4px 12px;border-radius:20px;margin-top:8px}
    .slw-confirm-signals{display:flex;flex-direction:column;gap:12px;margin-top:22px;padding:16px 18px;background:#fdf6ff;border:1px solid #f3d9fb;border-radius:12px;color:#202124;font-family:'Inter',sans-serif;font-weight:500;font-size:17px;line-height:140%;letter-spacing:-0.01em}
    .slw-confirm-signals div{display:flex;align-items:flex-start;gap:10px}
    .slw-confirm-signals svg{flex:none;margin-top:1px;color:#A409D2}
    .slw-confirm-signals b{color:#A409D2;font-weight:700}
    .slw-confirm-signals b.slw-days{color:#EA580C}
    .slw-confirm-price-row{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:12px 20px}
    .slw-confirm-facts{display:flex;flex-direction:column;gap:8px;color:#333;font-family:'Inter',sans-serif;font-weight:500;font-size:15px;line-height:1.3;letter-spacing:-0.01em}
    .slw-confirm-facts span{display:flex;align-items:center;gap:7px;white-space:nowrap}
    .slw-confirm-facts svg{flex:none;width:17px;height:17px;color:#A409D2}
    .slw-details-form.slw-confirm-form{margin:28px 0 0;padding:28px 0 0;border:0;border-top:1px solid #eee;border-radius:0;box-shadow:none;max-width:none;background:none}
    .slw-details-form.slw-confirm-form .slw-btn-black{max-width:none;width:100%}
    .slw-confirm-form-heading{font-family:'Bricolage Grotesque',sans-serif;font-size:24px;font-weight:500;line-height:125%;letter-spacing:-0.02em;color:#202124;margin:0 0 22px}

    .slw-btn-black{background:#0a0a0a;color:#fff;border:none;border-radius:7px;padding:16px 24px;font-size:15px;font-weight:600;cursor:pointer;font-family:inherit;width:100%}
    .slw-btn-black:disabled{opacity:0.6;cursor:default}
    .slw-btn-outline{background:#fff;color:#111;border:1px solid #ddd;border-radius:7px;padding:16px 24px;font-size:15px;font-weight:600;cursor:pointer;font-family:inherit;width:100%;margin-top:12px}
    .slw-id-submit{display:none !important}

    .slw-not-found{max-width:520px;margin:62px auto 0;text-align:center}
    .slw-not-found-illustration{width:300px;margin:0 auto 34px;display:block}
    .slw-not-found h1{font-family:'Right Grotesk','Bricolage Grotesque',sans-serif;font-weight:900;font-size:39px;line-height:1;margin:0 0 18px;color:#202124}
    .slw-not-found p{color:#334155;margin:0 0 36px;font-size:16px;line-height:1.45}
    .slw-help-link{display:block;margin-top:18px;color:#A409D2;font-weight:700;text-decoration:none}

    .slw-details-form{text-align:left;background:#fff;border:1px solid #eee;border-radius:12px;padding:26px;margin:34px auto 0;box-shadow:0 16px 40px rgba(15,23,42,.08);max-width:891px}
    .slw-details-form label{display:block;font-size:12px;font-weight:600;margin-bottom:20px;color:#111}
    .slw-details-form input{width:100%;margin-top:8px;background:#f1f2f4;border:none;border-radius:12px;padding:18px 18px;font-size:15px;font-family:inherit;outline:none}
    .slw-phone-input{display:flex;align-items:center;gap:12px;background:#f1f2f4;border-radius:12px;padding:0 14px;margin-top:8px}
    .slw-phone-input input{background:none;padding:14px 0}
    .slw-consent{display:flex;gap:8px;color:#666;font-size:13px;line-height:1.5;margin:6px 0 22px}
    .slw-consent .slw-info-dot{margin-top:2px}
    .slw-details-form .slw-btn-black{max-width:190px;margin:18px auto 0;display:block;white-space:nowrap;padding:14px 18px;font-size:14px}

    /* Assessment step */
    .slw-assessment h1{font-family:'Right Grotesk','Bricolage Grotesque',sans-serif;font-weight:900;font-size:42px;line-height:1;margin:0 0 34px;color:#202124}
    .slw-assess-top{display:grid;grid-template-columns:2fr .85fr;gap:14px;background:#f5f6f8;border-radius:18px;padding:14px;margin-bottom:50px}
    .slw-assess-property{display:grid;grid-template-columns:1fr 1.05fr;gap:24px;background:#fff;border-radius:14px;padding:12px 24px 12px 12px;margin-right:0;align-items:center}
    .slw-assess-image{border-radius:10px;min-height:306px;background-size:cover;background-position:center;background-color:#e5e7eb}
    .slw-assess-property-info h2{font-family:'Bricolage Grotesque',sans-serif;font-size:42px;font-weight:500;margin:0 0 86px;line-height:1;color:#202124}
    .slw-assess-facts{display:grid;grid-template-columns:1fr 1fr;gap:24px;border-top:1px solid #e5e7eb;padding-top:22px}
    .slw-assess-facts div{display:flex;flex-direction:column;gap:4px}
    .slw-assess-facts span{color:#111;font-size:15px}
    .slw-assess-facts b{font-size:30px;line-height:1}
    .slw-assess-facts b.slw-fact-date{font-size:26px;white-space:nowrap}
    .slw-assess-gauge-card{background:#fff;border-radius:14px;padding:28px 20px;text-align:center;display:flex;flex-direction:column;align-items:center;justify-content:center}
    .slw-assess-gauge-card b{margin-top:6px;font-size:16px}
    .slw-assess-gauge-card p{color:#667085;font-size:13px;line-height:1.45;margin:8px 0 0;max-width:250px}
    .slw-gauge{display:flex;flex-direction:column;align-items:center;position:relative;max-width:100%;height:auto!important}
    .slw-gauge svg{max-width:100%;height:auto}
    .slw-gauge-score{margin-top:8px;font-size:15px;color:#666}
    .slw-gauge-score b{font-size:30px;color:#111}

    .slw-assess-heading{font-family:'Right Grotesk','Bricolage Grotesque',sans-serif;font-size:32px;line-height:1;margin:0 0 14px;color:#202124}
    .slw-assess-subheading{color:#4b5563;margin:0 0 28px;font-weight:700}
    /* /offer: who reviews the report, how soon, how it arrives. */
    .slw-expert-banner{display:flex;align-items:center;gap:20px;margin:4px 0 30px;padding:20px 24px;border-radius:18px;background:linear-gradient(120deg,#F7EEFC 0%,#FBF7FE 55%,#F3ECFB 100%);border:1px solid #EAD9F5}
    .slw-expert-icon{flex:none;width:56px;height:56px;border-radius:16px;background:#fff;color:#A409D2;display:flex;align-items:center;justify-content:center;box-shadow:0 1px 2px rgba(16,24,40,.06),0 0 0 1px #F0E2F9}
    .slw-expert-icon svg{width:30px;height:30px}
    .slw-expert-copy{flex:1 1 auto;min-width:0}
    .slw-expert-copy p{margin:0;font-size:17px;line-height:1.5;color:#2b2f36}
    .slw-expert-copy p b{color:#111;font-weight:700}
    .slw-expert-chips{display:flex;flex-wrap:wrap;gap:10px;margin-top:14px}
    .slw-expert-chips span{display:inline-flex;align-items:center;gap:8px;background:#fff;border:1px solid #EAD9F5;border-radius:999px;padding:8px 14px;font-size:14.5px;font-weight:600;color:#2b2f36}
    .slw-expert-chips svg{width:18px;height:18px;color:#A409D2;flex:none}
    .slw-expert-chips b{color:#A409D2;font-weight:800}
    .slw-views-notice.slw-views-notice-assess{margin:14px 0 0;font-size:14.5px}
    .slw-expert-pay-note{margin:12px 0 0;font-size:14px;line-height:1.5;color:#5f6368;text-align:center}
    @media (max-width:640px){
      .slw-expert-banner{flex-direction:column;align-items:flex-start;gap:14px;padding:18px}
      .slw-expert-icon{width:48px;height:48px;border-radius:14px}
      .slw-expert-copy p{font-size:15.5px}
      .slw-expert-chips span{font-size:13.5px;padding:7px 12px}
    }
    .slw-assess-findings-grid{display:grid;grid-template-columns:1fr 1.45fr;gap:32px;margin-bottom:60px}
    .slw-assess-findings-grid h3{font-size:17px;margin:0 0 28px;font-weight:800}
    .slw-finding-card{display:flex;gap:16px;border:2px solid #edf0f4;border-radius:14px;padding:20px;margin-bottom:14px;box-shadow:0 1px 0 rgba(15,23,42,.02)}
    .slw-finding-icon{font-size:20px;flex:none}
    .slw-finding-card b{display:block;margin-bottom:7px;font-size:17px;color:#202124}
    .slw-photo-badge{display:inline-flex;align-items:center;gap:5px;margin:0 0 7px;padding:3px 9px;border-radius:999px;background:#F3E8FD;color:#7A079C;font-size:12px;font-weight:700;letter-spacing:-0.01em}
    .slw-photo-badge svg{flex:none}
    .slw-verdict-tag{display:inline-block;margin:0 0 7px;padding:3px 10px;border-radius:999px;font-size:12px;font-weight:700;letter-spacing:-0.01em}
    .slw-tag-problem{background:#FDECEC;color:#B42318}
    .slw-tag-good{background:#E7F6EC;color:#1A7F4B}
    .slw-tag-check{background:#F1F0FB;color:#5A4AA8}
    .slw-factor-summary-card{justify-content:center;gap:14px}
    .slw-factor-summary-counts{display:flex;flex-wrap:wrap;gap:8px}
    .slw-factor-summary-counts .slw-verdict-tag{margin:0}
    .slw-factor-summary-pricing{margin:0;font-size:15px;line-height:1.45;color:#202124;font-weight:600}
    .slw-factor-summary-note{margin:0;font-size:13.5px;line-height:1.45;color:#5f6671}
    .slw-factor-summary-bars{display:grid;gap:4px;margin-top:6px}
    .slw-factor-grid{display:grid;grid-template-columns:repeat(2,1fr);gap:16px;margin:4px 0 8px}
    .slw-factor-card{background:#fff;border:1px solid #e8eaed;border-left:3px solid #c7ccd3;border-radius:14px;padding:20px 22px}
    .slw-factor-problem{border-left-color:#B42318}
    .slw-factor-working_well{border-left-color:#1A7F4B}
    .slw-factor-check_with_agent{border-left-color:#5A4AA8}
    .slw-factor-head{display:flex;align-items:flex-start;gap:11px;margin-bottom:12px}
    .slw-factor-num{flex:none;width:28px;height:28px;border-radius:8px;background:#f2f3f5;color:#6b7280;font-weight:700;font-size:13px;display:flex;align-items:center;justify-content:center;margin-top:1px}
    .slw-factor-titles{flex:1 1 auto;min-width:0}
    .slw-factor-titles h3{margin:0 0 7px;font-size:17px;font-weight:700;letter-spacing:-0.02em;color:#141414;line-height:1.22}
    .slw-factor-body{display:grid;gap:11px}
    .slw-factor-label{display:block;font-size:11px;font-weight:700;letter-spacing:0.04em;text-transform:uppercase;color:#9097a1;margin-bottom:3px}
    .slw-factor-body p{margin:0;font-size:14.5px;line-height:1.5;color:#353a42}
    .slw-factor-action{background:#f7f8fa;border-radius:10px;padding:11px 13px}
    /* The agent's figures form on Listing Engagement / Viewing-to-Offer (FactorFigures.tsx). */
    .slw-figs-open{display:flex;flex-direction:column;align-items:flex-start;gap:2px;width:100%;text-align:left;background:#f6f0fb;border:1px dashed #c9a6e3;border-radius:10px;padding:11px 13px;font:inherit;font-weight:700;font-size:14px;color:#5b2a86;cursor:pointer}
    .slw-figs-open span{font-weight:400;font-size:13px;color:#6b5a7a}
    .slw-figs-open:hover{background:#efe4f8}
    .slw-figs .slw-figs-done{margin:0 0 8px;font-size:12.5px;color:#0e7d4c;font-weight:600}
    .slw-figs-form{background:#faf7fd;border:1px solid #eadcf3;border-radius:12px;padding:14px;display:flex;flex-direction:column;gap:10px}
    .slw-figs .slw-figs-intro{margin:0;font-size:13.5px;color:#475569;line-height:1.45}
    .slw-figs-grid{display:grid;grid-template-columns:1fr 1fr;gap:10px}
    .slw-figs-grid label{display:flex;flex-direction:column;gap:4px;font-size:12.5px;line-height:1.3;color:#334155;font-weight:600}
    .slw-figs-grid input,.slw-figs-grid textarea{border:1px solid #d9dde3;border-radius:9px;padding:10px 12px;font:inherit;font-size:15px;font-weight:400;background:#fff;color:#1f1f1e;min-width:0;box-sizing:border-box;width:100%}
    .slw-figs-grid textarea{resize:vertical}
    .slw-figs-wide{grid-column:1 / -1}
    .slw-figs-actions{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
    .slw-figs-actions .slw-btn-black{width:auto;padding:11px 18px;margin:0}
    .slw-figs-cancel{background:none;border:0;font:inherit;font-size:14px;color:#64748b;cursor:pointer;padding:8px}
    .slw-figs .slw-figs-wait{margin:0;font-size:12.5px;color:#64748b}
    .slw-pdf-error{margin:-12px 0 16px;text-align:right}
    @media (max-width:640px){.slw-figs-grid{grid-template-columns:1fr}}
    @media (max-width:760px){.slw-factor-grid{grid-template-columns:1fr}.slw-factor-card{padding:16px 16px}}
    .slw-report-preparing{text-align:center;padding:90px 16px 120px;max-width:620px;margin:0 auto}
    .slw-report-preparing .slw-spinner{margin:0 auto 22px}
    .slw-report-preparing h1{font-family:'Plus Jakarta Sans','Inter',sans-serif;font-weight:800;font-size:30px;letter-spacing:-0.03em;margin:0 0 12px;color:#141414}
    .slw-report-preparing p{color:#475467;font-size:16px;line-height:1.55;margin:0}
    .slw-success-note{max-width:460px;margin:-4px auto 10px;color:#5f6671;font-size:14px;line-height:1.5;text-align:center}
    .slw-compare{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-bottom:6px}
    .slw-compare-card{background:#fff;border:1px solid #e8eaed;border-radius:14px;padding:18px 20px}
    .slw-compare-head{display:flex;flex-direction:column;gap:2px;margin-bottom:10px}
    .slw-compare-head b{font-size:16.5px;color:#141414}
    .slw-compare-head span{font-size:13px;color:#7a818c}
    .slw-compare-row{display:flex;justify-content:space-between;align-items:flex-start;gap:14px;padding:11px 0;border-top:1px solid #f0f1f3}
    .slw-compare-row > div:first-child{min-width:0}
    .slw-compare-row b{display:block;font-size:14px;color:#202124}
    .slw-compare-row span{display:block;font-size:12.5px;color:#7a818c;margin-top:2px}
    .slw-compare-price{text-align:right;flex:none}
    .slw-compare-you{background:#F5EDFB;border-radius:10px;border-top:none;padding:11px 12px;margin-bottom:2px}
    .slw-compare-you b{color:#7A079C}
    .slw-compare-median b{color:#141414}
    .slw-compare-empty{margin:4px 0 0;font-size:14px;line-height:1.5;color:#475467}
    .slw-compare-attr{display:block;margin-top:10px;font-size:11px;line-height:1.4;color:#9097a1}
    @media (max-width:760px){.slw-compare{grid-template-columns:1fr}}
    .slw-top-actions{list-style:none;margin:4px 0 8px;padding:0;display:grid;gap:12px}
    .slw-top-actions li{display:flex;gap:14px;align-items:flex-start;background:#fff;border:1px solid #e8eaed;border-left:3px solid #A409D2;border-radius:14px;padding:18px 20px}
    .slw-top-num{flex:none;width:30px;height:30px;border-radius:50%;background:#A409D2;color:#fff;font-weight:800;font-size:14px;display:flex;align-items:center;justify-content:center}
    .slw-top-actions b{display:block;font-size:16.5px;letter-spacing:-0.01em;color:#141414;margin:3px 0 6px}
    .slw-top-actions p{margin:0;font-size:14.5px;line-height:1.55;color:#353a42}
    .slw-plan30{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
    .slw-plan30-box{display:flex;flex-direction:column;align-items:stretch;text-align:left;font:inherit;color:inherit;width:100%;background:#fff;border:1px solid #e8eaed;border-radius:14px;padding:18px 20px;cursor:pointer;transition:border-color .12s,box-shadow .12s}
    .slw-plan30-box:hover,.slw-plan30-box:focus-visible{border-color:#A409D2;box-shadow:0 6px 22px rgba(164,9,210,.1);outline:none}
    .slw-plan30-box ul{flex:1 1 auto}
    .slw-plan30-open{display:block;margin-top:14px;font-style:normal;font-size:13.5px;font-weight:700;color:#A409D2}
    .slw-plan30-box span{display:block;color:#D35506;font-size:12px;font-weight:700;margin-bottom:6px}
    .slw-plan30-box b{display:block;font-size:16px;color:#141414;margin-bottom:10px}
    .slw-plan30-box ul{margin:0;padding-left:18px;display:grid;gap:7px;font-size:14px;line-height:1.45;color:#353a42}
    .slw-plan30-cta{display:flex;align-items:center;justify-content:space-between;gap:16px;margin:14px 0 4px;padding:16px 20px;background:#f7f8fa;border-radius:14px}
    .slw-plan30-cta p{flex:1 1 auto;min-width:0;margin:0;font-size:14px;line-height:1.5;color:#475467}
    .slw-plan30-cta .slw-btn-black{flex:none;width:auto;white-space:nowrap;padding-left:22px;padding-right:22px}
    @media (max-width:760px){.slw-plan30{grid-template-columns:1fr}.slw-plan30-cta{flex-direction:column;align-items:stretch}}
    .slw-nextsteps-bar{position:sticky;bottom:16px;z-index:20;display:flex;align-items:center;justify-content:space-between;gap:16px;margin:26px 0 0;padding:16px 22px;border-radius:16px;background:#141414;color:#fff;text-decoration:none;box-shadow:0 10px 30px rgba(16,17,21,.22)}
    .slw-nextsteps-bar-text{display:flex;flex-direction:column;gap:2px;min-width:0}
    .slw-nextsteps-bar-text b{font-family:'Plus Jakarta Sans','Inter',sans-serif;font-size:16px;letter-spacing:-0.02em}
    .slw-nextsteps-bar-text span{font-size:13.5px;color:#c9ced8}
    .slw-nextsteps-bar-cta{flex:none;font-weight:700;font-size:14.5px;background:#A409D2;padding:11px 18px;border-radius:10px;white-space:nowrap}
    @media (max-width:620px){.slw-nextsteps-bar{flex-direction:column;align-items:flex-start;gap:12px}.slw-nextsteps-bar-cta{align-self:stretch;text-align:center}}
    .slw-finding-card p{color:#475467;font-size:14px;line-height:1.42;margin:0}
    .slw-locked-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}
    .slw-locked-card{display:flex;flex-direction:column;align-items:flex-start;justify-content:flex-start;gap:28px;background:#f5f6f8;border-radius:10px;padding:18px;color:#737b86;font-size:14px;line-height:1.35;min-height:118px}
    .slw-locked-text{display:flex;flex-direction:column;gap:8px}
    .slw-locked-title{color:#2b2f36;font-size:15px;font-weight:500;line-height:1.3}
    .slw-locked-desc{color:#8a9099;font-size:13px;line-height:1.45}
    .slw-locked-card svg{flex:none;margin-top:1px}
    .slw-locked-grid + .slw-rating{margin:24px 0 0}

    .slw-agent-note{display:flex;align-items:center;gap:36px;background:#f7f3ff;border:1px solid #efe7fc;border-radius:18px;padding:32px 56px;margin:0 0 40px;color:#A409D2}
    .slw-agent-note svg{flex:none;width:64px;height:64px}
    .slw-agent-note h3{font-family:'Right Grotesk','Bricolage Grotesque',sans-serif;font-size:28px;font-weight:900;line-height:1.1;letter-spacing:-0.01em;margin:0 0 10px;color:#14121a}
    .slw-agent-note p{margin:0;color:#475467;font-size:17px;line-height:1.55;max-width:780px}
    .slw-unlock-cta{background:#f5f6f8;border-radius:18px;padding:32px;display:grid;grid-template-columns:1fr 1.08fr;gap:32px;align-items:center}

    /* Pay buttons on the assessment: under the score, beside the locked
       findings, on each locked card, the main pay box, and a bar pinned to
       the bottom of the screen the whole time. */
    .slw-btn-pay{background:#A409D2;color:#fff;border:none;border-radius:10px;padding:15px 22px;font-size:15px;font-weight:700;cursor:pointer;font-family:inherit;width:100%;box-shadow:0 6px 18px rgba(164,9,210,.28);transition:background .15s,transform .15s}
    .slw-btn-pay:hover{background:#8C07B4}
    .slw-btn-pay:active{transform:scale(.98)}
    .slw-btn-pay-lg{padding:19px 24px;font-size:17px}
    .slw-assessment .slw-price-box{background:none;border:none;padding:0;margin:4px 0 2px}
    .slw-gauge-pay{margin-top:18px;padding:13px 16px;font-size:14px}
    .slw-locked-head{display:flex;align-items:baseline;justify-content:space-between;gap:12px}
    .slw-locked-unlock{background:none;border:none;padding:0;color:#A409D2;font:inherit;font-size:15px;font-weight:700;cursor:pointer;white-space:nowrap}
    /* Limited-time offer (the /offer page's £59): the usual price crossed out, and a badge. */
    .slw-was-price{text-decoration:line-through;text-decoration-thickness:2px;opacity:.7;font-weight:500}
    /* /offer landing: the limited-time price under the form. /offer and
       /assess/seller: the recently-assessed strip just above the stats card. */
    .slw-offer-line{display:flex;align-items:center;justify-content:center;flex-wrap:wrap;gap:10px;margin:18px 0 0;font-family:'Inter',sans-serif;font-size:15px;color:#1F1F1E}
    .slw-offer-line b{color:#A409D2;font-weight:800}
    .slw-offer-line .slw-was-price{color:#737b86}
    .slw-recent-strip{position:relative;z-index:2;max-width:980px;margin:34px auto 0}
    /* The stats card sits close under the strip (about 90px on desktop). */
    .slw-recent-strip + .slw-hero-image{margin-top:-160px}
    @media (max-width:768px){.slw-recent-strip{margin-top:26px}.slw-recent-strip + .slw-hero-image{margin-top:-137px}}
    .slw-offer-pill{display:inline-block;align-self:center;font-size:11px;font-weight:700;letter-spacing:.03em;text-transform:uppercase;line-height:1.2;padding:5px 10px;border-radius:999px;background:#F3E6FB;color:#6B0890;white-space:nowrap}
    .slw-paybar-cta{display:flex;flex-direction:column;align-items:center;gap:6px}
    .slw-locked-unlock-wrap{display:inline-flex;align-items:center;justify-content:flex-end;gap:8px;flex-wrap:wrap}
    .slw-assess-gauge-card .slw-offer-pill{margin:4px 0 -4px}
    .slw-price-box .slw-offer-pill{margin-bottom:10px;font-size:11px;color:#6B0890}
    .slw-payment-breakdown .slw-offer-pill{margin-bottom:12px}
    .slw-locked-unlock:hover{text-decoration:underline}
    .slw-locked-card-btn{font:inherit;text-align:left;border:1px solid transparent;cursor:pointer;position:relative;transition:border-color .15s,background .15s}
    .slw-locked-card-btn:hover{border-color:#d9b8ec;background:#faf5fd}
    .slw-locked-cta{position:absolute;right:12px;top:14px;font-size:12px;font-weight:700;color:#A409D2;opacity:0;transition:opacity .15s}
    .slw-locked-card-btn:hover .slw-locked-cta,.slw-locked-card-btn:focus-visible .slw-locked-cta{opacity:1}
    .slw-page:has(.slw-paybar){padding-bottom:96px}
    .slw-page:has(.slw-paybar .slw-offer-pill){padding-bottom:124px}
    .slw-paybar{position:fixed;left:0;right:0;bottom:0;z-index:60;padding:0 24px 16px;pointer-events:none;animation:slw-paybar-in .35s ease both}
    @keyframes slw-paybar-in{from{transform:translateY(120%)}to{transform:none}}
    .slw-paybar-inner{max-width:1060px;margin:0 auto;background:#fff;border:1px solid #ece4f3;border-radius:16px;box-shadow:0 12px 40px rgba(31,32,36,.16);display:flex;align-items:center;justify-content:space-between;gap:20px;padding:12px 12px 12px 22px;pointer-events:auto}
    .slw-paybar-copy{display:flex;align-items:center;gap:10px;color:#1f2024;font-size:15px;min-width:0}
    .slw-paybar-copy svg{color:#A409D2;flex:none}
    .slw-paybar-copy>span{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    .slw-paybar-address{color:#737b86}
    .slw-paybar .slw-btn-pay{width:auto;white-space:nowrap;padding:13px 24px;box-shadow:none}
    .slw-paybar-short{display:none}
    @media (max-width:900px){
      .slw-assessment .slw-price-box{padding:0 10px}
      .slw-gauge-pay{width:100%;font-size:15px;padding:15px 16px}
      /* In the card's flow, not pinned over the text: a long description
         (Seller Net Proceeds) ran underneath it. */
      .slw-locked-cta{position:static;opacity:1;align-self:flex-end;margin-top:auto;font-size:13px}
      .slw-page:has(.slw-paybar){padding-bottom:84px}
      .slw-paybar{padding:0 12px 12px}
      .slw-paybar-inner{padding:8px;border-radius:14px}
      .slw-paybar-copy{display:none}
      .slw-paybar .slw-btn-pay{width:100%;padding:14px 12px;font-size:15px}
      .slw-paybar-cta{width:100%;align-items:stretch}
      .slw-page:has(.slw-paybar .slw-offer-pill){padding-bottom:112px}
      .slw-paybar-long{display:none}
      .slw-paybar-short{display:inline}
    }
    .slw-unlock-cta-copy h2{font-family:'Right Grotesk','Bricolage Grotesque',sans-serif;font-size:32px;line-height:1.05;margin:0 0 20px;color:#202124}
    .slw-unlock-cta-copy p{color:#475467;line-height:1.55;margin:0 0 34px;font-size:16px}
    .slw-unlock-cta-copy p b{color:#202124}
    .slw-sold-comps{background:#fff;border:1px solid #e7e8ec;border-radius:14px;padding:18px 20px;margin:0 0 28px}
    .slw-sold-comps-head{display:flex;flex-direction:column;gap:2px;margin-bottom:10px}
    .slw-sold-comps-head b{font-size:16px;color:#202124}
    .slw-sold-comps-head span{font-size:13px;color:#6b7280}
    .slw-sold-comps ul{list-style:none;margin:0;padding:0}
    .slw-sold-comps li{display:flex;justify-content:space-between;align-items:center;gap:14px;padding:10px 0;border-top:1px solid #f0f1f3}
    .slw-sold-comps li>div{display:flex;flex-direction:column;gap:2px;min-width:0}
    .slw-sold-comps-addr{font-size:14px;font-weight:600;color:#202124}
    .slw-sold-comps-meta{font-size:12.5px;color:#6b7280}
    .slw-sold-comps li>b{font-size:15px;color:#202124;white-space:nowrap}
    .slw-sold-comps .slw-sold-comps-loading{margin:6px 0 0;font-size:13.5px;line-height:1.5;color:#6b7280}
    .slw-sold-comps small{display:block;margin-top:10px;font-size:11px;line-height:1.45;color:#9aa0a6}
    .slw-report-sold-comps{margin:28px 0 36px}
    .slw-report-sold-comps .slw-sold-comps{margin:0}
    .slw-market-alert{display:flex;align-items:flex-start;gap:16px;background:#fdecee;border:1px solid #f9d7db;border-radius:14px;padding:18px 20px;margin:0 0 28px;color:#c0262d}
    .slw-market-alert svg{flex:none;width:34px;height:34px;margin-top:2px}
    .slw-market-alert strong{display:block;font-size:16px;font-weight:700;color:#b42318;margin-bottom:4px}
    .slw-unlock-cta-copy .slw-market-alert p{margin:0;font-size:14px;line-height:1.5;color:#5f5557}
    .slw-price-box{background:#0a0a0a;color:#fff;border-radius:18px;padding:28px}
    .slw-prepared-for,.slw-unlock-cta-copy .slw-prepared-for{display:flex;align-items:flex-start;gap:8px;margin:14px 0 0;font-size:14px;line-height:1.5;color:#5f6368}
    .slw-prepared-for b{color:#202124}
    .slw-hl,.slw-assess-facts b.slw-hl,.slw-unlock-cta-copy p b.slw-hl{color:#EA580C}
    .slw-prepared-for svg{flex:none;width:18px;height:18px;margin-top:1px;color:#A409D2}
    .slw-price-box>div{display:flex;justify-content:space-between;align-items:baseline;margin-bottom:16px}
    .slw-price-box span{font-size:14px;color:#ccc}
    .slw-price-box b{font-family:'Right Grotesk','Bricolage Grotesque',sans-serif;font-size:42px}
    .slw-btn-white{background:#fff;color:#111;border:none;border-radius:7px;padding:16px 24px;font-size:15px;font-weight:600;cursor:pointer;font-family:inherit;width:100%}
    .slw-unlock-cta-includes{background:#fff;border-radius:16px;padding:28px}
    .slw-unlock-cta-includes b{display:block;margin-bottom:18px;font-size:18px;color:#111}
    .slw-unlock-cta-includes ul{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:10px;color:#4b5563;font-size:14px;line-height:1.4}
    .slw-unlock-cta-includes li{display:flex;align-items:center;gap:12px}
    .slw-unlock-cta-includes li svg{flex:none;color:#A409D2}
    .slw-report-callout{display:flex;align-items:center;gap:18px;margin-top:28px;background:#f6f1ff;border:1px solid #eee5fc;border-radius:14px;padding:18px 20px}
    .slw-report-callout svg{flex:none;width:44px;height:48px;color:#A409D2}
    .slw-report-callout strong{display:block;font-size:15px;font-weight:800;color:#1f1235}
    .slw-report-callout p{margin:4px 0 0;font-size:13px;line-height:1.5;color:#6b7280}

    /* Payment step */
    .slw-payment h1{font-family:'Right Grotesk','Bricolage Grotesque',sans-serif;font-weight:900;font-size:42px;line-height:1;margin:0 0 54px;color:#202124}
    .slw-payment-grid{display:grid;grid-template-columns:.48fr 1fr;gap:16px;background:#f5f6f8;border-radius:18px;padding:14px}
    .slw-payment-methods{display:flex;flex-direction:column;gap:14px;background:#fff;border-radius:16px;padding:24px}
    .slw-payment-methods>b{font-size:18px;margin-bottom:14px;color:#111}
    .slw-method{display:flex;align-items:center;gap:16px;background:#f1f2f4;border:1.5px solid transparent;border-radius:10px;padding:20px;text-align:left;cursor:pointer;font-family:inherit}
    .slw-method-active{background:#fff;border-color:#A409D2}
    .slw-promo-inline-input{flex:1;min-width:0;border:none;background:transparent;padding:0;font-family:inherit;font-size:15px;font-weight:600;color:#202124;letter-spacing:0.04em;outline:none}
    .slw-promo-inline-input::placeholder{color:#9aa0a6;font-weight:500;letter-spacing:normal}
    .slw-method-icon{display:flex;align-items:center;justify-content:center;width:40px;height:40px;border-radius:50%;background:#f3e6fb;flex:none}
    .slw-method b{display:block;font-size:15px}
    .slw-method small{color:#777;font-size:12.5px}
    .slw-payment-summary{background:#fff;border-radius:16px;padding:12px 28px 12px 12px;margin-left:0;display:grid;grid-template-columns:1fr 1fr;gap:28px;align-items:center}
    .slw-payment-image{border-radius:10px;min-height:338px;background-size:cover;background-position:center;background-color:#e5e7eb;grid-row:1 / span 2}
    .slw-payment-summary h2{font-family:'Bricolage Grotesque',sans-serif;font-size:40px;font-weight:500;line-height:100%;letter-spacing:-0.03em;text-box-trim:both;text-box-edge:cap alphabetic;margin:0 0 92px;color:#202124}
    .slw-payment-breakdown{grid-column:2}
    .slw-payment-breakdown div{display:flex;justify-content:space-between;padding:15px 0;font-size:15px;color:#111}
    .slw-payment-total{border-top:1px solid #eee;font-weight:700;color:#111 !important}
    .slw-payment-total span,.slw-payment-total b{color:#111}
    .slw-pay-btn{max-width:370px;margin:56px auto 0;display:block}
    .slw-payment h1.slw-payment-h1-tight{margin-bottom:14px}
    .slw-sellers-count{display:flex;align-items:center;gap:8px;margin:0 0 30px;font-size:15px;line-height:1.4;color:#5f6368}
    .slw-sellers-count b{color:#067647}
    .slw-sellers-count svg{flex:none;width:20px;height:20px;color:#A409D2}
    .slw-checkout-strip{max-width:720px;margin:36px auto 0;overflow:hidden;contain:inline-size}
    .slw-checkout-paybar{display:none}
    .slw-page:has(.slw-checkout-paybar){padding-bottom:0}
    @media (max-width:768px){
      .slw-checkout-paybar{display:block}
      .slw-page:has(.slw-checkout-paybar){padding-bottom:84px}
      .slw-checkout-paybar .slw-paybar-inner{padding:8px}
    }
    .slw-guarantee{display:flex;align-items:flex-start;gap:14px;max-width:520px;margin:22px auto 0;padding:16px 18px;background:#ECFDF3;border:1px solid #ABEFC6;border-radius:14px}
    .slw-guarantee-icon{flex:none;display:grid;place-items:center;width:38px;height:38px;border-radius:50%;background:#fff;color:#067647}
    .slw-guarantee-icon svg{width:22px;height:22px}
    .slw-guarantee b{display:block;font-size:15px;color:#05603A}
    .slw-guarantee p{margin:4px 0 0;font-size:14px;line-height:1.5;color:#1F2A37}
    .slw-payment-breakdown .slw-guarantee{display:flex;justify-content:flex-start;gap:12px;max-width:none;margin:10px 0 0;padding:12px 14px}
    .slw-payment-breakdown .slw-guarantee>div{display:block;padding:0}
    .slw-payment-breakdown .slw-guarantee-icon{width:32px;height:32px}
    .slw-payment-breakdown .slw-guarantee-icon svg{width:18px;height:18px}
    .slw-payment-breakdown .slw-guarantee b{font-size:14px}
    .slw-payment-breakdown .slw-guarantee p{font-size:13px;line-height:1.45}
    .slw-code-link{align-self:flex-start;margin:0 0 0 4px;padding:0;border:none;background:none;font-family:inherit;font-size:14px;font-weight:500;color:#5f6368;text-decoration:underline;text-underline-offset:3px;cursor:pointer}
    .slw-code-link:hover{color:#A409D2}
    .slw-payment.slw-code-page{max-width:520px;margin:0 auto}
    .slw-payment.slw-code-page h1{margin-bottom:12px}
    .slw-code-lead{margin:0 0 28px;font-size:16px;line-height:1.5;color:#5f6368}
    .slw-code-card{display:flex;flex-direction:column;gap:14px;background:#fff;border:1px solid #eee;border-radius:16px;padding:24px}
    .slw-code-card label{font-size:15px;font-weight:700;color:#111}
    .slw-code-card .slw-method{cursor:text}
    .slw-code-card .slw-error{margin:0}
    .slw-code-card .slw-pay-btn{width:100%;max-width:none;margin:6px 0 0}
    .slw-code-back{align-self:center;padding:6px;border:none;background:none;font-family:inherit;font-size:14px;font-weight:500;color:#5f6368;cursor:pointer}
    .slw-code-back:hover{color:#A409D2}
    .slw-sample{max-width:720px;margin:44px auto 0;padding:0}
    .slw-sample figcaption{margin:0 0 14px;text-align:center}
    .slw-sample figcaption b{display:block;font-family:'Bricolage Grotesque',sans-serif;font-size:24px;font-weight:600;color:#202124}
    .slw-sample figcaption span{display:block;margin-top:6px;font-size:14px;line-height:1.5;color:#5f6368}
    .slw-sample-page{position:relative;display:block;width:100%;padding:0;border:1px solid #E5E7EB;border-radius:14px;overflow:hidden;background:#fff;box-shadow:0 12px 32px rgba(16,24,40,.10);cursor:zoom-in}
    .slw-sample-page img{display:block;width:100%;height:auto}
    .slw-sample-zoom-hint{position:absolute;right:12px;bottom:12px;padding:5px 10px;border-radius:999px;background:rgba(17,17,17,.78);color:#fff;font-size:12px;font-weight:600}
    .slw-sample-overlay{position:fixed;inset:0;z-index:1000;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:14px;padding:16px;background:rgba(10,10,10,.82);cursor:zoom-out}
    .slw-sample-overlay img{max-width:min(1100px,100%);max-height:calc(100vh - 90px);border-radius:10px;background:#fff}
    .slw-sample-close{padding:10px 22px;border:none;border-radius:8px;background:#fff;color:#111;font:600 15px Inter,sans-serif;cursor:pointer}
    .slw-bank-details{max-width:520px;margin:28px auto 0;background:#f7f8fa;border-radius:14px;padding:24px}
    .slw-bank-details p{color:#666;font-size:14px;margin:6px 0 18px}
    .slw-bank-details-grid{display:grid;gap:12px}
    .slw-bank-details-grid div{display:flex;justify-content:space-between;background:#fff;border-radius:10px;padding:12px 16px;font-size:14px}
    .slw-bank-details-grid span{color:#777}

    /* Success step */
    .slw-success{max-width:460px;margin:90px auto 0;text-align:center}
    .slw-success-check{display:block;margin:0 auto 30px}
    .slw-success h1{font-family:'Right Grotesk','Bricolage Grotesque',sans-serif;font-weight:900;font-size:39px;line-height:1;margin:0 0 18px;color:#202124}
    .slw-success p{color:#334155;margin:0 0 32px;line-height:1.5}
    .slw-success .slw-btn-outline{margin-top:12px}

    /* Full report */
    .slw-report-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:24px}
    .slw-report h1{font-family:'Right Grotesk','Bricolage Grotesque',sans-serif;font-weight:900;font-size:42px;line-height:1;margin:0;color:#202124}
    .slw-pdf-btn{width:auto;padding:12px 20px}
    .slw-report-head-actions{display:flex;gap:10px;align-items:center}
    .slw-report-head-actions .slw-btn-outline{margin-top:0}
    /* Not a grid: .slw-report-property-card floats right so the executive
       summary text (a normal flow block, no float/BFC of its own) wraps
       narrow beside it and then continues at the row's full width once it
       runs past the float's bottom edge. overflow:auto here only makes
       this container's own height include its floated child - it doesn't
       touch how .slw-report-summary-card wraps, that's a plain block. */
    .slw-report-summary-row{background:#f5f6f8;border-radius:18px;padding:14px;margin-bottom:36px;overflow:auto}
    .slw-report-summary-card,.slw-report-property-card{background:#fff;border-radius:14px;padding:24px}
    .slw-report-summary-card b{display:block;font-family:'Right Grotesk','Bricolage Grotesque',sans-serif;font-size:28px;line-height:1;margin-bottom:22px;color:#202124}
    .slw-report-summary-card p{color:#555;line-height:1.6;margin:0;font-size:14.5px}
    .slw-report-property-card{float:right;width:66%;margin-left:14px;margin-bottom:14px;display:grid;grid-template-columns:1fr 1.1fr;gap:24px;align-items:start;padding:12px 28px 12px 12px}
    .slw-report-image{border-radius:10px;align-self:stretch;background-size:cover;background-position:center;background-color:#e5e7eb;min-height:260px;max-height:460px}
    .slw-report-property-text{align-self:stretch;display:flex;flex-direction:column;justify-content:space-between;min-height:100%}
    .slw-report-property-card h2{font-family:'Right Grotesk','Bricolage Grotesque',sans-serif;font-size:40px;line-height:1;margin:0;color:#202124}

    .slw-section-heading{font-family:'Right Grotesk','Bricolage Grotesque',sans-serif;font-size:32px;line-height:1;margin:44px 0 20px;color:#202124}
    .slw-score-row{display:grid;grid-template-columns:.75fr 2fr;gap:14px;background:#f5f6f8;border-radius:18px;padding:14px}
    .slw-score-gauge-card{background:#fff;border-radius:14px;padding:24px;text-align:center;display:flex;flex-direction:column;align-items:center;min-width:0}
    .slw-score-bars-card{min-width:0}
    .slw-score-gauge-card b{margin-top:6px}
    .slw-score-gauge-card p{color:#777;font-size:13px;line-height:1.5;margin:8px 0 0}
    .slw-score-bars-card{background:#fff;border-radius:14px;padding:24px 28px}
    .slw-score-bar-row{margin-bottom:20px}
    .slw-score-bar-row:last-child{margin-bottom:0}
    .slw-score-bar-label{display:flex;justify-content:space-between;font-size:14px;margin-bottom:8px}
    .slw-score-bar-track{height:8px;border-radius:4px;background:#eee}
    .slw-score-bar-fill{height:100%;border-radius:4px}

    .slw-why-not-selling{display:grid;grid-template-columns:1fr 1fr;gap:14px;background:#f5f6f8;border-radius:18px;padding:14px}
    .slw-why-card{background:#fff;border-radius:14px;padding:22px}
    .slw-why-card h3{font-size:17px;margin:0 0 16px}
    .slw-why-card>div{display:flex;gap:16px;margin-bottom:14px}
    .slw-why-card>div:last-child{margin-bottom:0}
    .slw-why-label{display:block;font-size:11px;font-weight:800;letter-spacing:0.5px;flex:0 0 86px}
    .slw-why-evidence{color:#d97706}
    .slw-why-impact{color:#dc2626}
    .slw-why-recommend{color:#059669}
    .slw-why-card p{margin:0;font-size:14px;color:#444;line-height:1.5}

    .slw-report-two-col{display:grid;grid-template-columns:1fr 1fr;gap:14px;background:#f5f6f8;border-radius:18px;padding:14px;margin-top:38px}
    .slw-report-two-col-single{grid-template-columns:1fr}
    .slw-read-more{display:inline;background:none;border:none;padding:0;margin-left:4px;color:#A409D2;font-weight:700;font-size:inherit;cursor:pointer;font-family:inherit;text-decoration:underline;text-underline-offset:2px}
    .slw-competition-card,.slw-actions-card{background:#fff;border-radius:14px;padding:22px}
    .slw-competition-card>b,.slw-actions-card>b{display:block;font-size:17px;margin-bottom:6px}
    .slw-competition-card>p{color:#777;font-size:13.5px;margin:0 0 16px}
    .slw-competitor-row{display:flex;justify-content:space-between;gap:12px;padding:14px 0;border-top:1px solid #f0f0f0}
    .slw-competitor-row:first-of-type{border-top:none}
    .slw-competitor-row b{display:block;font-size:14.5px}
    .slw-competitor-row span{color:#777;font-size:12.5px}
    .slw-competitor-price{text-align:right}
    .slw-action-row{padding:14px 0;border-top:1px solid #f0f0f0}
    .slw-action-row:first-of-type{border-top:none}
    .slw-action-row b{display:block;font-size:14.5px;margin-bottom:6px}
    .slw-action-row p{margin:0 0 6px;font-size:13.5px;color:#444;line-height:1.5}
    .slw-why-it-matters{color:#777 !important;font-size:12.5px !important}
    .slw-action-highlight{background:#F9F1FC;border-left:3px solid #A409D2;border-radius:0 10px 10px 0;padding:12px 16px;margin-bottom:12px}
    .slw-action-highlight:last-of-type{margin-bottom:16px}
    .slw-action-highlight b{display:block;font-size:14.5px;color:#202124;margin-bottom:4px}
    .slw-action-highlight p{margin:0;font-size:13px;color:#555;line-height:1.5}
    .slw-actions-see-all{display:block;width:100%;text-align:left;background:none;border:none;padding:0;color:#A409D2;font-weight:700;font-size:13.5px;cursor:pointer;font-family:inherit}

    .slw-thirty-day-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:16px;background:#f5f6f8;border-radius:18px;padding:14px}
    .slw-week-card{background:#fff;border-radius:12px;padding:18px}
    .slw-week-card span{color:#D35506;font-size:12px;font-weight:700;display:block;margin-bottom:8px}
    .slw-week-card b{font-size:14.5px;line-height:1.4}

    .slw-recommendation-callout{display:flex;justify-content:space-between;align-items:center;background:#fff;border:14px solid #f5f6f8;border-radius:18px;padding:24px 28px;margin-top:42px}
    .slw-recommendation-callout b{font-family:'Right Grotesk','Bricolage Grotesque',sans-serif;font-size:32px;line-height:1}
    .slw-recommendation-callout .slw-btn-black{width:auto;padding:14px 22px}
    .slw-print-recommendation{display:none}
    .slw-print-nextsteps{display:none}

    /* Recommendation modal */
    .slw-modal-overlay{position:fixed;inset:0;background:rgba(20,20,20,0.55);display:flex;align-items:flex-start;justify-content:center;z-index:100}
    .slw-modal{background:#fff;border-radius:28px 28px 0 0;max-width:100%;width:100%;height:calc(100vh - 96px);margin-top:96px;padding:0;display:flex;flex-direction:column;overflow:hidden}
    .slw-modal-head{flex:none;display:flex;justify-content:space-between;align-items:flex-start;padding:48px 64px 0;max-width:1180px;margin:0 auto;width:100%}
    .slw-modal-head h2{font-family:'Right Grotesk','Bricolage Grotesque',sans-serif;font-size:44px;margin:0}
    .slw-modal-close{background:#f3f4f6;border:none;border-radius:50%;width:40px;height:40px;cursor:pointer;font-size:15px;flex:none}
    .slw-modal-scroll{flex:1;min-height:0;overflow-y:auto;scrollbar-width:none;-ms-overflow-style:none}
    .slw-modal-scroll::-webkit-scrollbar{display:none}
    .slw-modal-body{margin:32px auto 64px;max-width:1180px;width:calc(100% - 64px);border:1px solid #eee;border-radius:20px;padding:32px 40px;line-height:1.6;font-size:14.5px;color:#333}
    .slw-modal-body h3{font-size:17px;margin:24px 0 8px}
    .slw-modal-body h3:first-of-type{margin-top:0}
    .slw-modal-body p{margin:0 0 12px}
    .slw-modal-team{font-weight:700;color:#999}
    .slw-modal-disclaimer{color:#999;font-size:12.5px;margin-top:16px}
    .slw-modal-action{padding:20px 0;border-top:1px solid #eee}
    .slw-modal-action:first-of-type{padding-top:0;border-top:none}
    .slw-modal-priority{font-size:12px;font-weight:700;color:#A409D2;text-transform:uppercase;letter-spacing:0.4px}
    .slw-modal-bullets{margin:0 0 12px;padding-left:20px}
    .slw-modal-bullets li{margin-bottom:6px}

    /* @page can't nest inside @media print (a page-context rule, not a
       media-context one) - reasonable, consistent page margins instead of
       whatever the browser's own print default is, for every printed page. */
    @page{margin:15mm 12mm}

    @media print{
      /* The desktop grid layouts below (summary/property, score, why-not-
         selling, competition/actions, 30-day plan) are all designed for a
         1440px-wide screen. A browser's print engine renders that same CSS
         at a portrait page's much narrower content width (~180mm) instead
         of relaying it out for print, so every one of those grids just gets
         squeezed down to unreadably narrow columns - which is what actually
         produces "clustered, not well aligned" text, not a font/spacing
         problem. Reusing the existing @media(max-width:900px) single-column
         overrides here (rather than duplicating separate print-specific
         values) fixes that directly.
         Backgrounds are also off by default in most browsers' print dialogs
         ("background graphics" unchecked) - forcing print-color-adjust
         keeps every card's background so cards stay visually separated on
         the page instead of running into each other. */
      *{-webkit-print-color-adjust:exact !important;print-color-adjust:exact !important;color-adjust:exact !important}
      .slw-noprint{display:none !important}
      .slw-pdf-btn{display:none !important}
      .slw-actions-see-all{display:none !important}
      .slw-page{background:#fff}
      .slw-shell{padding:0}

      .slw-report-summary-row,.slw-report-property-card,.slw-score-row,
      .slw-why-not-selling,.slw-report-two-col{grid-template-columns:1fr !important}
      .slw-thirty-day-grid{grid-template-columns:1fr 1fr !important}
      /* The executive summary/property card float-wrap (screen only) is a
         nice magazine effect at 1440px but print pages are much narrower -
         same reasoning as the mobile breakpoint stacking it, so just reuse
         that: float off, full width, stacked. The min-height that matches
         the property card's on-screen pixel height is also meaningless
         once the page width (and so the card's actual height) changes for
         print - drop it here for the same reason the mobile override does. */
      .slw-report-property-card{float:none !important;width:auto !important;margin-left:0 !important}
      .slw-report-summary-card{min-height:auto !important}

      /* Full recommendations only ever exist in the DOM while the modal is
         open - printing the underlying report page never had them at all.
         slw-noprint above already removes the dead "View full
         recommendation" button; this is its opposite, hidden on screen and
         shown only here, with the modal's own content component so the
         printed report actually contains the full detail. */
      .slw-print-recommendation{display:block !important}
      .slw-print-recommendation .slw-modal-body{border:none;padding:0;margin:0;width:auto;max-width:none}

      /* Every ExpandableText force-expands for print (see that component),
         so executive summary and evidence/impact/recommend can legitimately
         run to several paragraphs - same for each recommendation's full
         description below. break-inside:avoid on a card whose content can
         be genuinely longer than one page is self-defeating: the browser
         can't honour "never split this" for something taller than a page,
         so it was clipping the overflow instead of paginating it, which is
         the exact "executive summary text is being cut off" bug. Only cards
         with reliably bounded content (a photo+address, a gauge, a score
         bar list, a single short comparable/action line, a week's theme)
         keep break-inside:avoid; anything that force-expands is left to
         paginate normally. */
      .slw-report-property-card,.slw-score-gauge-card,.slw-score-bars-card,
      .slw-competition-card,.slw-actions-card,.slw-week-card,.slw-action-row,
      .slw-competitor-row,.slw-recommendation-callout{
        break-inside:avoid;page-break-inside:avoid
      }
      .slw-section-heading,.slw-report h1{break-after:avoid;page-break-after:avoid}

      /* One major section per page instead of one long continuous scroll -
         this is the actual difference between "a formatted report" and
         "a printout of the webpage": Saleability Score, Why your property
         may not be selling, the 30-day plan and the full recommendations
         each start clean on their own page. Executive summary/property
         snapshot stays with the page 1 title since together they're short
         and read as one intro, not a section of their own. */
      .slw-section-heading{break-before:page;page-break-before:always}
      .slw-report-head,.slw-report-summary-row{break-before:avoid;page-break-before:avoid}

      /* The 20-factor report (version 2) is one long factor list, not a set
         of distinct sections — forcing a page before each heading would leave
         half-empty pages, exactly the "page gaps" the brief says to avoid. So
         let it flow: no forced section breaks, a single factor column, and
         break-inside:avoid so a factor card is never split across pages. The
         optional-services block closes it (shown only in print). */
      .slw-report-v2 .slw-section-heading{break-before:auto !important;page-break-before:auto !important}
      .slw-report-v2 .slw-factor-grid{grid-template-columns:1fr !important;gap:12px !important}
      .slw-report-v2 .slw-factor-card{break-inside:avoid;page-break-inside:avoid}
      .slw-print-nextsteps{display:block !important;margin-top:22px}
      .slw-print-nextsteps .slw-print-nextsteps-intro{font-size:14px;line-height:1.5;color:#353a42;margin:0 0 14px}
      .slw-print-nextsteps-item{break-inside:avoid;page-break-inside:avoid;border-top:1px solid #eceef1;padding:12px 0}
      .slw-print-nextsteps-item b{display:block;font-size:15px;margin-bottom:4px}
      .slw-print-nextsteps-item p{margin:0;font-size:14px;line-height:1.5;color:#353a42}
    }

    @media (max-width: 900px){
      .slw-footer{flex-direction:column;align-items:center;text-align:center;padding:34px 20px}
      .slw-header{padding:14px 16px}
      .slw-logo-mark{width:137px;height:52px}
      .slw-nav{display:none}
      .slw-burger{display:flex}
      .slw-shell{width:100%;padding:0 14px}
      .slw-main{padding-bottom:46px}
      .slw-goback{padding-top:22px;font-size:11px;margin-left:2px}
      .slw-back-listings{font-size:12px;padding:7px 12px}
      .slw-stepper-wrap{margin:34px -14px 32px;padding:0 14px}
      .slw-stepper{justify-content:flex-start;font-size:12px;gap:0}
      .slw-stepper li{gap:22px}
      .slw-step-sep{width:50px}
      .slw-hero{margin:56px auto 0;padding-bottom:28px}
      .slw-hero h1{font-size:34px;line-height:.94}
      .slw-hero-copy{font-size:15px;line-height:1.45;margin-top:20px}
      .slw-id-form{margin-top:26px}
      .slw-id-input{border-radius:10px;padding:14px 16px}
      .slw-id-hint{justify-content:flex-start;text-align:left;align-items:flex-start;line-height:1.35;white-space:normal}
      .slw-discover-title{font-size:16px;margin:28px 0 14px;text-align:left}
      .slw-discover-grid{grid-template-columns:1fr;column-gap:0;row-gap:14px;max-width:none}
      .slw-discover-grid li{justify-content:flex-start;text-align:left}
      .slw-discover-full{justify-content:flex-start}
      .slw-hero-stats-card{width:calc(100% - 28px);top:62%;border-radius:14px;padding:20px 16px}
      .slw-stats{gap:16px;justify-content:center;flex-wrap:wrap}
      .slw-stats b{font-size:22px}
      .slw-stats span{font-size:11px}
      .slw-rating{justify-content:center;text-align:center;flex-wrap:wrap;margin:16px 0 0;font-size:13px;gap:6px}
      .slw-rating b{flex-basis:100%;font-size:13px;text-align:center}
      .slw-hero-image{margin:-140px -14px 0;height:440px}
      .slw-hero-image::before{height:130px;background:linear-gradient(180deg,#fff 0%,rgba(255,255,255,.9) 30%,rgba(255,255,255,.4) 65%,rgba(255,255,255,0) 100%)}
      .slw-hero-image::after{background-position:center 35%;background-size:auto 140%}
      .slw-value-section{padding:32px 2px 36px}
      .slw-value-grid{grid-template-columns:1fr;gap:54px}
      .slw-value-grid svg{margin-bottom:58px}
      .slw-value-grid h3{font-size:30px}
      .slw-value-grid p{font-size:20px}
      .slw-value-section h2{font-size:31px;line-height:1.18;margin-bottom:44px}
      .slw-finding{padding:90px 0}

      .slw-confirm h1,.slw-payment h1,.slw-report h1{font-size:34px}
      .slw-confirm-card{grid-template-columns:1fr}
      .slw-confirm-image{min-height:220px}
      .slw-confirm-details{padding:24px}
      .slw-confirm-details h2{font-size:30px}
      .slw-confirm-facts{font-size:14px;gap:6px}
      .slw-details-form.slw-confirm-form{margin-top:24px;padding-top:24px}
      .slw-confirm-signals{font-size:16px;padding:14px 16px}
      .slw-confirm-form-heading{font-size:21px;margin-bottom:18px}
      .slw-not-found{margin-top:32px}
      .slw-not-found-illustration{width:240px}
      .slw-not-found h1{font-size:34px}
      .slw-details-form{padding:24px 20px}

      .slw-assess-top{grid-template-columns:1fr;gap:16px}
      .slw-assess-property{grid-template-columns:1fr;margin-right:0;margin-bottom:16px}
      .slw-assess-property-info h2{font-size:31px;margin:0 0 18px}
      .slw-assess-image{min-height:182px}
      .slw-assess-facts{grid-template-columns:1fr 1fr;padding-top:0;border-top:0}
      .slw-assess-facts b{font-size:24px}
      .slw-assess-facts b.slw-fact-date{font-size:20px}
      .slw-assess-findings-grid{grid-template-columns:1fr;gap:28px}
      .slw-locked-grid{grid-template-columns:repeat(2,1fr)}
      .slw-locked-card{min-height:110px;gap:22px}
      .slw-agent-note{flex-direction:column;align-items:flex-start;gap:14px;padding:22px 20px;margin-bottom:28px}
      .slw-agent-note svg{width:44px;height:44px}
      .slw-agent-note h3{font-size:22px}
      .slw-agent-note p{font-size:15px}
      .slw-unlock-cta{grid-template-columns:1fr;padding:10px;gap:14px}
      .slw-unlock-cta-copy{display:contents}
      .slw-market-alert{margin:10px 10px 4px;padding:16px;gap:12px}
      .slw-unlock-cta-copy .slw-sold-comps{margin:6px 10px 4px;padding:16px}
      .slw-market-alert svg{width:28px;height:28px}
      .slw-unlock-cta-copy .slw-market-alert p{margin:0}
      .slw-unlock-cta-copy h2{font-size:26px;order:1;margin:10px 10px 0}
      .slw-unlock-cta-copy p{order:1;margin:0 10px 6px}
      .slw-unlock-cta-includes{order:2}
      .slw-report-callout{padding:16px;gap:14px}
      .slw-report-callout svg{width:36px;height:40px}
      .slw-price-box{order:3;padding:20px}
      .slw-unlock-cta-copy .slw-prepared-for{order:3;margin:-2px 10px 8px;font-size:13.5px}
      .slw-price-box>div{align-items:flex-start}
      .slw-price-box b{font-size:34px}

      .slw-payment-grid{grid-template-columns:1fr}
      .slw-payment{padding-top:8px}
      .slw-payment h1{margin-bottom:28px}
      .slw-payment-summary{grid-template-columns:1fr;margin-left:0;margin-top:0;padding:12px}
      .slw-payment-image{min-height:190px;grid-row:auto}
      .slw-payment-breakdown{grid-column:auto}
      .slw-payment-summary h2{font-size:31px;margin-bottom:32px}
      .slw-pay-btn{max-width:none;margin-top:28px}

      .slw-report-property-card{float:none;width:auto;margin-left:0;grid-template-columns:1fr}
      .slw-report-summary-card{min-height:auto !important}
      .slw-report-image{height:180px;min-height:180px}
      .slw-report-property-card h2{font-size:31px;margin-bottom:28px}
      .slw-score-row{grid-template-columns:1fr}
      .slw-why-not-selling{grid-template-columns:1fr}
      .slw-why-card>div{flex-direction:column;gap:4px}
      .slw-why-label{flex-basis:auto}
      .slw-modal{margin-top:40px;height:calc(100vh - 40px);border-radius:20px 20px 0 0}
      .slw-modal-head{padding:28px 20px 0}
      .slw-modal-head h2{font-size:26px}
      .slw-modal-body{width:calc(100% - 32px);margin:20px auto 40px;padding:20px}
      .slw-report-two-col{grid-template-columns:1fr}
      .slw-thirty-day-grid{grid-template-columns:1fr 1fr}
      .slw-recommendation-callout{flex-direction:column;align-items:flex-start;gap:16px}
      .slw-recommendation-callout .slw-btn-black{width:100%}
      .slw-report-head{flex-direction:column;align-items:flex-start;gap:14px}
      .slw-pdf-btn{width:100%}
      .slw-report-head-actions{flex-direction:column;align-items:stretch;width:100%}
    }
  `}</style>
);
