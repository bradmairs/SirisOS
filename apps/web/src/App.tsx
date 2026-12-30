import { ScrollToTop, VisitTracker, SectionTabs } from "./components/Sections";
import { FeatureTracker } from "./components/FeatureTracker";
import { SyncBar } from "./components/SyncBar";
import { AppPresence } from "./components/Smart";
import { WorkoutBar } from "./components/WorkoutBar";
import { AskAbout } from "./components/AskAbout";
import { SecretPrompt } from "./components/SecretPrompt";
import { Suspense, lazy, useCallback, useEffect, useRef, useState } from "react";
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { startLive } from "./api/live";
import { useScreenTimes } from "./api/speedReport";
import { StaleCodeBoundary } from "./components/StaleCodeBoundary";
import { PullToRefresh } from "./components/PullToRefresh";
import { Menu, Mic, PenLine, Search } from "lucide-react";
import { onUnauthorised, session } from "./api/client";
import { inNativeApp, nativeSession } from "./api/nativeApp";
import { Dock } from "./components/Dock";
import { NativeTop } from "./components/NativeTop";
import { LogoMark } from "./components/Logo";
import { useMorningBrief } from "./components/MorningBrief";
import { useEdgeSwipe } from "./components/EdgeSwipe";
import { useSearchShortcut } from "./components/searchShortcut";
import { Shortcuts } from "./components/shortcuts";
import { AppSheet } from "./screens/AppSheet";
import { Sidebar } from "./components/Sidebar";
import { Wallpaper } from "./components/Wallpaper";
import { Home, useApps } from "./screens/Home";
import { Login } from "./screens/Login";
import { UndoBanner } from "./components/Undo";
import { WallScreen } from "./screens/Wall";
import { ActScreen } from "./screens/Act";

