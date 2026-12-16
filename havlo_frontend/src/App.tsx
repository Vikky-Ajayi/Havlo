import React, { Suspense, useEffect, useRef } from 'react';
import { captureAttribution } from './lib/attribution';
import { metaTrackingAllowed } from './lib/consent';
import { trackMetaPixelEvent } from './lib/metaPixel';
import { CookieBanner } from './components/CookieBanner';
import { BrowserRouter as Router, Routes, Route, useLocation, useParams, Navigate } from 'react-router-dom';
import { ModalProvider } from './context/ModalContext';
import { AuthProvider, useAuth } from './context/AuthContext';
import { useModal } from './hooks/useModal';

// Pages — lazy loaded for code splitting
const Home = React.lazy(() => import('./pages/Home').then(m => ({ default: m.Home })));
const NotFound = React.lazy(() => import('./pages/NotFound').then(m => ({ default: m.NotFound })));
const GeoHome = React.lazy(() => import('./pages/GeoHome').then(m => ({ default: m.GeoHome })));
const AboutUs = React.lazy(() => import('./pages/AboutUs').then(m => ({ default: m.AboutUs })));
const Press = React.lazy(() => import('./pages/Press').then(m => ({ default: m.Press })));
const BuyAbroad = React.lazy(() => import('./pages/BuyAbroad').then(m => ({ default: m.BuyAbroad })));
const BuyAbroadUk = React.lazy(() => import('./pages/BuyAbroadUk').then(m => ({ default: m.BuyAbroadUk })));
const BuyAbroadUkAgents = React.lazy(() => import('./pages/BuyAbroadUkAgents').then(m => ({ default: m.BuyAbroadUkAgents })));
const BuyAbroadUkListingsRedesign = React.lazy(() => import('./pages/BuyAbroadUkMarketplace').then(m => ({ default: m.BuyAbroadUkListingsRedesign })));
const BuyAbroadUkListingDetailRedesign = React.lazy(() => import('./pages/BuyAbroadUkMarketplace').then(m => ({ default: m.BuyAbroadUkListingDetailRedesign })));
const BuyAbroadUkBasket = React.lazy(() => import('./pages/BuyAbroadUkMarketplace').then(m => ({ default: m.BuyAbroadUkBasket })));
const BuyAbroadUkConsultation = React.lazy(() => import('./pages/BuyAbroadUkMarketplace').then(m => ({ default: m.BuyAbroadUkConsultation })));
const BuyAbroadUkFavourites = React.lazy(() => import('./pages/BuyAbroadUkMarketplace').then(m => ({ default: m.BuyAbroadUkFavourites })));
const BuyAbroadUkApply = React.lazy(() => import('./pages/BuyAbroadUkApply').then(m => ({ default: m.BuyAbroadUkApply })));
const BuyAbroadGhana = React.lazy(() => import('./pages/BuyAbroadGhana').then(m => ({ default: m.BuyAbroadGhana })));
const BuyAbroadSouthAfrica = React.lazy(() => import('./pages/BuyAbroadSouthAfrica').then(m => ({ default: m.BuyAbroadSouthAfrica })));
const BuyAbroadKenya = React.lazy(() => import('./pages/BuyAbroadKenya').then(m => ({ default: m.BuyAbroadKenya })));
const BuyAbroadEgypt = React.lazy(() => import('./pages/BuyAbroadEgypt').then(m => ({ default: m.BuyAbroadEgypt })));
const RelaunchAssessment = React.lazy(() => import('./pages/RelaunchAssessment').then(m => ({ default: m.RelaunchAssessment })));
const EliteProperty = React.lazy(() => import('./pages/EliteProperty').then(m => ({ default: m.EliteProperty })));
const BuyHome = React.lazy(() => import('./pages/BuyHome').then(m => ({ default: m.BuyHome })));
const CompleteHomeBuying = React.lazy(() => import('./pages/CompleteHomeBuying').then(m => ({ default: m.CompleteHomeBuying })));
const Contact = React.lazy(() => import('./pages/Contact').then(m => ({ default: m.Contact })));
const FAQ = React.lazy(() => import('./pages/FAQ').then(m => ({ default: m.FAQ })));
const Countries = React.lazy(() => import('./pages/Countries').then(m => ({ default: m.Countries })));
const PropertyPurchase = React.lazy(() => import('./pages/PropertyPurchase').then(m => ({ default: m.PropertyPurchase })));
const Onboarding = React.lazy(() => import('./pages/Onboarding').then(m => ({ default: m.Onboarding })));
const TermsOfUse = React.lazy(() => import('./pages/TermsOfUse').then(m => ({ default: m.TermsOfUse })));
const PrivacyPolicy = React.lazy(() => import('./pages/PrivacyPolicy').then(m => ({ default: m.PrivacyPolicy })));
const CookiePolicy = React.lazy(() => import('./pages/CookiePolicy').then(m => ({ default: m.CookiePolicy })));
const RefundPolicy = React.lazy(() => import('./pages/RefundPolicy').then(m => ({ default: m.RefundPolicy })));
const Referrals = React.lazy(() => import('./pages/Referrals').then(m => ({ default: m.Referrals })));
const PropertyMatching = React.lazy(() => import('./pages/PropertyMatching').then(m => ({ default: m.PropertyMatching })));
const BuyerNetwork = React.lazy(() => import('./pages/BuyerNetwork').then(m => ({ default: m.BuyerNetwork })));
const OnboardingSuccess = React.lazy(() => import('./pages/OnboardingSuccess').then(m => ({ default: m.OnboardingSuccess })));
const DashboardPropertyMatching = React.lazy(() => import('./pages/DashboardPropertyMatching').then(m => ({ default: m.DashboardPropertyMatching })));
const DashboardEliteProperty = React.lazy(() => import('./pages/DashboardEliteProperty').then(m => ({ default: m.DashboardEliteProperty })));
const DashboardSellFaster = React.lazy(() => import('./pages/DashboardSellFaster').then(m => ({ default: m.DashboardSellFaster })));
const DashboardSaleAudit = React.lazy(() => import('./pages/DashboardSaleAudit').then(m => ({ default: m.DashboardSaleAudit })));
const DashboardBuyerNetwork = React.lazy(() => import('./pages/DashboardBuyerNetwork'));
const DashboardInbox = React.lazy(() => import('./pages/DashboardInbox').then(m => ({ default: m.DashboardInbox })));
const DashboardSettings = React.lazy(() => import('./pages/DashboardSettings').then(m => ({ default: m.DashboardSettings })));
const DashboardUsers = React.lazy(() => import('./pages/DashboardUsers').then(m => ({ default: m.DashboardUsers })));
const Dashboard = React.lazy(() => import('./pages/Dashboard').then(m => ({ default: m.Dashboard })));
const AdminPanel = React.lazy(() => import('./pages/AdminPanel').then(m => ({ default: m.AdminPanel })));
const CheckoutPage = React.lazy(() => import('./pages/Checkout').then(m => ({ default: m.CheckoutPage })));
const StaleListingsLanding = React.lazy(() => import('./pages/StaleListingsLanding').then(m => ({ default: m.StaleListingsLanding })));
const StaleListingsHome = React.lazy(() => import('./pages/StaleListingsHome').then(m => ({ default: m.StaleListingsHome })));
const StaleListingsAgents = React.lazy(() => import('./pages/StaleListingsAgents').then(m => ({ default: m.StaleListingsAgents })));
const StaleListingsPartnerships = React.lazy(() => import('./pages/StaleListingsPartnerships').then(m => ({ default: m.StaleListingsPartnerships })));
const StaleProspectWizard = React.lazy(() => import('./pages/stale-prospect/StaleProspectWizard').then(m => ({ default: m.StaleProspectWizard })));
const MetaAdsFunnel = React.lazy(() => import('./pages/stale-prospect/AdsPages').then(m => ({ default: m.MetaAdsFunnel })));
const RmAdsFunnel = React.lazy(() => import('./pages/stale-prospect/AdsPages').then(m => ({ default: m.RmAdsFunnel })));
const OfferFunnel = React.lazy(() => import('./pages/stale-prospect/AdsPages').then(m => ({ default: m.OfferFunnel })));
const GoogleAdsSellerLanding = React.lazy(() => import('./pages/stale-prospect/AdsPages').then(m => ({ default: m.GoogleAdsSellerLanding })));
const GoogleAdsAgentLanding = React.lazy(() => import('./pages/stale-prospect/AdsPages').then(m => ({ default: m.GoogleAdsAgentLanding })));
const SellLanding = React.lazy(() => import('./pages/stale-prospect/SellLanding').then(m => ({ default: m.SellLanding })));
const ReviewSellerLanding = React.lazy(() => import('./pages/stale-prospect/AdsPages').then(m => ({ default: m.ReviewSellerLanding })));
const ReviewAgentLanding = React.lazy(() => import('./pages/stale-prospect/AdsPages').then(m => ({ default: m.ReviewAgentLanding })));
const AgentPortal = React.lazy(() => import('./pages/stale-prospect/AgentPortal').then(m => ({ default: m.AgentPortal })));
const MonitorDashboard = React.lazy(() => import('./pages/stale-prospect/MonitorDashboard').then(m => ({ default: m.MonitorDashboard })));
const ProspectNextSteps = React.lazy(() => import('./pages/stale-prospect/ProspectNextSteps').then(m => ({ default: m.ProspectNextSteps })));
const StaleListingsAccess = React.lazy(() => import('./pages/StaleListingsAccess').then(m => ({ default: m.StaleListingsAccess })));
const StaleListingsReviewAccess = React.lazy(() => import('./pages/StaleListingsReviewAccess').then(m => ({ default: m.StaleListingsReviewAccess })));
const StaleListingsPortal = React.lazy(() => import('./pages/StaleListingsPortal').then(m => ({ default: m.StaleListingsPortal })));
const StaleListingsQuestions = React.lazy(() => import('./pages/StaleListingsQuestions').then(m => ({ default: m.StaleListingsQuestions })));
const StaleListingsPlan = React.lazy(() => import('./pages/StaleListingsPlan').then(m => ({ default: m.StaleListingsPlan })));
const StaleListingsComplete = React.lazy(() => import('./pages/StaleListingsComplete').then(m => ({ default: m.StaleListingsComplete })));
const StaleListingsReport = React.lazy(() => import('./pages/StaleListingsReport').then(m => ({ default: m.StaleListingsReport })));
const DashboardStaleListings = React.lazy(() => import('./pages/DashboardStaleListings').then(m => ({ default: m.DashboardStaleListings })));
const StaleProspectsConsole = React.lazy(() => import('./pages/StaleProspectsConsole').then(m => ({ default: m.StaleProspectsConsole })));
const CustomOffers = React.lazy(() => import('./pages/CustomOffers').then(m => ({ default: m.CustomOffers })));
const CustomOffersAccess = React.lazy(() => import('./pages/CustomOffersAccess').then(m => ({ default: m.CustomOffersAccess })));
const CustomOffersPortal = React.lazy(() => import('./pages/CustomOffersPortal').then(m => ({ default: m.CustomOffersPortal })));
const CustomOffersProposal = React.lazy(() => import('./pages/CustomOffersProposal').then(m => ({ default: m.CustomOffersProposal })));
const CustomOffersPlan = React.lazy(() => import('./pages/CustomOffersPlan').then(m => ({ default: m.CustomOffersPlan })));
const CustomOffersComplete = React.lazy(() => import('./pages/CustomOffersComplete').then(m => ({ default: m.CustomOffersComplete })));
const CustomOffersStatus = React.lazy(() => import('./pages/CustomOffersStatus').then(m => ({ default: m.CustomOffersStatus })));
const DashboardCustomOffers = React.lazy(() => import('./pages/DashboardCustomOffers').then(m => ({ default: m.DashboardCustomOffers })));

