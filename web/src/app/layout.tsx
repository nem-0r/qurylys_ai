import type { Metadata } from "next";
import localFont from "next/font/local";
import { Providers } from "@/components/providers";
import { Shell } from "@/components/shell";
import { localeScript } from "@/lib/locale-store";
import "./globals.css";
const notoSans = localFont({
  src: "../../public/fonts/noto-sans.woff2",
  variable: "--font-noto",
  display: "swap",
  weight: "100 900",
});
export const metadata: Metadata = {
  title: { default: "Обзор · Qurylys AI", template: "%s · Qurylys AI" },
  description: "Construction document review workspace",
};
const themeScript = `try{document.documentElement.dataset.theme=localStorage.getItem('qurylys-theme')||'light'}catch{}`;
export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="ru" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeScript }} />
        <script dangerouslySetInnerHTML={{ __html: localeScript }} />
      </head>
      <body className={notoSans.variable}>
        <Providers>
          <Shell>{children}</Shell>
        </Providers>
      </body>
    </html>
  );
}
