"use client";

import Link from "next/link";
import { use, useState } from "react";
import {
  AlertCircle,
  ArrowLeft,
  CheckCheck,
  Clock3,
  RefreshCw,
} from "lucide-react";
import {
  api,
  dateTime,
  errorMessage,
  readable,
  shadowLabel,
  verdictLabel,
  type Activity,
  type Alert,
  type Approval,
  type Shadow,
  type Task,
} from "@/lib/api";
import { eventLabel, handover, requestTitle, stateReason } from "@/lib/present";
import { useData } from "@/lib/use-data";
import {
  DetailLink,
  Empty,
  ErrorNotice,
  Loading,
  PageHeading,
  StateBadge,
} from "@/components/ui";
import { MessagesPanel } from "@/components/messages";
import { SourcePanel } from "@/components/source";
import { useOverview, useUser } from "@/components/workspace";

function ShadowDetail({ shadow }: { shadow: Shadow }) {
  return (
    <div className="shadow-evidence">
      <p>
        Shadow mode held back <code>{shadow.tool}</code>
        {shadow.effects.length > 0 && <> ({shadow.effects.join(", ")})</>}.
      </p>
      <p>
        <strong>{verdictLabel(shadow.policy)}</strong>
        {shadow.policy?.reason && (
          <span className="preserve-text">: {shadow.policy.reason}</span>
        )}
      </p>
      {shadow.staged_op_id && (
        <DetailLink
          href={`/approvals/${encodeURIComponent(shadow.staged_op_id)}`}
        >
          Approved request, shadowed
        </DetailLink>
      )}
    </div>
  );
}

function CloseTask({
  task,
  onClosed,
}: {
  task: Task;
  onClosed: () => Promise<void>;
}) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function close() {
    if (!reason.trim()) {
      setError("Say in one line how this was dealt with.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      await api<Task>(`/tasks/${encodeURIComponent(task.id)}/close`, {
        method: "POST",
        body: JSON.stringify({ reason: reason.trim() }),
      });
      await onClosed();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="panel">
      <div className="panel-heading">
        <div>
          <h2>Dealt with it?</h2>
          <p>
            Close the task to take it off your list. Nothing is sent, and it
            isn&apos;t counted as finished by a role.
          </p>
        </div>
      </div>
      <form
        className="panel-padding"
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          void close();
        }}
      >
        <label className="field-label" htmlFor="close-reason">
          What happened, in one line
        </label>
        <input
          id="close-reason"
          value={reason}
          maxLength={500}
          disabled={busy}
          placeholder="Rang them and booked a visit"
          onChange={(event) => {
            setReason(event.target.value);
            setError("");
          }}
        />
        {error && <ErrorNotice>{error}</ErrorNotice>}
        <button
          className="button button-secondary full-width"
          type="submit"
          disabled={busy}
        >
          {busy ? "Closing…" : "Close task"}
        </button>
      </form>
    </section>
  );
}

