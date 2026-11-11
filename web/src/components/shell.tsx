"use client";
import { useI18n } from "./i18n-provider";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState, useSyncExternalStore } from "react";
import {
  ArrowUpRight,
  Blocks,
  Bot,
  ChevronDown,
  FileScan,
  FlaskConical,
  FolderKanban,
  LayoutDashboard,
  Menu,
  Moon,
  PanelLeftClose,
  Settings2,
  ShieldCheck,
  Sun,
} from "lucide-react";
import { USE_MOCKS } from "@/lib/api/client";
import { useWorkspace } from "./providers";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
import { LocaleSelect } from "./locale-select";
import { packageCopy } from "@/lib/packages-copy";
const nav = [
  { href: "/", label: "dashboard", icon: LayoutDashboard },
  { href: "/projects", label: "projects", icon: FolderKanban },
  { href: "/analyzer", label: "analyzer", icon: FileScan },
  { href: "/validation", label: "validation", icon: ShieldCheck },
  { href: "/assistant", label: "assistant", icon: Bot },
  { href: "/research", label: "research", icon: FlaskConical },
] as const;
const subscribe = (fn: () => void) => {
  window.addEventListener("qurylys-theme", fn);
  return () => window.removeEventListener("qurylys-theme", fn);
};
const snapshot = () => document.documentElement.dataset.theme === "dark";
export function Shell({ children }: { children: React.ReactNode }) {
  const { t, locale } = useI18n();
  const packageTitle = packageCopy(locale).title;
  const pathname = usePathname();
  useEffect(() => {
    const title = pathname === "/packages" ? packageTitle : pathname === "/settings" ? t.settings.title : pathname === "/reviews" ? t.reviewSession.title : pathname.startsWith("/projects/") ? t.projects.workspace : nav.find((item) => item.href === pathname || (item.href !== "/" && pathname.startsWith(`${item.href}/`)))?.label;
    const expected = `${title && title in t.nav ? t.nav[title as keyof typeof t.nav] : title || t.common.notFound} · Qurylys AI`;
    const synchronize = () => { if (document.title !== expected) document.title = expected; };
    synchronize();
    // Next may finish inserting route metadata after this client layout effect.
    // Keep the user's selected language without refreshing/remounting forms.
    const observer = new MutationObserver(synchronize);
    observer.observe(document.head, { childList: true, subtree: true, characterData: true });
    return () => observer.disconnect();
  }, [pathname, t, packageTitle]);
  const router = useRouter();
  const workspace = useWorkspace();
  const [menu, setMenu] = useState(false);
  const dark = useSyncExternalStore(subscribe, snapshot, () => false);
  function toggle() {
    const theme = dark ? "light" : "dark";
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem("qurylys-theme", theme);
    } catch {}
    window.dispatchEvent(new Event("qurylys-theme"));
  }
  return (
    <div className="app-shell">
      <a className="skip-link" href="#main">
        {t.common.skip}
      </a>
      {menu && (
        <button
          className="nav-scrim"
          aria-label={t.common.close}
          onClick={() => setMenu(false)}
        />
      )}
      <aside
        id="workspace-navigation"
        className={`sidebar ${menu ? "sidebar-open" : ""}`}
      >
        <Link href="/" className="wordmark">
          {t.brand}
          <span className="brand-point" />
        </Link>
        <div className="sidebar-caption">{t.product}</div>
        <nav aria-label={t.product}>
          {nav.map(({ href, label, icon: Icon }) => (
            <Link
              key={href}
              href={href}
              aria-current={
                (href === "/" ? pathname === "/" : pathname.startsWith(href) || (href === "/validation" && pathname === "/reviews"))
                  ? "page"
                  : undefined
              }
              onClick={() => setMenu(false)}
            >
              <Icon size={18} strokeWidth={1.6} />
              {t.nav[label]}
            </Link>
          ))}
          <Link href="/packages" aria-current={pathname === "/packages" ? "page" : undefined} onClick={() => setMenu(false)}><FolderKanban size={18} strokeWidth={1.6} />{packageTitle}</Link>
          <span className="nav-disabled" aria-disabled="true">
            <Blocks size={18} />
            {t.nav.model}
            <span className="later">{t.nav.later}</span>
          </span>
        </nav>
        <div className="sidebar-bottom">
          <Link
            href="/settings"
            aria-current={pathname === "/settings" ? "page" : undefined}
          >
            <Settings2 size={18} />
            {t.nav.settings}
          </Link>
          <div className="local-card">
            <span className="local-dot" />
            <div>
              {t.common.local}
              <small>{t.dashboard.note}</small>
            </div>
          </div>
        </div>
      </aside>
      <div className="main-shell">
        <header className="topbar">
          <div className="topbar-left">
            <Button
              variant="ghost"
              size="icon"
              className="mobile-menu"
              aria-label={t.common.menu}
              aria-controls="workspace-navigation"
              aria-expanded={menu}
              onClick={() => setMenu(!menu)}
            >
              {menu ? <PanelLeftClose size={19} /> : <Menu size={19} />}
            </Button>
            <span className="topbar-label">{t.common.project}</span>
            <div className="project-select">
              <select
                name="active-project"
                aria-label={t.common.selectProject}
                value={workspace.projectId}
                onChange={(e) => {
                  const id = e.target.value;
                  workspace.setProjectId(id);
                  if (pathname.startsWith("/projects/"))
                    router.push(`/projects/${encodeURIComponent(id)}`);
                  if (pathname === "/analyzer") router.push("/analyzer");
                  if (pathname === "/reviews") router.push(`/reviews?project=${encodeURIComponent(id)}`);
                }}
              >
                <option value="" disabled>
                  {workspace.isPending
                    ? t.common.loading
                    : t.common.selectProject}
                </option>
                {workspace.projects.map((project) => (
                  <option key={project.id} value={project.id}>
                    {project.name}
                  </option>
                ))}
              </select>
              <ChevronDown size={14} />
            </div>
          </div>
          <div className="topbar-right">
            <LocaleSelect compact />
            {USE_MOCKS && <Badge tone="warning">{t.demo}</Badge>}
            <span className="topbar-divider" />
            <Button
              variant="ghost"
              size="icon"
              aria-label={t.common.theme}
              onClick={toggle}
            >
              {dark ? <Sun size={18} /> : <Moon size={18} />}
            </Button>
            <span className="avatar" role="img" aria-label={t.common.local}>
              QA
            </span>
          </div>
        </header>
        <main id="main" className="content">
          {children}
        </main>
        <footer className="app-footer">
          <span>
            {t.brand} <span className="muted">/ {t.common.local}</span>
          </span>
          <Link href="/settings">
            {t.nav.settings}
            <ArrowUpRight size={12} />
          </Link>
        </footer>
      </div>
    </div>
  );
}
