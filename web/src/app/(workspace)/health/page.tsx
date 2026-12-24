"use client";

import Link from "next/link";
import { useState } from "react";
import { ArrowRight, Check, HeartPulse, RefreshCw } from "lucide-react";
import {
  api,
  dateTime,
  errorMessage,
  person,
  type Alert,
  type Overview,
} from "@/lib/api";
import { ago, describeAlert } from "@/lib/present";
import { useData } from "@/lib/use-data";
import { Empty, ErrorNotice, Loading, PageHeading } from "@/components/ui";
import { useOverview, useUser } from "@/components/workspace";

function workerLine(overview: Overview | null) {
  if (!overview) return { tone: "unknown", title: "Checking…", text: "" };
  const seen = overview.last_heartbeat
    ? `They last checked in ${ago(overview.last_heartbeat)}.`
    : "";
  if (overview.paused)
    return {
      tone: "unknown",
      title: "Everything is paused",
      text: "Your roles are not starting any work.",
    };
  if (overview.worker === "late")
    return {
      tone: "bad",
      title: "Your roles are not running",
      text: `${seen} Check that the computer it runs on is switched on and connected, then restart the worker.`,
    };
  if (overview.worker === "unknown")
    return {
      tone: "unknown",
      title: "Your roles have not started yet",
      text: "They check in for the first time shortly after the worker starts.",
    };
  return { tone: "good", title: "Your roles are running", text: seen };
}

export default function HealthPage() {
  const user = useUser();
  const { overview, refresh } = useOverview();
  const open = useData<Alert[]>("/health/alerts", { every: 30000 });
  const cleared = useData<Alert[]>("/health/alerts?cleared=true");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const worker = workerLine(overview);
  async function clear(alert: Alert) {
    setBusy(alert.id);
    setError("");
    try {
      await api(`/health/alerts/${encodeURIComponent(alert.id)}/clear`, {
        method: "POST",
      });
      refresh();
      await Promise.all([open.refresh(), cleared.refresh()]);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy("");
    }
  }
  return (
    <>
      <PageHeading
        title="Health"
        action={
          <button
            className="button button-secondary"
            disabled={open.loading}
            onClick={() => {
              refresh();
              void open.reload();
              void cleared.reload();
            }}
          >
            <RefreshCw size={15} className={open.loading ? "spin" : ""} />
            <span className="refresh-text">Refresh</span>
          </button>
        }
      >
        Whether everything is working, and anything that went wrong.
      </PageHeading>
      <section
        className={`health-card is-${worker.tone}`}
        aria-label="Worker status"
      >
        <HeartPulse size={24} aria-hidden="true" />
        <div>
          <h2>{worker.title}</h2>
          {worker.text && <p>{worker.text}</p>}
        </div>
      </section>
      {(error || open.error) && (
        <ErrorNotice retry={() => void open.reload()}>
          {error || open.error}
        </ErrorNotice>
      )}
      <section className="panel" aria-label="Open problems">
        <div className="panel-heading">
          <h2>
            To look at
            {open.data && open.data.length > 0 && (
              <span className="count-pill">{open.data.length}</span>
            )}
          </h2>
        </div>
        {open.loading && !open.data ? (
          <Loading label="Loading…" />
        ) : open.data?.length ? (
          <ul className="alert-list">
            {open.data.map((alert) => {
              const { title, hint } = describeAlert(alert);
              return (
                <li key={alert.id}>
                  <div className="alert-text">
                    <h3>{title}</h3>
                    {hint && <p>{hint}</p>}
                    <details>
                      <summary>
                        <time dateTime={alert.at} title={dateTime(alert.at)}>
                          {ago(alert.at)}
                        </time>
                        , technical details
                      </summary>
                      <p className="preserve-text">{alert.message}</p>
                    </details>
                  </div>
                  <div className="alert-actions">
                    {alert.task_id && (
                      <Link
                        className="button button-primary"
                        href={`/tasks/${alert.task_id}`}
                      >
                        Open task
                        <ArrowRight size={16} />
                      </Link>
                    )}
                    {user?.role === "owner" && (
                      <button
                        className="button button-secondary"
                        aria-label={`Clear: ${title}`}
                        disabled={busy === alert.id}
                        onClick={() => void clear(alert)}
                      >
                        <Check size={16} />
                        {busy === alert.id ? "Clearing…" : "Clear"}
                      </button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        ) : (
          !open.error && (
            <Empty title="Nothing to look at">
              Failed work, missed email and budget warnings appear here.
            </Empty>
          )
        )}
      </section>
      {cleared.data && cleared.data.length > 0 && (
        <section className="panel panel-after" aria-label="Recently cleared">
          <div className="panel-heading">
            <h2>Recently cleared</h2>
          </div>
          <ul className="cleared-list">
            {cleared.data.map((alert) => (
              <li key={alert.id}>
                <span>{describeAlert(alert).title}</span>
                <span className="muted">
                  {alert.cleared_by === "system"
                    ? "Cleared itself"
                    : `Cleared by ${person(alert.cleared_by)}`}{" "}
                  {ago(alert.cleared_at ?? alert.at)}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
