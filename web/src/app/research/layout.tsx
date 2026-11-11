import type { Metadata } from "next";
import { ResearchTabs } from "@/components/research-tabs";
export const metadata: Metadata = { title: "Лаборатория" };
export default function Layout({ children }: { children: React.ReactNode }) {
  return <><ResearchTabs />{children}</>;
}
