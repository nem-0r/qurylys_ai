"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { annotationCopy } from "@/lib/annotation-copy";
import { useI18n } from "./i18n-provider";

/** Lab sections: experiments (Path A/B research) and product annotation. */
export function ResearchTabs() {
  const { locale } = useI18n();
  const copy = annotationCopy(locale);
  const pathname = usePathname() ?? "";
  const annotation = pathname.startsWith("/research/annotation");
  const tabs = [
    { href: "/research", label: copy.tabExperiments, current: !annotation },
    { href: "/research/annotation", label: copy.tab, current: annotation },
  ];
  return (
    <nav className="ann-tabs" aria-label={copy.tabsLabel}>
      {tabs.map((tab) => (
        <Link key={tab.href} href={tab.href} className={`ann-tab${tab.current ? " active" : ""}`} aria-current={tab.current ? "page" : undefined}>{tab.label}</Link>
      ))}
    </nav>
  );
}