// Shared Components
import { Navbar } from './components/shared/Navbar';
import { CountryBadge } from './components/shared/CountryBadge';
import { Footer } from './components/shared/Footer';

// Modals
import { LoginModal } from './components/modals/LoginModal';
import { CreateAccountModal } from './components/modals/CreateAccountModal';
import { ForgotPasswordModal } from './components/modals/ForgotPasswordModal';
import { OTPModal } from './components/modals/OTPModal';
import { NewPasswordModal } from './components/modals/NewPasswordModal';
import { SettingsModal } from './components/modals/SettingsModal';
import { BookSessionModal } from './components/modals/BookSessionModal';
import { ConsultationModal } from './components/modals/ConsultationModal';
import { ContactSuccessModal } from './components/modals/ContactSuccessModal';
import { OptOutModal } from './components/modals/OptOutModal';

const PageLoader = () => (
  <div className="flex h-[60vh] items-center justify-center">
    <div className="h-8 w-8 animate-spin rounded-full border-4 border-black/10 border-t-black" />
  </div>
);

const ViewportStabilityManager = () => {
  useEffect(() => {
    if (typeof window === 'undefined') return undefined;

    const root = document.documentElement;
    const body = document.body;
    const inputSelector = 'input, textarea, select, [contenteditable="true"]';

    const updateViewportVars = () => {
      const viewport = window.visualViewport;
      const viewportHeight = viewport?.height ?? window.innerHeight;
      const offsetTop = viewport?.offsetTop ?? 0;
      const offsetLeft = viewport?.offsetLeft ?? 0;
      const active = document.activeElement as HTMLElement | null;
      const isEditing = Boolean(active?.matches(inputSelector));
      const keyboardLikelyOpen = Boolean(
        viewport
        && isEditing
        && viewport.height < window.innerHeight - 120,
      );

      root.style.setProperty('--app-viewport-height', `${Math.round(viewportHeight)}px`);
      root.style.setProperty('--app-viewport-offset-top', `${Math.round(offsetTop)}px`);
      root.style.setProperty('--app-viewport-offset-left', `${Math.round(offsetLeft)}px`);
      root.classList.toggle('keyboard-open', keyboardLikelyOpen);
      body.classList.toggle('keyboard-open', keyboardLikelyOpen);
    };

    const deferredUpdate = () => window.setTimeout(updateViewportVars, 40);

    updateViewportVars();
    window.visualViewport?.addEventListener('resize', updateViewportVars);
    window.visualViewport?.addEventListener('scroll', updateViewportVars);
    window.addEventListener('resize', updateViewportVars);
    document.addEventListener('focusin', deferredUpdate);
    document.addEventListener('focusout', deferredUpdate);

    return () => {
      window.visualViewport?.removeEventListener('resize', updateViewportVars);
      window.visualViewport?.removeEventListener('scroll', updateViewportVars);
      window.removeEventListener('resize', updateViewportVars);
      document.removeEventListener('focusin', deferredUpdate);
      document.removeEventListener('focusout', deferredUpdate);
      root.classList.remove('keyboard-open');
      body.classList.remove('keyboard-open');
      root.style.removeProperty('--app-viewport-height');
      root.style.removeProperty('--app-viewport-offset-top');
      root.style.removeProperty('--app-viewport-offset-left');
    };
  }, []);

  return null;
};