// Home ships in the main bundle; every other screen is its own chunk,
// fetched in the background once the shell is idle (see warmScreens).
const loadAssistant = () => import("./screens/Assistant");
const loadBrain = () => import("./screens/Brain");
const loadLinks = () => import("./screens/Links");
const loadEngineering = () => import("./screens/Engineering");
const loadBrief = () => import("./screens/Brief");
const loadSearch = () => import("./components/SearchPalette");
const loadCareer = () => import("./screens/Career");
const loadInbox = () => import("./components/Inbox");
const loadStatus = () => import("./screens/Status");
const loadSecurity = () => import("./screens/Security");
const loadTerminal = () => import("./screens/Terminal");
const loadTasks = () => import("./screens/Tasks");
const loadWrapUp = () => import("./screens/WrapUp");
const loadReview = () => import("./screens/Review");
const loadCapture = () => import("./components/QuickCapture");
const loadTalk = () => import("./components/Talk");
const loadProjects = () => import("./screens/Projects");
const loadTrends = () => import("./screens/Trends");
const loadHouse = () => import("./screens/House");
const loadTraining = () => import("./screens/Training");
const loadGym = () => import("./screens/Gym");
const loadWork = () => import("./screens/Work");
const loadGymWorkout = () => import("./screens/GymWorkout");
const loadHealth = () => import("./screens/Health");
const loadLife = () => import("./screens/Life");
const loadBudget = () => import("./screens/Budget");
const loadThings = () => import("./screens/Things");
const Assistant = lazy(() => loadAssistant().then((m) => ({ default: m.Assistant })));
const Brain = lazy(() => loadBrain().then((m) => ({ default: m.Brain })));
const Links = lazy(() => loadLinks().then((m) => ({ default: m.Links })));
const Engineering = lazy(() => loadEngineering().then((m) => ({ default: m.Engineering })));
const BriefScreen = lazy(() => loadBrief().then((m) => ({ default: m.BriefScreen })));
const BriefOverlay = lazy(() => loadBrief().then((m) => ({ default: m.BriefOverlay })));
const Career = lazy(() => loadCareer().then((m) => ({ default: m.Career })));
const ProjectsScreen = lazy(() => loadProjects().then((m) => ({ default: m.ProjectsScreen })));
const ProjectScreen = lazy(() => loadProjects().then((m) => ({ default: m.ProjectScreen })));
const HouseScreen = lazy(() => loadHouse().then((m) => ({ default: m.HouseScreen })));
const HomeLabScreen = lazy(() => import("./screens/HomeLab").then((m) => ({ default: m.HomeLabScreen })));
const HandbookScreen = lazy(() => import("./screens/Handbook").then((m) => ({ default: m.HandbookScreen })));
const SectionsUseScreen = lazy(() => import("./screens/SectionsUse").then((m) => ({ default: m.SectionsUseScreen })));
const TrainingScreen = lazy(() => loadTraining().then((m) => ({ default: m.TrainingScreen })));
const GymScreen = lazy(() => loadGym().then((m) => ({ default: m.GymScreen })));
const WorkScreen = lazy(() => loadWork().then((m) => ({ default: m.WorkScreen })));
const GymWorkoutScreen = lazy(() => loadGymWorkout().then((m) => ({ default: m.GymWorkoutScreen })));
const HealthScreen = lazy(() => loadHealth().then((m) => ({ default: m.HealthScreen })));
const LifeScreen = lazy(() => loadLife().then((m) => ({ default: m.LifeScreen })));
const BudgetScreen = lazy(() => loadBudget().then((m) => ({ default: m.BudgetScreen })));
const TaxScreen = lazy(() => import("./screens/Tax").then((m) => ({ default: m.TaxScreen })));
const TaxCarScreen = lazy(() => import("./screens/TaxCar").then((m) => ({ default: m.TaxCarScreen })));
const DoneForYouScreen = lazy(() => import("./screens/SmartCards2").then((m) => ({ default: m.DoneForYouScreen })));
const SiteVisitScreen = lazy(() => import("./screens/SiteVisit").then((m) => ({ default: m.SiteVisitScreen })));
const GiftsScreen = lazy(() => import("./screens/Gifts").then((m) => ({ default: m.GiftsScreen })));
const TimelineScreen = lazy(() => import("./screens/Timeline").then((m) => ({ default: m.TimelineScreen })));
const CronScreen = lazy(() => import("./screens/Cron").then((m) => ({ default: m.CronScreen })));
const CostsScreen = lazy(() => import("./screens/Costs").then((m) => ({ default: m.CostsScreen })));
const CarScreen = lazy(() => import("./screens/CarPage").then((m) => ({ default: m.CarScreen })));
const YearReviewScreen = lazy(() => import("./screens/YearReview").then((m) => ({ default: m.YearReviewScreen })));
const ChangesScreen = lazy(() => import("./screens/Changes").then((m) => ({ default: m.ChangesScreen })));
const SpeedScreen = lazy(() => import("./screens/Speed").then((m) => ({ default: m.SpeedScreen })));
const JobsScreen = lazy(() => import("./screens/Jobs").then((m) => ({ default: m.JobsScreen })));
const TrailsScreen = lazy(() => import("./screens/Trails").then((m) => ({ default: m.TrailsScreen })));
const ShoesScreen = lazy(() => import("./screens/Shoes").then((m) => ({ default: m.ShoesScreen })));
const RegisterScreen = lazy(() => import("./screens/Register").then((m) => ({ default: m.RegisterScreen })));
const PlantsScreen = lazy(() => import("./screens/Plants").then((m) => ({ default: m.PlantsScreen })));
const WeekScreen = lazy(() => import("./screens/Routines").then((m) => ({ default: m.WeekScreen })));
const MealsScreen = lazy(() => import("./screens/Meals").then((m) => ({ default: m.MealsScreen })));
const TravelScreen = lazy(() => import("./screens/Travel").then((m) => ({ default: m.TravelScreen })));
const ThingsScreen = lazy(() => loadThings().then((m) => ({ default: m.ThingsScreen })));
const TrendsScreen = lazy(() => loadTrends().then((m) => ({ default: m.TrendsScreen })));
const Talk = lazy(() => loadTalk().then((m) => ({ default: m.Talk })));
const QuickCapture = lazy(() => loadCapture().then((m) => ({ default: m.QuickCapture })));
const SecurityScreen = lazy(() => loadSecurity().then((m) => ({ default: m.SecurityScreen })));
const TerminalScreen = lazy(() => loadTerminal().then((m) => ({ default: m.TerminalScreen })));
const TasksScreen = lazy(() => loadTasks().then((m) => ({ default: m.TasksScreen })));
const WrapUpScreen = lazy(() => loadWrapUp().then((m) => ({ default: m.WrapUpScreen })));
const ReviewScreen = lazy(() => loadReview().then((m) => ({ default: m.ReviewScreen })));
const StatusScreen = lazy(() => loadStatus().then((m) => ({ default: m.StatusScreen })));
const InboxScreen = lazy(() => loadInbox().then((m) => ({ default: m.InboxScreen })));
const SearchPalette = lazy(() => loadSearch().then((m) => ({ default: m.SearchPalette })));

