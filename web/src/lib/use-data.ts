"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { api, ApiError, errorMessage } from "./api";

export const signInPath = (from: string) =>
  `/auth/login?next=${encodeURIComponent(from)}`;

// Loads `path` (nothing while it is null). With `every`, the data also refreshes itself
// that often while the page is visible, and when the owner comes back to it.
export function useData<T>(
  path: string | null,
  { every = 0 }: { every?: number } = {},
) {
  const router = useRouter();
  const pathname = usePathname();
  const [result, setResult] = useState<{ path: string; value: T } | null>(null);
  const current = useRef<AbortController | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const load = useCallback(
    async (quiet: boolean) => {
      if (path === null) return;
      current.current?.abort();
      const controller = new AbortController();
      current.current = controller;
      if (!quiet) {
        setLoading(true);
        setError("");
      }
      try {
        const value = await api<T>(path, { signal: controller.signal });
        if (controller.signal.aborted) return;
        setResult({ path, value });
        setError("");
        return value;
      } catch (err) {
        if (controller.signal.aborted) return;
        if (err instanceof ApiError && err.status === 401)
          router.replace(signInPath(pathname));
        // A failed background refresh keeps what is on screen; the next one retries.
        else if (!quiet) setError(errorMessage(err));
      } finally {
        if (!controller.signal.aborted) setLoading(false);
      }
    },
    [path, pathname, router],
  );
  const reload = useCallback(() => load(false), [load]);
  const refresh = useCallback(() => load(true), [load]);
  useEffect(() => {
    // Fetching is an external synchronization; reload also serves explicit user refreshes.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load(false);
    return () => current.current?.abort();
  }, [load]);
  useEffect(() => {
    if (!every || path === null) return;
    const tick = () => {
      if (document.visibilityState === "visible") void load(true);
    };
    const timer = window.setInterval(tick, every);
    document.addEventListener("visibilitychange", tick);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", tick);
    };
  }, [every, load, path]);
  return {
    data: result?.path === path ? result.value : null,
    loading: path !== null && loading,
    error,
    reload, // shows that it is loading, and any error
    refresh, // quietly, keeping what is on screen
  };
}
