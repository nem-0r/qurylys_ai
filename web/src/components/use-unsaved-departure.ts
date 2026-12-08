"use client";
import { useEffect } from "react";

// Visited task panels remain mounted while hidden. Consent belongs to the
// navigation event, so multiple dirty panels must not ask for it again.
const confirmedDepartures = new WeakSet<Event>();

/** Protect departures without persisting private drafts or rewriting router history. */
export function useUnsavedDeparture(dirty: boolean, message: string) {
  useEffect(() => {
    if (!dirty) return;
    const beforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    const followLink = (event: MouseEvent) => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const anchor = event.target instanceof Element ? event.target.closest("a[href]") : null;
      if (!(anchor instanceof HTMLAnchorElement) || anchor.download || (anchor.target && anchor.target !== "_self")) return;
      const destination = new URL(anchor.href);
      // External departures use the browser's beforeunload dialog, avoiding
      // two confirmations for the same navigation.
      if (destination.origin !== location.origin) return;
      if (destination.href === window.location.href || (destination.origin === location.origin && destination.pathname === location.pathname && destination.search === location.search)) return;
      if (confirmedDepartures.has(event)) return;
      if (!window.confirm(message)) {
        event.preventDefault();
        event.stopPropagation();
      } else {
        confirmedDepartures.add(event);
      }
    };
    const traverseHistory = (event: NavigateEvent) => {
      // Back/Forward changes the SPA route without beforeunload or a link click.
      // Cancellation must precede popstate; never "undo" a committed traversal
      // with history.go(), which can race the router and corrupt Back/Forward.
      // Some browser traversals cannot be cancelled. Keep native departures
      // under beforeunload and leave push/replace to the application's router.
      if (event.navigationType !== "traverse" || !event.cancelable || event.defaultPrevented || !event.destination.sameDocument) return;
      const destination = new URL(event.destination.url);
      if (destination.origin !== location.origin || (destination.pathname === location.pathname && destination.search === location.search)) return;
      if (confirmedDepartures.has(event)) return;
      if (!window.confirm(message)) event.preventDefault();
      else confirmedDepartures.add(event);
    };
    const navigation = window.navigation;
    navigation?.addEventListener("navigate", traverseHistory);
    window.addEventListener("beforeunload", beforeUnload);
    document.addEventListener("click", followLink, true);
    return () => {
      navigation?.removeEventListener("navigate", traverseHistory);
      window.removeEventListener("beforeunload", beforeUnload);
      document.removeEventListener("click", followLink, true);
    };
  }, [dirty, message]);
}