function warmScreens() {
  const warm = () => [loadAssistant, loadBrain, loadLinks, loadEngineering, loadBrief, loadSearch, loadCareer, loadInbox, loadCapture].forEach((load) => load().catch(() => undefined));
  const idle = (window as Window & { requestIdleCallback?: (cb: () => void, opts?: { timeout: number }) => number }).requestIdleCallback;
  if (idle) idle(warm, { timeout: 3000 });
  else window.setTimeout(warm, 1500);
}

/** /?attention=<id> (7.3): SirisAI's "Approve in SirisOS" push button. Opens
 * the Inbox on that approval, ready for the PIN. */
function HomeOrApproval() {
  const location = useLocation();
  const id = new URLSearchParams(location.search).get("attention");
  if (id && /^\d+$/.test(id)) return <Navigate to={`/inbox?focus=ai:${id}`} replace />;
  return <Home />;
}

/** /capture (a Home Screen link): open quick capture over Home. */
function OpenCapture({ onOpen }: { onOpen: () => void }) {
  const navigate = useNavigate();
  useEffect(() => {
    onOpen();
    navigate("/", { replace: true });
  }, [onOpen, navigate]);
  return null;
}

// Screens that don't name the tab themselves.
const TITLES: Record<string, string> = { "/": "Home", "/assistant": "SirisAI", "/brain": "Siris", "/links": "Links", "/engineering": "Engineering", "/work": "Work", "/career": "Career", "/brief": "Brief" };

function ScreenFallback() {
  return (
    <div className="screen-fallback" aria-busy="true" aria-label="Loading">
      <div className="skeleton" style={{ height: 34, width: "45%" }} />
      <div className="skeleton" style={{ height: 120 }} />
    </div>
  );
}

export function App() {
  const [user, setUser] = useState<string | null>(session.token() ? session.user() : null);
  useEffect(() => onUnauthorised(() => setUser(null)), []);
  // 12.23: in the iPhone app, sign in with the app's paired-device session instead of showing Login. A token that was
  // already tried isn't tried again, so a device that was unpaired lands on Login rather than looping.
  const tried = useRef<string | null>(null);
  useEffect(() => {
    if (user !== null || !inNativeApp()) return;
    let live = true;
    nativeSession().then((fresh) => {
      if (!live || !fresh || fresh.token === tried.current) return;
      tried.current = fresh.token;
      session.save(fresh.token, fresh.user);
      setUser(fresh.user);
    });
    return () => { live = false; };
  }, [user]);

  return (
    <BrowserRouter>
      <Wallpaper />
      <Routes>
        <Route path="/act" element={<ActScreen signedIn={user !== null} />} />
        {/* 11.15: the kitchen tablet: no sign-in, its own read-only key */}
        <Route path="/wall" element={<WallScreen />} />
        <Route path="*" element={user === null ? <Login onLogin={setUser} /> : <Shell user={user} onSignOut={() => { session.clear(); setUser(null); }} />} />
      </Routes>
    </BrowserRouter>
  );
}

