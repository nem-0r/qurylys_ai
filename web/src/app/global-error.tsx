"use client";
import { useSyncExternalStore } from "react";
import { getLocale, subscribeLocale } from "@/lib/locale-store";

export default function GlobalError({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  const kk = useSyncExternalStore(subscribeLocale, getLocale, () => "ru") === "kk";
  return <html lang={kk ? "kk" : "ru"}><body>
    <main role="alert" style={{ fontFamily: "sans-serif", padding: 32 }}>
      <h1>{kk ? "Бетті жүктеу мүмкін болмады" : "Не удалось загрузить страницу"}</h1>
      <button onClick={reset}>{kk ? "Қайталау" : "Повторить"}</button>
    </main>
  </body></html>;
}