export default function TaskPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = use(params);
  const task = useData<Task>(`/tasks/${encodeURIComponent(id)}`);
  const activity = useData<Activity[]>(
    `/tasks/${encodeURIComponent(id)}/activity`,
  );
  const approvals = useData<Approval[]>("/approvals");
  const failed = task.data?.run_status === "failed";
  const alerts = useData<Alert[]>(failed ? "/health/alerts" : null);
  const user = useUser();
  const status = useOverview();
  const taskId = task.data?.id;
  const problem = alerts.data?.find((item) => item.task_id === taskId);
  const linked =
    approvals.data?.filter((item) => taskId && item.task_id === taskId) ?? [];
  return (
    <>
      <Link className="back-link" href="/tasks">
        <ArrowLeft size={16} />
        Tasks
      </Link>
      {task.loading && !task.data ? (
        <Loading label="Loading task…" />
      ) : task.error && !task.data ? (
        <ErrorNotice retry={() => void task.reload()}>{task.error}</ErrorNotice>
      ) : (
        task.data && (
          <>
            <PageHeading
              title={task.data.title}
              action={<StateBadge state={task.data.state} />}
            >
              {stateReason(task.data)}
            </PageHeading>
            {task.error && (
              <ErrorNotice retry={() => void task.reload()}>
                {task.error}
              </ErrorNotice>
            )}
            {problem && (
              <div className="notice notice-error">
                <AlertCircle size={18} />
                <div>
                  <strong>What went wrong</strong>
                  <p className="preserve-text">{problem.message}</p>
                </div>
              </div>
            )}
            <div className="detail-grid">
              <div className="detail-main">
                <SourcePanel taskId={task.data.id} />
                <MessagesPanel
                  taskId={task.data.id}
                  state={task.data.state}
                  runStatus={task.data.run_status}
                />
                <section className="panel">
                  <div className="panel-heading">
                    <div>
                      <h2>
                        <Clock3 size={18} aria-hidden="true" />
                        What happened
                      </h2>
                      <p>
                        Recorded events for this task and the job it belongs to.
                      </p>
                    </div>
                    <button
                      className="icon-button"
                      aria-label="Refresh activity"
                      onClick={() => {
                        void task.reload();
                        void activity.reload();
                        void approvals.reload();
                      }}
                    >
                      <RefreshCw size={17} />
                    </button>
                  </div>
                  {activity.error ? (
                    <div className="panel-padding">
                      <ErrorNotice retry={() => void activity.reload()}>
                        {activity.error}
                      </ErrorNotice>
                    </div>
                  ) : activity.loading && !activity.data ? (
                    <Loading label="Loading activity…" />
                  ) : activity.data?.length ? (
                    <ol className="timeline">
                      {activity.data.map((event) => (
                        <li key={event.id}>
                          <span className="timeline-icon">
                            <CheckCheck size={16} />
                          </span>
                          <div>
                            <div className="timeline-title">
                              <h3>
                                {event.shadow && event.task_id === taskId
                                  ? shadowLabel(event.shadow)
                                  : eventLabel(event.kind)}
                              </h3>
                              <time dateTime={event.at}>
                                {dateTime(event.at)}
                              </time>
                            </div>
                            {event.subject && (
                              <p className="preserve-text">{event.subject}</p>
                            )}
                            {event.reason && (
                              <p className="preserve-text">
                                {handover(event.reason)}
                              </p>
                            )}
                            {event.shadow && (
                              <ShadowDetail shadow={event.shadow} />
                            )}
                            {event.ref && (
                              <details className="event-ref">
                                <summary>Reference</summary>
                                <code>{event.ref}</code>
                              </details>
                            )}
                            {!event.task_id && (
                              <span className="event-scope">
                                Shared job evidence
                              </span>
                            )}
                          </div>
                        </li>
                      ))}
                    </ol>
                  ) : (
                    <Empty title="Nothing recorded yet">
                      {linked.length
                        ? "It starts moving once you decide the request."
                        : "Events appear here as the work progresses."}
                    </Empty>
                  )}
                </section>
              </div>
              <aside className="detail-sidebar">
                {approvals.error ? (
                  <ErrorNotice retry={() => void approvals.reload()}>
                    {approvals.error}
                  </ErrorNotice>
                ) : (
                  linked.length > 0 && (
                    <section className="panel">
                      <div className="panel-heading">
                        <h2>Waiting for your decision</h2>
                      </div>
                      <div className="linked-items">
                        {linked.map((item) => (
                          <DetailLink
                            key={item.id}
                            href={`/approvals/${item.id}`}
                          >
                            {requestTitle(item)}
                          </DetailLink>
                        ))}
                      </div>
                    </section>
                  )
                )}
                {task.data.state === "needs_owner" &&
                  user?.role === "owner" && (
                    <CloseTask
                      task={task.data}
                      onClosed={async () => {
                        status.refresh();
                        await Promise.all([task.reload(), activity.reload()]);
                      }}
                    />
                  )}
                <section className="panel">
                  <div className="panel-heading">
                    <h2>Details</h2>
                  </div>
                  <dl className="meta-list">
                    <div>
                      <dt>Type of work</dt>
                      <dd>{readable(task.data.kind)}</dd>
                    </div>
                    <div>
                      <dt>Role</dt>
                      <dd>
                        {task.data.assignee
                          ? readable(task.data.assignee)
                          : "Nobody yet"}
                      </dd>
                    </div>
                    <div>
                      <dt>Started</dt>
                      <dd>{dateTime(task.data.created_at)}</dd>
                    </div>
                    {task.data.due_at && (
                      <div>
                        <dt>Due</dt>
                        <dd>{dateTime(task.data.due_at)}</dd>
                      </div>
                    )}
                    {task.data.goal_key && (
                      <div>
                        <dt>Goal</dt>
                        <dd>{readable(task.data.goal_key)}</dd>
                      </div>
                    )}
                    <div>
                      <dt>Task ID</dt>
                      <dd>
                        <code>{task.data.id}</code>
                      </dd>
                    </div>
                  </dl>
                </section>
              </aside>
            </div>
          </>
        )
      )}
    </>
  );
}
