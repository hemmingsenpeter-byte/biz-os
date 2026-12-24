"use client";

import Link from "next/link";
import { ChevronRight, RefreshCw } from "lucide-react";
import { useData } from "@/lib/use-data";
import { dateTime, readable, type Approval } from "@/lib/api";
import { ago, preview, recipient, requestTitle } from "@/lib/present";
import {
  Badge,
  Empty,
  ErrorNotice,
  Loading,
  PageHeading,
} from "@/components/ui";

function RequestRow({ item }: { item: Approval }) {
  const to = recipient(item.inputs);
  const text = preview(item);
  return (
    <li>
      <Link className="work-row" href={`/approvals/${item.id}`}>
        <span className="work-main">
          <span className="work-title">
            {requestTitle(item)}
            {to && <span className="work-to"> to {to}</span>}
          </span>
          {text && <span className="work-preview">{text}</span>}
          <span className="work-meta">
            {item.task_title && <span>{item.task_title}</span>}
            <span>{readable(item.actor)}</span>
            <time dateTime={item.created_at} title={dateTime(item.created_at)}>
              {ago(item.created_at)}
            </time>
            {item.version > 1 && <span>Edited, version {item.version}</span>}
          </span>
        </span>
        {item.status !== "pending" && <Badge status={item.status} />}
        <ChevronRight size={19} className="work-go" aria-hidden="true" />
      </Link>
    </li>
  );
}

export default function ApprovalsPage() {
  const { data, loading, error, reload } = useData<Approval[]>("/approvals", {
    every: 20000,
  });
  const waiting = data?.filter((item) => item.status === "pending") ?? [];
  const approved = data?.filter((item) => item.status !== "pending") ?? [];
  const oldest = waiting[0]?.created_at ?? null;
  return (
    <>
      <PageHeading
        title="Approvals"
        action={
          <button
            className="button button-secondary"
            onClick={() => void reload()}
            disabled={loading}
          >
            <RefreshCw size={15} className={loading ? "spin" : ""} />
            <span className="refresh-text">Refresh</span>
          </button>
        }
      >
        {!data
          ? "Work your roles have prepared for you to check."
          : waiting.length
            ? `${waiting.length} ${waiting.length === 1 ? "request is" : "requests are"} waiting for you. The oldest came in ${ago(oldest)}.`
            : "Nothing is waiting for you."}
      </PageHeading>
      {error && <ErrorNotice retry={() => void reload()}>{error}</ErrorNotice>}
      <section className="panel" aria-label="Waiting for your decision">
        {loading && !data ? (
          <Loading label="Loading approval requests…" />
        ) : waiting.length ? (
          <ul className="work-list">
            {waiting.map((item) => (
              <RequestRow key={item.id} item={item} />
            ))}
          </ul>
        ) : (
          !error && (
            <Empty title="You're all caught up">
              New requests appear here on their own when a role needs your
              decision.
            </Empty>
          )
        )}
      </section>
      {approved.length > 0 && (
        <section className="panel panel-after" aria-label="Approved, finishing">
          <div className="panel-heading">
            <div>
              <h2>Approved, finishing</h2>
              <p>You have decided these. The role is carrying them out.</p>
            </div>
          </div>
          <ul className="work-list">
            {approved.map((item) => (
              <RequestRow key={item.id} item={item} />
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