function Shell({ user, onSignOut }: { user: string; onSignOut: () => void }) {
  const { apps } = useApps(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const closeMenu = useCallback(() => setMenuOpen(false), []);
  // Swipe in from the left edge to open the menu, and back to close it (phones and tablets).
  useEdgeSwipe({ open: menuOpen, onOpen: () => setMenuOpen(true), onClose: closeMenu });
  const morning = useMorningBrief();
  const { pathname } = useLocation();
  const onBriefScreen = pathname === "/brief";
  // A workout has the whole screen: the tab bar is one mistap from leaving it.
  const inWorkout = pathname === "/gym/workout";
  useEffect(() => {
    const title = TITLES[`/${pathname.split("/")[1]}`];
    if (title) document.title = `${title} · SirisOS`;
  }, [pathname]);
  const [searching, setSearching] = useState(false);
  const openSearch = useCallback(() => {
    setMenuOpen(false);
    setSearching(true);
  }, []);
  const closeSearch = useCallback(() => setSearching(false), []);
  const [capturing, setCapturing] = useState(false);
  const openCapture = useCallback(() => {
    setMenuOpen(false);
    setCapturing(true);
  }, []);
  const closeCapture = useCallback(() => setCapturing(false), []);
  const [talking, setTalking] = useState(false);
  const topbar = useRef<HTMLElement>(null);
  const openTalk = useCallback(() => {
    setMenuOpen(false);
    setTalking(true);
  }, []);
  const closeTalk = useCallback(() => setTalking(false), []);
  useSearchShortcut(openSearch);
  useScreenTimes(pathname);
  const [sheetFor, setSheetFor] = useState<string | null>(null);
  const sheetApp = sheetFor ? apps?.find((a) => a.id === sheetFor) : undefined;
  useEffect(warmScreens, []);
  useEffect(startLive, []);  // 12.65: other devices' changes, as they happen

  return (
    <div className="frame">
      <Sidebar apps={apps} user={user} open={menuOpen} onClose={closeMenu} onSignOut={onSignOut} onSearch={openSearch} onCapture={openCapture} />
      <header className="topbar" ref={topbar}>
        <button type="button" data-top="menu" className="icon-link topbar__menu" onClick={() => setMenuOpen(true)} aria-label="Open menu">
          <Menu size={20} aria-hidden="true" />
        </button>
        <Link to="/" className="topbar__home" aria-label="SirisOS home">
          <LogoMark size={30} />
          <span className="topbar__word">SIRIS<b>OS</b></span>
        </Link>
        <AskAbout variant="topbar" />
        <SecretPrompt />
        <button type="button" data-tool="talk" data-top="talk" className="icon-link topbar__talk" onClick={openTalk} aria-label="Talk to SirisOS">
          <Mic size={19} aria-hidden="true" />
        </button>
        <button type="button" data-tool="capture" data-top="capture" className="icon-link topbar__capture" onClick={openCapture} aria-label="Quick capture">
          <PenLine size={19} aria-hidden="true" />
        </button>
        <button type="button" data-tool="search" data-top="search" className="icon-link topbar__search" onClick={openSearch} aria-label="Search everything">
          <Search size={20} aria-hidden="true" />
        </button>
      </header>
      <main className="shell">
        <WorkoutBar />
        <AppPresence />
        <SyncBar />
        <ScrollToTop />
        <UndoBanner />
        <VisitTracker />
        <FeatureTracker />
        <SectionTabs />
        <PullToRefresh>
        <StaleCodeBoundary resetKey={pathname}>
        <Suspense fallback={<ScreenFallback />}>
        <Routes>
          <Route path="/" element={<HomeOrApproval />} />
          <Route path="/assistant" element={<Assistant />} />
          <Route path="/brain" element={<Brain />} />
          <Route path="/links" element={<Links />} />
          <Route path="/engineering/*" element={<Engineering />} />
          <Route path="/brief" element={<BriefScreen />} />
          <Route path="/career" element={<Career />} />
          <Route path="/inbox" element={<InboxScreen />} />
          <Route path="/status" element={<StatusScreen />} />
          <Route path="/jobs" element={<JobsScreen />} />
          <Route path="/costs" element={<CostsScreen />} />
          <Route path="/car" element={<CarScreen />} />
          <Route path="/year/review" element={<YearReviewScreen />} />
          <Route path="/changes" element={<ChangesScreen />} />
          <Route path="/speed" element={<SpeedScreen />} />
          <Route path="/cron" element={<CronScreen />} />
          <Route path="/timeline" element={<TimelineScreen />} />
          <Route path="/done-for-you" element={<DoneForYouScreen />} />
          <Route path="/ask" element={<Navigate to="/timeline" replace />} />
          <Route path="/site-visit" element={<SiteVisitScreen />} />
          <Route path="/gifts" element={<GiftsScreen />} />
          <Route path="/homelab" element={<HomeLabScreen />} />
          <Route path="/handbook" element={<HandbookScreen />} />
          <Route path="/sections" element={<SectionsUseScreen />} />
          <Route path="/security" element={<SecurityScreen />} />
          <Route path="/terminal" element={<TerminalScreen />} />
          <Route path="/tasks" element={<TasksScreen />} />
          <Route path="/projects" element={<ProjectsScreen />} />
          <Route path="/year" element={<TrendsScreen />} />
          <Route path="/house" element={<HouseScreen />} />
          <Route path="/fitness" element={<TrainingScreen />} />
          <Route path="/trails" element={<TrailsScreen />} />
          <Route path="/training" element={<Navigate to="/fitness" replace />} />
          <Route path="/work" element={<WorkScreen />} />
          <Route path="/gym" element={<GymScreen />} />
          <Route path="/gym/workout" element={<GymWorkoutScreen />} />
          <Route path="/health" element={<HealthScreen />} />
          <Route path="/life" element={<LifeScreen />} />
          <Route path="/life/photo-receipts" element={<LifeScreen />} />
          <Route path="/budget" element={<BudgetScreen />} />
          <Route path="/tax" element={<TaxScreen />} />
          <Route path="/tax/car" element={<TaxCarScreen />} />
          <Route path="/meals" element={<MealsScreen />} />
          <Route path="/register" element={<RegisterScreen />} />
          <Route path="/shoes" element={<ShoesScreen />} />
          <Route path="/plants" element={<PlantsScreen />} />
          <Route path="/week" element={<WeekScreen />} />
          <Route path="/travel" element={<TravelScreen />} />
          <Route path="/things" element={<ThingsScreen />} />
          <Route path="/projects/:title" element={<ProjectScreen />} />
          <Route path="/wrapup" element={<WrapUpScreen />} />
          <Route path="/review" element={<ReviewScreen />} />
          <Route path="/capture" element={<OpenCapture onOpen={openCapture} />} />
          <Route path="/talk" element={<OpenCapture onOpen={openTalk} />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        </Suspense>
        </StaleCodeBoundary>
        </PullToRefresh>
      </main>
      <Dock hidden={inWorkout} />
      <NativeTop bar={topbar} />
      {!inWorkout && <Shortcuts />}
      {talking && (
        <Suspense fallback={null}>
          <Talk onClose={closeTalk} />
        </Suspense>
      )}
      {capturing && (
        <Suspense fallback={null}>
          <QuickCapture onClose={closeCapture} />
        </Suspense>
      )}
      {searching && (
        <Suspense fallback={null}>
          <SearchPalette onClose={closeSearch} onOpenApp={setSheetFor} />
        </Suspense>
      )}
      {sheetApp && <AppSheet appId={sheetApp.id} initial={sheetApp} onClose={() => setSheetFor(null)} />}
      {morning.open && !onBriefScreen && (
        <Suspense fallback={null}>
          <BriefOverlay onClose={morning.close} />
        </Suspense>
      )}
    </div>
  );
}