const ScrollToTop = () => {
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);
  return null;
};

// UTM tags of an in-app navigation that carries them (lib/attribution.ts).
const AttributionCapture = () => {
  const { search } = useLocation();
  useEffect(() => {
    captureAttribution(search);
  }, [search]);
  return null;
};

// One Meta PageView per page: index.html sends the first; each later page
// (a new path, not a step change on the same page) sends its own, once the
// visitor has accepted cookies (src/lib/consent.ts).
const MetaPageViews = () => {
  const { pathname } = useLocation();
  const first = useRef(true);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    if (!metaTrackingAllowed(pathname)) return;
    if (typeof window.fbq === 'function') trackMetaPixelEvent('PageView');
    else (window as Window & { havloLoadMetaPixel?: () => void }).havloLoadMetaPixel?.();
  }, [pathname]);
  return null;
};

const ModalRenderer = () => {
  const { activeModal, openModal } = useModal();

  useEffect(() => {
    const handler = () => openModal('opt-out');
    window.addEventListener('havlo:open-opt-out', handler);
    return () => window.removeEventListener('havlo:open-opt-out', handler);
  }, [openModal]);

  switch (activeModal) {
    case 'login': return <LoginModal />;
    case 'create-account': return <CreateAccountModal />;
    case 'forgot-password': return <ForgotPasswordModal />;
    case 'otp': return <OTPModal />;
    case 'new-password': return <NewPasswordModal />;
    case 'settings-profile':
    case 'settings-password': return <SettingsModal />;
    case 'book-session': return <BookSessionModal />;
    case 'consultation': return <ConsultationModal />;
    case 'contact-success': return <ContactSuccessModal />;
    case 'opt-out': return <OptOutModal />;
    default: return null;
  }
};

