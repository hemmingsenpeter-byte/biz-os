"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  ArrowUpRight,
  BookOpen,
  ChartColumn,
  CheckCheck,
  CircleHelp,
  HeartPulse,
  Inbox,
  LogOut,
} from "lucide-react";
import {
  api,
  ApiError,
  errorMessage,
  readable,
  type ControlState,
  type Overview,
  type User,
} from "@/lib/api";
import { signInPath } from "@/lib/use-data";
import { PauseControl, PausedBanner } from "./control";
import { ErrorNotice, Loading, Mark } from "./ui";

const REFRESH = 30000;
const GUIDE =
  "https://github.com/hemmingsenpeter-byte/biz-os/blob/main/docs/OWNER_CONSOLE.md";
type Count = (overview: Overview) => number;
const NAV: {
  href: string;
  label: string;
  icon: typeof Inbox;
  count?: Count;
  counts?: string;
  ownerOnly?: boolean;
}[] = [
  {
    href: "/approvals",
    label: "Approvals",
    icon: Inbox,
    count: (o) => o.approvals_waiting,
    counts: "waiting for you",
  },
  {
    href: "/tasks",
    label: "Tasks",
    icon: CheckCheck,
    count: (o) => o.tasks_needing_owner,
    counts: "need you",
  },
  {
    href: "/health",
    label: "Health",
    icon: HeartPulse,
    count: (o) => o.open_alerts + (o.worker === "late" ? 1 : 0),
    counts: "to look at",
  },
  { href: "/scorecard", label: "Scorecard", icon: ChartColumn },
  { href: "/training", label: "Training", icon: BookOpen, ownerOnly: true },
];

const Session = createContext<User | null>(null);
export const useUser = () => useContext(Session);
const Control = createContext<{
  state: ControlState | null;
  refresh: () => void;
}>({ state: null, refresh: () => {} });
// Whether everything is paused; state is null until the first answer arrives.
export const useControl = () => useContext(Control);
const Status = createContext<{
  overview: Overview | null;
  refresh: () => void;
}>({ overview: null, refresh: () => {} });
// What is waiting and whether the worker is running, refreshed for every page.
export const useOverview = () => useContext(Status);

function healthOf(overview: Overview | null) {
  if (!overview) return { tone: "unknown", text: "Checking" };
  if (overview.worker === "late")
    return { tone: "bad", text: "Not responding" };
  if (overview.open_alerts)
    return {
      tone: "warn",
      text:
        overview.open_alerts === 1
          ? "1 problem"
          : `${overview.open_alerts} problems`,
    };
  if (overview.worker === "unknown")
    return { tone: "unknown", text: "Not started" };
  return { tone: "good", text: "All working" };
}

function NavLinks({
  className,
  user,
  overview,
}: {
  className: string;
  user: User;
  overview: Overview | null;
}) {
  const pathname = usePathname();
  return NAV.filter((item) => !item.ownerOnly || user.role === "owner").map(
    (item) => {
      const active = pathname.startsWith(item.href);
      const count = overview && item.count ? item.count(overview) : 0;
      return (
        <Link
          key={item.href}
          href={item.href}
          className={`${className} ${active ? "active" : ""}`}
          aria-current={active ? "page" : undefined}
          aria-label={
            count ? `${item.label}, ${count} ${item.counts}` : undefined
          }
        >
          <item.icon size={19} aria-hidden="true" />
          <span>{item.label}</span>
          {count > 0 && (
            <span className="nav-count" aria-hidden="true">
              {count > 99 ? "99+" : count}
            </span>
          )}
        </Link>
      );
    },
  );
}

