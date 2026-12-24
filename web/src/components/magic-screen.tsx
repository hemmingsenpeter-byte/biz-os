"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { ArrowRight, MailCheck } from "lucide-react";
import { api, ApiError, errorMessage, type User } from "@/lib/api";
import { ErrorNotice, Mark } from "./ui";

// The link signs in only when the button is pressed: mail scanners open links too, and it
// works once.
export function MagicScreen() {
  const token = useSearchParams().get("token");
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(
    token ? "" : "This sign-in link is incomplete. Ask for a new one.",
  );
  async function signIn() {
    if (!token || busy) return;
    setBusy(true);
    setError("");
    try {
      await api<User>("/auth/magic/verify", {
        method: "POST",
        body: JSON.stringify({ token }),
      });
      router.replace("/approvals");
    } catch (err) {
      setError(
        err instanceof ApiError && err.status === 401
          ? "This link has expired or was already used. Ask for a new one."
          : errorMessage(err),
      );
      setBusy(false);
    }
  }
  return (
    <main id="main-content" className="auth-main auth-single">
      <div className="auth-mobile-brand">
        <Mark />
        <strong>BIZ OS</strong>
      </div>
      <div className="auth-form-wrap">
        <span className="auth-form-icon">
          <MailCheck size={27} />
        </span>
        <h1>Sign in to your workspace</h1>
        <p className="auth-description">
          This link came from your email. It works once.
        </p>
        {error && <ErrorNotice>{error}</ErrorNotice>}
        <button
          className="button button-primary full-width auth-submit"
          disabled={!token || busy}
          onClick={() => void signIn()}
        >
          {busy ? "Signing in…" : "Sign in"}
          {!busy && <ArrowRight size={17} />}
        </button>
        <p className="auth-help">
          <Link href="/auth/login">Back to sign in</Link>
        </p>
      </div>
    </main>
  );
}