const ProtectedRoute = ({ children }: { children: React.ReactNode }) => {
  const { token, loading } = useAuth();
  const { openModal } = useModal();

  useEffect(() => {
    if (!loading && !token) {
      openModal('login');
    }
  }, [loading, token, openModal]);

  if (loading) {
    return (
      <div className="flex h-screen items-center justify-center">
        <div className="text-lg text-black/50">Loading...</div>
      </div>
    );
  }

  if (!token) {
    return <Navigate to="/" replace />;
  }

  return <>{children}</>;
};

const AdminRoute = ({ children }: { children: React.ReactNode }) => {
  const { token, user, loading } = useAuth();
  const { openModal } = useModal();

  useEffect(() => {
    if (!loading && !token) {
      openModal('login');
    }
  }, [loading, token, openModal]);

  if (loading) {
    return (
      <div className="flex h-screen items-center justify-center">
        <div className="text-lg text-black/50">Loading...</div>
      </div>
    );
  }

  if (!token) {
    return <Navigate to="/" replace />;
  }

  if (!user?.is_admin) {
    return <Navigate to="/dashboard" replace />;
  }

  return <>{children}</>;
};

// Pages outside the shared Navbar (each product has its own bespoke page
// header) that now embed <CountryBadge variant="inline" /> directly in
// that header. The Layout-level floating badge below is only a fallback
// for everything else under the same route prefixes — mid-funnel/checkout
// screens (e.g. /stale-listings/prospect, /custom-offers/plan) that have
// no persistent header of their own to embed into.
// A redirect that keeps the ?query and #hash (ad click IDs, email links' tokens).
const KeepQueryRedirect = ({ to }: { to: string }) => {
  const { search, hash } = useLocation();
  return <Navigate to={{ pathname: to, search, hash }} replace />;
};

