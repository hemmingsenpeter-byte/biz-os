"use client";

import Link from "next/link";
import { ChevronRight, RefreshCw } from "lucide-react";
import { useState } from "react";
import { dateTime, readable, type Task } from "@/lib/api";
import { ago, stateReason } from "@/lib/present";
import { useData } from "@/lib/use-data";
import {
  Empty,
  ErrorNotice,
  Loading,
  PageHeading,
  StateBadge,
} from "@/components/ui";

const VIEWS = [
  { key: "needs", label: "Needs you", has: ["needs_owner"] },
  { key: "active", label: "In progress", has: ["waiting", "working"] },
  { key: "finished", label: "Finished", has: ["done", "closed"] },
] as const;
type View = (typeof VIEWS)[number]["key"];

const EMPTY: Record<View, { title: string; text: string }> = {
  needs: {
    title: "Nothing needs you",
    text: "Work a role can't finish, or hands to you, appears here.",
  },
  active: {
    title: "Nothing in progress",
    text: "Tasks appear here while your roles are working on them.",
  },
  finished: {
    title: "Nothing finished yet",
    text: "Completed and closed tasks are kept here.",
  },
};

export default function TasksPage() {
  const { data, error, loading, reload } = useData<Task[]>("/tasks", {
    every: 30000,
  });
  const [picked, setPicked] = useState<View | null>(null);
  const inView = (view: (typeof VIEWS)[number]) =>
    data?.filter((task) =>
      (view.has as readonly string[]).includes(task.state),
    ) ?? [];
  // Until the owner picks one, open on the first view that has something in it.
  const view =
    picked ?? VIEWS.find((item) => inView(item).length > 0)?.key ?? "needs";
  const tasks = inView(VIEWS.find((item) => item.key === view) ?? VIEWS[0]);
  return (
    <>
      <PageHeading
        title="Tasks"
        action={
          <button
            className="button button-secondary"
            disabled={loading}
            onClick={() => void reload()}
          >
            <RefreshCw size={15} className={loading ? "spin" : ""} />
            <span className="refresh-text">Refresh</span>
          </button>
        }
      >
        Everything your roles have worked on, and what they need from you.
      </PageHeading>
      {error && <ErrorNotice retry={() => void reload()}>{error}</ErrorNotice>}
      <div className="view-switch" role="group" aria-label="Show tasks">
        {VIEWS.map((item) => (
          <button
            key={item.key}
            className={view === item.key ? "active" : ""}
            aria-pressed={view === item.key}
            onClick={() => setPicked(item.key)}
          >
            {item.label}
            <span className="view-count">
              {data ? inView(item).length : "–"}
            </span>
          </button>
        ))}
      </div>
      <section className="panel" aria-label="Task list">
        {loading && !data ? (
          <Loading label="Loading tasks…" />
        ) : tasks.length ? (
          <ul className="work-list">
            {tasks.map((task) => (
              <li key={task.id}>
                <Link className="work-row" href={`/tasks/${task.id}`}>
                  <span className="work-main">
                    <span className="work-title">{task.title}</span>
                    {view === "needs" && (
                      <span className="work-preview">{stateReason(task)}</span>
                    )}
                    <span className="work-meta">
                      {task.assignee && <span>{readable(task.assignee)}</span>}
                      {task.created_at && (
                        <time
                          dateTime={task.created_at}
                          title={dateTime(task.created_at)}
                        >
                          {ago(task.created_at)}
                        </time>
                      )}
                      {task.due_at && <span>Due {dateTime(task.due_at)}</span>}
                    </span>
                  </span>
                  {view !== "needs" && <StateBadge state={task.state} />}
                  <ChevronRight
                    size={19}
                    className="work-go"
                    aria-hidden="true"
                  />
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          !error && <Empty title={EMPTY[view].title}>{EMPTY[view].text}</Empty>
        )}
      </section>
    </>
  );
}
