"use client";

import { useEffect } from "react";

/**
 * Registers the app-shell service worker when the browser supports it.
 * Unsupported browsers and registration errors are safe no-ops.
 */
export function ServiceWorkerRegistrar() {
  useEffect(() => {
    if (typeof navigator === "undefined" || !("serviceWorker" in navigator)) {
      return;
    }
    const serviceWorker = navigator.serviceWorker;
    if (!serviceWorker || typeof serviceWorker.register !== "function") return;
    let cancelled = false;

    const register = async () => {
      try {
        const registration = await serviceWorker.register("/sw.js", {
          scope: "/",
        });
        if (cancelled || !registration || !("addEventListener" in registration)) {
          return;
        }
        registration.addEventListener("updatefound", () => {
          const installing = registration.installing;
          if (!installing) return;
          installing.addEventListener("statechange", () => {
            if (installing.state === "installed" && navigator.serviceWorker.controller) {
              installing.postMessage({ type: "SKIP_WAITING" });
            }
          });
        });
      } catch {
        // Service worker registration is progressive enhancement only.
      }
    };

    if (typeof document !== "undefined" && document.readyState === "complete") {
      void register();
    } else if (typeof window !== "undefined") {
      window.addEventListener("load", register, { once: true });
    }

    return () => {
      cancelled = true;
      if (typeof window !== "undefined") {
        window.removeEventListener("load", register);
      }
    };
  }, []);

  return null;
}