// A Buy Abroad property's former address, /buyabroad/uk/listings/<id>.
const OldListingRedirect = () => {
  const { id } = useParams();
  const { search, hash } = useLocation();
  return <Navigate to={{ pathname: `/buyabroad/listings/${id ?? ''}`, search, hash }} replace />;
};

const EMBEDDED_COUNTRY_BADGE_PATHS = new Set([
  '/stale-listings',
  '/stale-listings/seller',
  '/stale-listings/agents',
  '/stale-listings/partnerships',
  // The prospect wizard (/check is its short alias) is UK-only end to end
  // — no international/currency angle — and its own header has no inline
  // badge slot to embed into, so the floating fallback just showed up
  // unexplained in the corner. Excluded outright rather than embedded.
  '/check',
  '/check/agent',
  '/assess/seller',
  '/assess/promo',
  '/assess/campaign',
  '/assess/agent',
  '/assess/complete',
  '/rm/seller',
  '/rm/agent',
  '/rm/complete',
  '/rm/report',
  '/assess/pricing',
  '/assess/how-it-works',
  '/rm/pricing',
  '/rm/how-it-works',
  '/offer/seller',
  '/offer/complete',
  '/offer/report',
  '/g/seller',
  '/g/agent',
  '/review/seller',
  '/review/agent',
  '/sell',
  '/property-assessment/seller',
  '/property-assessment/agent',
  '/stale-listings/prospect',
  '/stale-listings/prospect/complete',
  '/stale-listings/prospect/report',
  '/buyabroad/uk',
  '/buyabroad/uk/agents',
  '/buyabroad/listings',
  '/buyabroad/basket',
  '/buyabroad/consultation',
  '/buyabroad/favourites',
  '/buyabroad/favorites',
  '/buyabroad/uk/apply',
  '/buyabroad/ghana',
  '/buyabroad/southafrica',
  '/buyabroad/kenya',
  '/buyabroad/egypt',
  '/custom-offers',
]);
const hasEmbeddedCountryBadge = (pathname: string) =>
  EMBEDDED_COUNTRY_BADGE_PATHS.has(pathname) || pathname.startsWith('/buyabroad/listings/') || pathname.startsWith('/m/') || pathname.startsWith('/rm/dashboard/') || pathname.startsWith('/offer/dashboard/');