export function Workspace({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [error, setError] = useState("");
  const [signingOut, setSigningOut] = useState(false);
  const signedIn = Boolean(user);
  useEffect(() => {
    if (signedIn) return;
    const controller = new AbortController();
    api<User>("/auth/me", { signal: controller.signal })
      .then(setUser)
      .catch((err) => {
        if (controller.signal.aborted) return;
        if (err instanceof ApiError && err.status === 401)
          router.replace(signInPath(pathname));
        else setError(errorMessage(err));
      });
    return () => controller.abort();
  }, [router, pathname, signedIn]);
  const [control, setControl] = useState<ControlState | null>(null);
  const refreshControl = useCallback(() => {
    api<ControlState>("/control")
      .then(setControl)
      .catch(() => {
        // Keep the last known state; the next check or action corrects it.
      });
  }, []);
  const [overview, setOverview] = useState<Overview | null>(null);
  const refreshOverview = useCallback(() => {
    api<Overview>("/overview")
      .then(setOverview)
      .catch((err) => {
        // Signed out in another tab, or the session ran out while the page was open.
        if (err instanceof ApiError && err.status === 401)
          router.replace(signInPath(window.location.pathname));
      });
  }, [router]);
  useEffect(() => {
    if (!signedIn) return;
    const refresh = () => {
      if (document.visibilityState === "hidden") return;
      refreshControl();
      refreshOverview();
    };
    refresh();
    const timer = window.setInterval(refresh, REFRESH);
    window.addEventListener("focus", refresh);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("focus", refresh);
    };
  }, [signedIn, pathname, refreshControl, refreshOverview]);
  const section = NAV.find((item) => pathname.startsWith(item.href));
  const waiting = overview?.approvals_waiting ?? 0;
  useEffect(() => {
    document.title = `${waiting ? `(${waiting}) ` : ""}${section?.label ?? "Workspace"} · BIZ OS`;
  }, [pathname, section, waiting]);
  const controlValue = useMemo(
    () => ({ state: control, refresh: refreshControl }),
    [control, refreshControl],
  );
  const statusValue = useMemo(
    () => ({ overview, refresh: refreshOverview }),
    [overview, refreshOverview],
  );
  async function logout() {
    setSigningOut(true);
    try {
      await api("/auth/logout", { method: "POST" });
      router.replace("/auth/login");
      router.refresh();
    } catch (err) {
      setError(errorMessage(err));
      setSigningOut(false);
    }
  }
  if (!user)
    return (
      <div className="initial-screen">
        <Mark />
        {error ? (
          <ErrorNotice retry={() => window.location.reload()}>
            {error}
          </ErrorNotice>
        ) : (
          <Loading label="Opening your workspace…" />
        )}
      </div>
    );
  const initials = (user.display_name || user.email)
    .split(/\s+/)
    .map((s) => s[0])
    .slice(0, 2)
    .join("")
    .toUpperCase();
  const business = overview?.business
    ? readable(overview.business)
    : "Your workspace";
  const health = healthOf(overview);
  // One request at a time: its decision bar takes the place of the tabs on a phone.
  const deciding = /^\/approvals\/./.test(pathname);
  return (
    <Session.Provider value={user}>
      <Control.Provider value={controlValue}>
        <Status.Provider value={statusValue}>
          <div className={`workspace ${deciding ? "is-deciding" : ""}`}>
            <aside className="sidebar">
              <Link
                href="/approvals"
                className="brand"
                aria-label="BIZ OS home"
              >
                <Mark />
                <span>
                  BIZ<span className="brand-light">OS</span>
                </span>
              </Link>
              <div className="workspace-label">
                <span className="workspace-monogram" aria-hidden="true">
                  {business.charAt(0)}
                </span>
                <div>
                  <strong>{business}</strong>
                  <span>Owner console</span>
                </div>
              </div>
              <nav aria-label="Main navigation">
                <NavLinks
                  className="nav-item"
                  user={user}
                  overview={overview}
                />
              </nav>
              <div className="sidebar-bottom">
                <a
                  className="support-link"
                  href={GUIDE}
                  target="_blank"
                  rel="noreferrer"
                >
                  <CircleHelp size={16} />
                  How this works
                  <ArrowUpRight size={14} />
                </a>
              </div>
            </aside>
            <div className="workspace-main">
              <header className="topbar">
                <div className="breadcrumb">
                  <Link
                    href="/approvals"
                    className="topbar-mark"
                    aria-label="BIZ OS home"
                  >
                    <Mark />
                  </Link>
                  <strong>{business}</strong>
                </div>
                <div className="account">
                  <Link
                    href="/health"
                    className={`health-light is-${health.tone}`}
                    aria-label={`System health: ${health.text}`}
                  >
                    <span className="health-dot" />
                    <span className="health-text">{health.text}</span>
                  </Link>
                  {control?.paused ? (
                    <span className="paused-chip">Paused</span>
                  ) : (
                    <PauseControl
                      mayResume={user.role === "owner"}
                      onChange={setControl}
                    />
                  )}
                  <span className="account-name">
                    {user.display_name || user.email}
                    <small>{user.role === "owner" ? "Owner" : "Staff"}</small>
                  </span>
                  <span className="avatar" aria-hidden="true">
                    {initials}
                  </span>
                  <button
                    className="icon-button logout"
                    aria-label="Sign out"
                    title="Sign out"
                    disabled={signingOut}
                    onClick={() => void logout()}
                  >
                    <LogOut size={18} />
                  </button>
                </div>
              </header>
              {control?.paused && (
                <PausedBanner
                  state={control}
                  mayResume={user.role === "owner"}
                  onChange={setControl}
                />
              )}
              <main id="main-content" className="main-content">
                {error && <ErrorNotice>{error}</ErrorNotice>}
                {children}
              </main>
            </div>
            {!deciding && (
              <nav className="tab-bar" aria-label="Sections">
                <NavLinks
                  className="tab-item"
                  user={user}
                  overview={overview}
                />
              </nav>
            )}
          </div>
        </Status.Provider>
      </Control.Provider>
    </Session.Provider>
  );
}
