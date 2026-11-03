"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, useSyncExternalStore } from "react";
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
import { ru } from "@/lib/i18n";
import { USE_MOCKS } from "@/lib/api/client";
import { useWorkspace } from "./providers";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";
const nav = [
  { href: "/", label: ru.nav.dashboard, icon: LayoutDashboard },
  { href: "/projects", label: ru.nav.projects, icon: FolderKanban },
  { href: "/analyzer", label: ru.nav.analyzer, icon: FileScan },
  { href: "/validation", label: ru.nav.validation, icon: ShieldCheck },
  { href: "/assistant", label: ru.nav.assistant, icon: Bot },
  { href: "/research", label: ru.nav.research, icon: FlaskConical },
];
const subscribe = (fn: () => void) => {
  window.addEventListener("qurylys-theme", fn);
  return () => window.removeEventListener("qurylys-theme", fn);
};
const snapshot = () => document.documentElement.dataset.theme === "dark";
export function Shell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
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
        {ru.common.skip}
      </a>
      {menu && (
        <button
          className="nav-scrim"
          aria-label={ru.common.close}
          onClick={() => setMenu(false)}
        />
      )}
      <aside
        id="workspace-navigation"
        className={`sidebar ${menu ? "sidebar-open" : ""}`}
      >
        <Link href="/" className="wordmark">
          {ru.brand}
          <span className="brand-point" />
        </Link>
        <div className="sidebar-caption">{ru.product}</div>
        <nav aria-label={ru.product}>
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
              {label}
            </Link>
          ))}
          <span className="nav-disabled" aria-disabled="true">
            <Blocks size={18} />
            {ru.nav.model}
            <span className="later">{ru.nav.later}</span>
          </span>
        </nav>
        <div className="sidebar-bottom">
          <Link
            href="/settings"
            aria-current={pathname === "/settings" ? "page" : undefined}
          >
            <Settings2 size={18} />
            {ru.nav.settings}
          </Link>
          <div className="local-card">
            <span className="local-dot" />
            <div>
              {ru.common.local}
              <small>{ru.dashboard.note}</small>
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
              aria-label={ru.common.menu}
              aria-controls="workspace-navigation"
              aria-expanded={menu}
              onClick={() => setMenu(!menu)}
            >
              {menu ? <PanelLeftClose size={19} /> : <Menu size={19} />}
            </Button>
            <span className="topbar-label">{ru.common.project}</span>
            <div className="project-select">
              <select
                aria-label={ru.common.selectProject}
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
                    ? ru.common.loading
                    : ru.common.selectProject}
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
            {USE_MOCKS && <Badge tone="warning">{ru.demo}</Badge>}
            <span className="topbar-divider" />
            <Button
              variant="ghost"
              size="icon"
              aria-label={ru.common.theme}
              onClick={toggle}
            >
              {dark ? <Sun size={18} /> : <Moon size={18} />}
            </Button>
            <span className="avatar" aria-label={ru.common.local}>
              QA
            </span>
          </div>
        </header>
        <main id="main" className="content">
          {children}
        </main>
        <footer className="app-footer">
          <span>
            {ru.brand} <span className="muted">/ {ru.common.local}</span>
          </span>
          <Link href="/settings">
            {ru.nav.settings}
            <ArrowUpRight size={12} />
          </Link>
        </footer>
      </div>
    </div>
  );
}