const Layout = ({ children }: { children: React.ReactNode }) => {
  const { pathname: rawPathname } = useLocation();
  // React Router's own route matching is case-insensitive by default, so
  // e.g. /CHECK (as printed on a physical letter, or however a visitor
  // types/pastes it) still renders StaleProspectWizard — but every check
  // below used to compare against `pathname` directly, which is whatever
  // case the browser's address bar actually has. /CHECK failed the
  // case-sensitive `=== '/check'` check, fell through to the default
  // branch, and wrapped the wizard's own header in the global Navbar too
  // — two nav bars stacked. Normalizing once here fixes that for every
  // path check below, not just /check.
  const pathname = rawPathname.toLowerCase();
  const isOnboarding = pathname.startsWith('/get-started');
  const isDashboard = pathname.startsWith('/dashboard');
  const isAdmin = pathname.startsWith('/admin');
  // /check is the short alias for /stale-listings/prospect (same
  // StaleProspectWizard component, same bespoke header/no-footer
  // treatment) — it doesn't start with /stale-listings itself, so it
  // needs to be named here explicitly or it falls through to the default
  // branch below and gets the global marketing Navbar + Footer wrapped
  // around it, which is not what its own page header/layout expects.
  // The ads landing pages (Meta: /assess/..., Google: /g/..., formerly
  // /property-assessment/...), the analyst-review pages (/review/...) and the
  // seller page (/sell)
  // are the same wizard, so they get the same treatment.
  const isStaleListings = pathname.startsWith('/stale-listings') || pathname === '/check' || pathname === '/check/agent' || pathname.startsWith('/assess/') || pathname.startsWith('/rm/') || pathname === '/offer' || pathname.startsWith('/offer/') || pathname.startsWith('/g/') || pathname.startsWith('/review/') || pathname === '/sell' || pathname.startsWith('/property-assessment/') || pathname.startsWith('/m/');
  const isCustomOffers = pathname.startsWith('/custom-offers');
  const isBuyAbroadUk = pathname.startsWith('/buyabroad/');
  // The country badge belongs on every public/product page (it's how
  // people move between the UK and international sides of the site), but
  // not inside authenticated internal tooling. Most pages now embed it
  // directly in their own header/navbar (see EMBEDDED_COUNTRY_BADGE_PATHS
  // and the shared Navbar) — this floating fallback only covers pages
  // with no persistent header of their own.
  const showCountryBadge = !isDashboard && !isAdmin && !hasEmbeddedCountryBadge(pathname);

  if (isDashboard || isAdmin || isStaleListings || isCustomOffers || isBuyAbroadUk) {
    return (
      <>
        {showCountryBadge && <CountryBadge />}
        <main className="flex-grow">{children}</main>
      </>
    );
  }

  return (
    <div className="flex flex-col min-h-screen">
      <Navbar />
      <main className="flex-grow">
        {children}
      </main>
      {!isOnboarding && <Footer />}
    </div>
  );
};

