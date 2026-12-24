"use client";

import { use, useEffect, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  FileText,
  Pencil,
  RefreshCw,
  ShieldCheck,
  X,
} from "lucide-react";
import {
  api,
  ApiError,
  dateTime,
  errorMessage,
  isPausedError,
  person,
  readable,
  SEVERITIES,
  type Approval,
  type Severity,
} from "@/lib/api";
import {
  fieldLabel,
  fields,
  fieldValue,
  isTechnical,
  recipient,
  requestTitle,
  whyAsked,
} from "@/lib/present";
import { signInPath, useData } from "@/lib/use-data";
import { SourcePanel } from "@/components/source";
import {
  Badge,
  DetailLink,
  ErrorNotice,
  Loading,
  PageHeading,
} from "@/components/ui";
import { useControl, useOverview, useUser } from "@/components/workspace";

type Edit = {
  version: number;
  inputs: Record<string, unknown>;
  reason: string;
  severity: Severity;
};

// What the ids in the request stand for, read from our own records.
function Details({ details }: { details: Record<string, string> }) {
  const entries = Object.entries(details);
  if (!entries.length) return null;
  return (
    <dl className="input-list">
      {entries.map(([label, value]) => (
        <div key={label} className="input-field">
          <dt>{label}</dt>
          <dd className="message-text">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function InputFields({ entries }: { entries: [string, unknown][] }) {
  return (
    <dl className="input-list">
      {entries.map(([key, value]) => (
        <div key={key} className={`input-field field-${key}`}>
          <dt>{fieldLabel(key)}</dt>
          <dd className="message-text">{fieldValue(key, value)}</dd>
        </div>
      ))}
    </dl>
  );
}

// Every stored value under its own name, exactly as the tool receives it.
function RawFields({ request }: { request: Approval }) {
  const [open, setOpen] = useState(false);
  return (
    <details
      className="technical-details"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>Technical details</summary>
      {open && <RawList request={request} />}
    </details>
  );
}

function RawList({ request }: { request: Approval }) {
  return (
    <dl className="raw-list">
      <div>
        <dt>Tool</dt>
        <dd>
          <code>{request.tool}</code>
        </dd>
      </div>
      {Object.entries(request.inputs).map(([key, value]) => (
        <div key={key}>
          <dt>
            <code>{key}</code>
          </dt>
          <dd>
            <pre>
              {typeof value === "string"
                ? value
                : JSON.stringify(value, null, 2)}
            </pre>
          </dd>
        </div>
      ))}
    </dl>
  );
}

// One line for a short value (it stays a single-line field); long text gets room.
function rowsFor(text: string) {
  const lines = text
    .split("\n")
    .reduce((sum, line) => sum + Math.max(1, Math.ceil(line.length / 60)), 0);
  return lines > 1 ? Math.min(16, lines + 2) : 1;
}

function EditForm({
  request,
  busy,
  conflict,
  onReload,
  onReviewed,
  onSave,
  onCancel,
}: {
  request: Approval;
  busy: boolean;
  conflict: "reload" | "review" | null;
  onReload: () => void;
  onReviewed: () => void;
  onSave: (edit: Edit) => void;
  onCancel: () => void;
}) {
  const [baseline, setBaseline] = useState(request);
  const initialEntries = fields(baseline.inputs);
  const editable = (key: string, value: unknown) =>
    typeof value === "string" && !request.fixed.includes(key);
  const [draft, setDraft] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      initialEntries.filter((entry): entry is [string, string] =>
        editable(...entry),
      ),
    ),
  );
  // Ids are sent back untouched: retyping one would point the action at something else.
  const entries = fields({ ...baseline.inputs, ...draft }).map(
    ([key, value]): [string, unknown] => [
      key,
      typeof baseline.inputs[key] === "string" ? baseline.inputs[key] : value,
    ],
  );
  const [reason, setReason] = useState("");
  const [severity, setSeverity] = useState<Severity | "">("");
  const [problem, setProblem] = useState("");
  const changed = Object.entries(draft).some(
    ([key, value]) => value !== baseline.inputs[key],
  );
  const maySave = request.status === "pending" && !conflict;
  function reviewLatest() {
    const changes = Object.fromEntries(
      Object.entries(draft).filter(
        ([key, value]) => value !== baseline.inputs[key],
      ),
    );
    const latestText = Object.fromEntries(
      Object.entries(request.inputs).filter(
        (entry): entry is [string, string] =>
          editable(...entry) && !isTechnical(entry[0]),
      ),
    );
    setDraft({ ...latestText, ...changes });
    setBaseline(request);
    setProblem("");
    onReviewed();
  }
  function submit() {
    if (!maySave) return;
    if (!changed) setProblem("Change at least one value before saving.");
    else if (!reason.trim()) setProblem("Say in one line why you changed it.");
    else if (!severity) setProblem("Choose what kind of change this was.");
    else {
      setProblem("");
      // Everything is sent back; only the text values the owner typed differ.
      onSave({
        version: baseline.version,
        inputs: { ...baseline.inputs, ...draft },
        reason: reason.trim(),
        severity,
      });
    }
  }
  return (
    <form
      className="edit-form"
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      <div className="input-list">
        {entries.map(([key, value]) => {
          const original = editable(key, value) ? String(value) : null;
          return (
            <div key={key} className="input-field">
              {original === null ? (
                <span className="input-label">{fieldLabel(key)}</span>
              ) : (
                <label className="input-label" htmlFor={`edit-${key}`}>
                  {fieldLabel(key)}
                </label>
              )}
              {!Object.hasOwn(baseline.inputs, key) && (
                <p className="field-hint">
                  The latest version omitted this field. Saving will include
                  your visible value.
                </p>
              )}
              {original === null ? (
                <>
                  <div className="input-value">
                    <span className="message-text">
                      {fieldValue(key, value)}
                    </span>
                  </div>
                  <p className="field-hint">
                    This value can&apos;t be changed here. It is kept as it is.
                  </p>
                </>
              ) : rowsFor(original) > 1 ? (
                <textarea
                  id={`edit-${key}`}
                  rows={rowsFor(original)}
                  value={draft[key]}
                  disabled={busy}
                  onChange={(event) => {
                    setDraft({ ...draft, [key]: event.target.value });
                    setProblem("");
                  }}
                />
              ) : (
                <input
                  id={`edit-${key}`}
                  value={draft[key]}
                  disabled={busy}
                  onChange={(event) => {
                    setDraft({ ...draft, [key]: event.target.value });
                    setProblem("");
                  }}
                />
              )}
            </div>
          );
        })}
      </div>
      <div className="edit-why">
        {conflict === "reload" && (
          <div className="notice notice-error">
            <div>
              <p>
                Your unsaved changes, reason and change type are kept. Load the
                current proposal before saving again.
              </p>
              <button
                type="button"
                className="button button-secondary"
                disabled={busy}
                onClick={onReload}
              >
                Load latest version
              </button>
            </div>
          </div>
        )}
        {conflict === "review" && (
          <section
            className="conflict-review"
            aria-label="Latest saved proposal"
          >
            <h3>Latest saved version {request.version}</h3>
            <p>
              Review these current values. Only fields you changed will be
              carried forward; other fields will use this latest version.
            </p>
            <InputFields entries={fields(request.inputs)} />
            {request.status === "pending" ? (
              <button
                type="button"
                className="button button-secondary"
                disabled={busy}
                onClick={reviewLatest}
              >
                Use latest version and keep my changes
              </button>
            ) : (
              <p>
                This proposal is no longer pending. Your unsaved changes remain
                above for reference; you can copy them or cancel.
              </p>
            )}
          </section>
        )}
        <h3>Why did you change it?</h3>
        <p>A short reason records why the proposal needed changing.</p>
        <label className="field-label" htmlFor="edit-reason">
          Reason, in one line
        </label>
        <input
          id="edit-reason"
          value={reason}
          maxLength={300}
          disabled={busy}
          placeholder="What was wrong with the draft?"
          onChange={(event) => {
            setReason(event.target.value);
            setProblem("");
          }}
        />
        <fieldset className="severity-choice" disabled={busy}>
          <legend className="field-label">What kind of change was it?</legend>
          {SEVERITIES.map((option) => (
            <label key={option.value} className="severity-option">
              <input
                type="radio"
                name="severity"
                value={option.value}
                checked={severity === option.value}
                onChange={() => {
                  setSeverity(option.value);
                  setProblem("");
                }}
              />
              <span>
                <strong>{option.label}</strong>
                <small>{option.hint}</small>
              </span>
            </label>
          ))}
        </fieldset>
        {problem && <ErrorNotice>{problem}</ErrorNotice>}
        <div className="edit-actions">
          <button
            className="button button-quiet"
            type="button"
            disabled={busy}
            onClick={onCancel}
          >
            Cancel
          </button>
          <button
            className="button button-primary"
            type="submit"
            disabled={busy || !maySave}
          >
            <Check size={16} />
            {busy ? "Saving…" : `Save as version ${baseline.version + 1}`}
          </button>
        </div>
        <p className="field-hint">
          Saving does not approve anything. You review the new version, then
          approve it.
        </p>
      </div>
    </form>
  );
}

export default function ApprovalPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = use(params);
  const {
    data: request,
    loading,
    error,
    reload,
    refresh,
  } = useData<Approval>(`/approvals/${encodeURIComponent(id)}`);
  const user = useUser();
  const status = useOverview();
  const pathname = usePathname();
  const control = useControl();
  const paused = Boolean(control.state?.paused);
  const [editing, setEditing] = useState(false);
  const [editConflict, setEditConflict] = useState<"reload" | "review" | null>(
    null,
  );
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [decisionError, setDecisionError] = useState("");
  const [notice, setNotice] = useState("");
  const [rejecting, setRejecting] = useState(false);
  const [reason, setReason] = useState("");
  async function decide(action: "approve" | "reject") {
    if (!request || busy) return;
    setBusy(true);
    setDecisionError("");
    setNotice("");
    try {
      await api<Approval>(`/approvals/${encodeURIComponent(id)}/${action}`, {
        method: "POST",
        body: JSON.stringify(
          action === "approve" ? { version: request.version } : { reason },
        ),
      });
      setRejecting(false);
      setNotice(
        action === "approve"
          ? "Approved. The role is carrying it out now."
          : "Rejected. Nothing was sent, and the task stays open for you.",
      );
      status.refresh();
      await reload();
    } catch (err) {
      if (isPausedError(err)) {
        setDecisionError(
          "Everything is paused, so this was not approved. Resume first, then approve.",
        );
        control.refresh();
      } else if (err instanceof ApiError && err.status === 409) {
        setDecisionError(
          "This request changed while you were reviewing it. The latest version is shown below. Review it before deciding again.",
        );
        setRejecting(false);
        await reload();
      } else if (err instanceof ApiError && err.status === 401)
        router.replace(signInPath(pathname));
      else setDecisionError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }
  async function saveEdit(edit: Edit) {
    if (!request || busy) return;
    setBusy(true);
    setDecisionError("");
    setNotice("");
    try {
      const saved = await api<Approval>(
        `/approvals/${encodeURIComponent(id)}/edit`,
        { method: "POST", body: JSON.stringify(edit) },
      );
      setEditing(false);
      setEditConflict(null);
      setNotice(
        `Your changes are saved as version ${saved.version}. Nothing has been approved yet: review this version, then approve it.`,
      );
      await reload();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setDecisionError(
          "This proposal changed while you were editing it. Your unsaved changes are kept. Load and review the latest version before saving again.",
        );
        setEditConflict("reload");
      } else if (err instanceof ApiError && err.status === 401)
        router.replace(signInPath(pathname));
      else setDecisionError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }
  // Once approved, follow it through to done. A pending request never changes by itself
  // under the owner's finger: it only reloads when they ask, or when a decision is refused.
  const finishing = request?.status === "approved";
  useEffect(() => {
    if (!finishing) return;
    const timer = window.setInterval(() => void refresh(), 3000);
    return () => window.clearInterval(timer);
  }, [finishing, refresh]);
  const decided = Boolean(request) && request?.status !== "pending";
  const queue = useData<Approval[]>(decided ? "/approvals" : null);
  const next = queue.data?.find(
    (item) => item.status === "pending" && item.id !== request?.id,
  );
  const to = request ? recipient(request.inputs) : null;
  const shown = request ? fields(request.inputs) : [];
  const mayDecide = user?.role === "owner" || user?.email === request?.approver;
  async function loadLatestForEdit() {
    setBusy(true);
    const latest = await reload();
    if (latest) setEditConflict("review");
    setBusy(false);
  }
  return (
    <>
      <Link className="back-link" href="/approvals">
        <ArrowLeft size={16} />
        Approvals
      </Link>
      {loading && !request ? (
        <Loading label="Loading request details…" />
      ) : error && !request ? (
        <ErrorNotice retry={() => void reload()}>{error}</ErrorNotice>
      ) : (
        request && (
          <>
            <PageHeading
              title={requestTitle(request)}
              action={<Badge status={request.status} />}
            >
              {to && <span className="heading-to">To {to}. </span>}
              {readable(request.actor)} prepared this on{" "}
              {dateTime(request.created_at)}.
            </PageHeading>
            {error && (
              <ErrorNotice retry={() => void reload()}>{error}</ErrorNotice>
            )}
            {decisionError && <ErrorNotice>{decisionError}</ErrorNotice>}
            {notice && (
              <div className="notice notice-success" role="status">
                <Check size={18} />
                <div>{notice}</div>
              </div>
            )}
            <div className="review-grid">
              <div className="review-main">
                <SourcePanel taskId={request.task_id} />
                <section className="panel">
                  <div className="panel-heading">
                    <div>
                      <h2>
                        <FileText size={18} aria-hidden="true" />
                        {editing ? "Edit proposal" : "What you're approving"}
                        {request.version > 1 && (
                          <span className="version-pill">
                            Version {request.version}
                          </span>
                        )}
                      </h2>
                      {editing && (
                        <p>
                          Change the text below. Your changes are saved as a new
                          version.
                        </p>
                      )}
                    </div>
                    <button
                      className="icon-button"
                      aria-label="Refresh request"
                      onClick={() => void reload()}
                      disabled={busy || loading || editing}
                    >
                      <RefreshCw size={17} />
                    </button>
                  </div>
                  <Details details={request.details} />
                  {editing ? (
                    <EditForm
                      key={request.id}
                      request={request}
                      busy={busy}
                      conflict={editConflict}
                      onReload={() => void loadLatestForEdit()}
                      onReviewed={() => {
                        setEditConflict(null);
                        setDecisionError("");
                      }}
                      onSave={(edit) => void saveEdit(edit)}
                      onCancel={() => {
                        setEditing(false);
                        setEditConflict(null);
                        setDecisionError("");
                      }}
                    />
                  ) : shown.length ? (
                    <InputFields entries={shown} />
                  ) : Object.keys(request.details).length ? null : (
                    <p className="review-question message-text">
                      {whyAsked(request.reason)}
                    </p>
                  )}
                  {!editing && <RawFields request={request} />}
                </section>
              </div>
              <section className="decision-card" aria-label="Your decision">
                {request.status === "pending" ? (
                  editing ? (
                    <p>Save or cancel your changes to decide.</p>
                  ) : !mayDecide ? (
                    <p className="permission-note">
                      Only the owner or named approver can decide this request.
                    </p>
                  ) : rejecting ? (
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        void decide("reject");
                      }}
                    >
                      <label className="field-label" htmlFor="reject-reason">
                        Reason for rejection <span>(optional)</span>
                      </label>
                      <textarea
                        id="reject-reason"
                        value={reason}
                        onChange={(e) => setReason(e.target.value)}
                        rows={3}
                        placeholder="What was wrong with it?"
                        disabled={busy}
                      />
                      <div className="decision-buttons">
                        <button
                          className="button button-danger"
                          type="submit"
                          disabled={busy}
                        >
                          {busy ? "Recording…" : "Confirm rejection"}
                        </button>
                        <button
                          className="button button-secondary"
                          type="button"
                          disabled={busy}
                          onClick={() => setRejecting(false)}
                        >
                          Cancel
                        </button>
                      </div>
                    </form>
                  ) : (
                    <>
                      <p className="decision-intro">
                        Nothing happens until you approve it.
                      </p>
                      {paused && (
                        <p className="paused-note" id="approve-paused">
                          Everything is paused, so nothing can be approved.
                          Resume first. You can still edit or reject this
                          request.
                        </p>
                      )}
                      <div className="decision-buttons">
                        <button
                          className="button button-primary is-blocked"
                          disabled={busy || loading || Boolean(error) || paused}
                          aria-describedby={
                            paused ? "approve-paused" : undefined
                          }
                          aria-label={`Approve version ${request.version}`}
                          onClick={() => void decide("approve")}
                        >
                          <Check size={18} />
                          {busy ? "Recording…" : "Approve"}
                        </button>
                        {shown.length > 0 && (
                          <button
                            className="button button-secondary"
                            aria-label="Edit proposal"
                            disabled={busy || loading || Boolean(error)}
                            onClick={() => {
                              setNotice("");
                              setDecisionError("");
                              setEditing(true);
                            }}
                          >
                            <Pencil size={16} />
                            Edit
                          </button>
                        )}
                        <button
                          className="button button-secondary"
                          aria-label="Reject request"
                          disabled={busy || loading || Boolean(error)}
                          onClick={() => setRejecting(true)}
                        >
                          <X size={17} />
                          Reject
                        </button>
                      </div>
                    </>
                  )
                ) : (
                  <>
                    <p className="decision-result">
                      {request.status === "approved"
                        ? "Approved. Waiting for the role to carry it out."
                        : request.status === "executed"
                          ? "Approved and carried out."
                          : request.status === "shadowed"
                            ? "Approved, but not carried out: shadow mode is on."
                            : `This request is ${request.status}.`}
                    </p>
                    <div className="decision-buttons">
                      {next ? (
                        <Link
                          className="button button-primary"
                          href={`/approvals/${next.id}`}
                        >
                          Next request
                          <ArrowRight size={17} />
                        </Link>
                      ) : (
                        <Link
                          className="button button-primary"
                          href="/approvals"
                        >
                          Back to approvals
                        </Link>
                      )}
                    </div>
                  </>
                )}
              </section>
              <section className="panel review-context">
                <div className="panel-heading">
                  <h2>About this request</h2>
                </div>
                <dl className="meta-list">
                  {request.task_title && (
                    <div>
                      <dt>Part of</dt>
                      <dd>
                        {request.task_id ? (
                          <DetailLink href={`/tasks/${request.task_id}`}>
                            {request.task_title}
                          </DetailLink>
                        ) : (
                          request.task_title
                        )}
                      </dd>
                    </div>
                  )}
                  {shown.length > 0 && (
                    <div>
                      <dt>Why you&apos;re asked</dt>
                      <dd className="preserve-text">
                        {whyAsked(request.reason)}
                      </dd>
                    </div>
                  )}
                  <div>
                    <dt>Who can decide</dt>
                    <dd>{readable(person(request.approver))}</dd>
                  </div>
                  {request.approved_by && (
                    <div>
                      <dt>Decided by</dt>
                      <dd>{readable(person(request.approved_by))}</dd>
                    </div>
                  )}
                </dl>
                <p className="payload-note">
                  <ShieldCheck size={16} />
                  Your approval covers exactly this version. If anything
                  changes, you are asked again.
                </p>
              </section>
            </div>
          </>
        )
      )}
    </>
  );
}