export default function App() {
  return (
    <AuthProvider>
    <ModalProvider>
      <Router>
        <ViewportStabilityManager />
        <ScrollToTop />
        <AttributionCapture />
        <MetaPageViews />
        <CookieBanner />
        <Layout>
          <Suspense fallback={<PageLoader />}>
            <Routes>
              <Route path="/" element={<GeoHome />} />
              <Route path="/home" element={<Home />} />
              <Route path="/about-us" element={<AboutUs />} />
              <Route path="/press" element={<Press />} />
              <Route path="/about" element={<Navigate to="/about-us" replace />} />
              <Route path="/buy-property-abroad" element={<BuyAbroad />} />
              <Route path="/abroad" element={<BuyAbroad />} />
              <Route path="/buyabroad/uk" element={<BuyAbroadUk />} />
              <Route path="/buyabroad/uk/agents" element={<BuyAbroadUkAgents />} />
              <Route path="/buyabroad/listings" element={<BuyAbroadUkListingsRedesign />} />
              <Route path="/buyabroad/basket" element={<BuyAbroadUkBasket />} />
              <Route path="/buyabroad/consultation" element={<BuyAbroadUkConsultation />} />
              <Route path="/buyabroad/favourites" element={<BuyAbroadUkFavourites />} />
              <Route path="/buyabroad/favorites" element={<Navigate to="/buyabroad/favourites" replace />} />
              <Route path="/buyabroad/listings/:id" element={<BuyAbroadUkListingDetailRedesign />} />
              {/* The marketplace's former /buyabroad/uk/... addresses (links, emails and ads already out). */}
              <Route path="/buyabroad/uk/listings" element={<KeepQueryRedirect to="/buyabroad/listings" />} />
              <Route path="/buyabroad/uk/listings/:id" element={<OldListingRedirect />} />
              <Route path="/buyabroad/uk/basket" element={<KeepQueryRedirect to="/buyabroad/basket" />} />
              <Route path="/buyabroad/uk/consultation" element={<KeepQueryRedirect to="/buyabroad/consultation" />} />
              <Route path="/buyabroad/uk/favourites" element={<KeepQueryRedirect to="/buyabroad/favourites" />} />
              <Route path="/buyabroad/uk/favorites" element={<KeepQueryRedirect to="/buyabroad/favourites" />} />
              <Route path="/buyabroad/uk/apply" element={<BuyAbroadUkApply />} />
              <Route path="/buyabroad/ghana" element={<BuyAbroadGhana />} />
              <Route path="/buyabroad/southafrica" element={<BuyAbroadSouthAfrica />} />
              <Route path="/buyabroad/kenya" element={<BuyAbroadKenya />} />
              <Route path="/buyabroad/egypt" element={<BuyAbroadEgypt />} />
              <Route path="/custom-offers" element={<CustomOffers />} />
              <Route path="/custom-offers/access" element={<CustomOffersAccess />} />
              <Route path="/custom-offers/portal" element={<CustomOffersPortal />} />
              <Route path="/custom-offers/proposal" element={<CustomOffersProposal />} />
              <Route path="/custom-offers/plan" element={<CustomOffersPlan />} />
              <Route path="/custom-offers/complete" element={<CustomOffersComplete />} />
              <Route path="/custom-offers/status/:reference" element={<CustomOffersStatus />} />
              <Route path="/buy-abroad" element={<Navigate to="/buy-property-abroad" replace />} />
              <Route path="/buyabroad" element={<Navigate to="/buy-property-abroad" replace />} />
              <Route path="/property-audit" element={<RelaunchAssessment />} />
              <Route path="/elite-property" element={<EliteProperty />} />
              <Route path="/buy-home" element={<BuyHome />} />
              <Route path="/complete-home-buying" element={<CompleteHomeBuying />} />
              <Route path="/contact-us" element={<Contact />} />
              <Route path="/contact" element={<Navigate to="/contact-us" replace />} />
              <Route path="/faq" element={<FAQ />} />
              <Route path="/countries" element={<Countries />} />
              <Route path="/property-purchase" element={<PropertyPurchase />} />
              <Route path="/get-started" element={<Onboarding />} />
              <Route path="/get-started/success" element={<OnboardingSuccess />} />
              <Route path="/terms" element={<TermsOfUse />} />
              <Route path="/privacy-policy" element={<PrivacyPolicy />} />
              <Route path="/cookie-policy" element={<CookiePolicy />} />
              <Route path="/refund-policy" element={<RefundPolicy />} />
              <Route path="/referrals" element={<Referrals />} />
              <Route path="/property-matching" element={<PropertyMatching />} />
              <Route path="/buyer-network" element={<BuyerNetwork />} />
              <Route path="/dashboard" element={<ProtectedRoute><Dashboard /></ProtectedRoute>} />
              <Route path="/dashboard/property-matching" element={<ProtectedRoute><DashboardPropertyMatching /></ProtectedRoute>} />
              <Route path="/dashboard/elite-property" element={<ProtectedRoute><DashboardEliteProperty /></ProtectedRoute>} />
              <Route path="/dashboard/sell-faster" element={<ProtectedRoute><DashboardSellFaster /></ProtectedRoute>} />
              <Route path="/dashboard/sale-audit" element={<ProtectedRoute><DashboardSaleAudit /></ProtectedRoute>} />
              <Route path="/dashboard/buyer-network" element={<ProtectedRoute><DashboardBuyerNetwork /></ProtectedRoute>} />
              <Route path="/dashboard/inbox" element={<ProtectedRoute><DashboardInbox /></ProtectedRoute>} />
              <Route path="/dashboard/users" element={<AdminRoute><DashboardUsers /></AdminRoute>} />
              <Route path="/dashboard/settings" element={<ProtectedRoute><DashboardSettings /></ProtectedRoute>} />
              <Route path="/admin" element={<ProtectedRoute><AdminPanel /></ProtectedRoute>} />
              <Route path="/checkout" element={<ProtectedRoute><CheckoutPage /></ProtectedRoute>} />
              <Route path="/stale-listings" element={<StaleListingsHome />} />
              <Route path="/stale-listings/seller" element={<StaleListingsLanding />} />
              <Route path="/stale-listings/agents" element={<StaleListingsAgents />} />
              <Route path="/stale-listings/partnerships" element={<StaleListingsPartnerships />} />
              <Route path="/stale-listings/prospect/complete" element={<StaleProspectWizard />} />
              <Route path="/stale-listings/prospect/report" element={<StaleProspectWizard />} />
              <Route path="/stale-listings/prospect/next-steps" element={<ProspectNextSteps />} />
              <Route path="/stale-listings/prospect" element={<StaleProspectWizard />} />
              {/* Short alias for the letter's printed fallback URL
                  ("heyhavlo.com/check") — added alongside /stale-listings/prospect,
                  not replacing it: the printed letter's static QR image already
                  encodes the old path, and that's a fixed pre-supplied asset,
                  not something regenerated per deploy, so it must keep working. */}
              <Route path="/check" element={<StaleProspectWizard />} />
              {/* Estate agencies: the code on the agent campaign letter (see AgentPortal.tsx). */}
              <Route path="/check/agent" element={<AgentPortal />} />
              {/* Meta-ads landing pages: /check with a listing-link box. */}
              {/* /assess/seller, /assess/agent and /assess/complete (where payment ends, the same address for both) share this route. */}
              <Route path="/assess/:page" element={<MetaAdsFunnel />} />
              {/* Copies of the Meta pages: /rm/seller, /rm/agent and /rm/complete, plus
                  /rm/report; leads tagged "rm_". The rest of Rightmove's journey keeps
                  /rm/ addresses too, for its Tag Manager container (app/services/funnel_paths.py). */}
              <Route path="/rm/:page" element={<RmAdsFunnel />} />
              <Route path="/rm/next-steps" element={<ProspectNextSteps journey="rm" />} />
              <Route path="/rm/dashboard/:token" element={<MonitorDashboard journey="rm" />} />
              {/* The Meta2 campaign page: /sell at a limited-time £59, leads tagged "meta2_".
                  /offer/seller, /offer/complete and /offer/report, with the rest of its
                  journey under /offer/ too (app/services/funnel_paths.py). */}
              <Route path="/offer" element={<Navigate to="/offer/seller" replace />} />
              <Route path="/offer/:page" element={<OfferFunnel />} />
              <Route path="/offer/next-steps" element={<ProspectNextSteps journey="offer" />} />
              <Route path="/offer/dashboard/:token" element={<MonitorDashboard journey="offer" />} />
              {/* The same pages for Google Ads; leads are tagged "Google ad". */}
              <Route path="/g/seller" element={<GoogleAdsSellerLanding />} />
              <Route path="/g/agent" element={<GoogleAdsAgentLanding />} />
              {/* The analyst-review funnel: report held 48 hours for an analyst (ReviewFunnel.tsx). */}
              <Route path="/review/seller" element={<ReviewSellerLanding />} />
              <Route path="/review/agent" element={<ReviewAgentLanding />} />
              {/* The seller page: its own Tag Manager container, no Meta Pixel (index.html). */}
              <Route path="/sell" element={<SellLanding />} />
              {/* Their first, longer addresses: ads and emails already out may still use them. */}
              <Route path="/property-assessment/seller" element={<KeepQueryRedirect to="/g/seller" />} />
              <Route path="/property-assessment/agent" element={<KeepQueryRedirect to="/g/agent" />} />
              {/* The 90-day dashboard that comes with a purchased report (texted once; see MonitorDashboard.tsx). */}
              <Route path="/m/:token" element={<MonitorDashboard />} />
              <Route path="/stale-listings/access" element={<StaleListingsAccess />} />
              <Route path="/stale-listings/review-access" element={<StaleListingsReviewAccess />} />
              <Route path="/stale-listings/portal" element={<StaleListingsPortal />} />
              <Route path="/stale-listings/questions" element={<StaleListingsQuestions />} />
              <Route path="/stale-listings/plan" element={<StaleListingsPlan />} />
              <Route path="/stale-listings/complete" element={<StaleListingsComplete />} />
              <Route path="/stale-listings/report/:reference" element={<StaleListingsReport />} />
              <Route path="/dashboard/stale-listings" element={<AdminRoute><DashboardStaleListings /></AdminRoute>} />
              <Route path="/stale-listings/review-dashboard" element={<DashboardStaleListings reviewMode />} />
              {/* Deliberately unauthenticated — see StaleProspectsConsole.tsx */}
              <Route path="/dashboard/stale-prospects" element={<StaleProspectsConsole country="UK" />} />
              <Route path="/dashboard/stale-prospects/america" element={<StaleProspectsConsole country="US" />} />
              <Route path="/dashboard/custom-offers" element={<AdminRoute><DashboardCustomOffers /></AdminRoute>} />
              <Route path="*" element={<NotFound />} />
            </Routes>
          </Suspense>
        </Layout>
        <ModalRenderer />
      </Router>
    </ModalProvider>
    </AuthProvider>
  );
}
