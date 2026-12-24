// How work is described to the owner. The API's names stay in "Technical details".
import {
  dateTime,
  readable,
  type Alert,
  type Approval,
  type Task,
  type TaskState,
} from "./api";

type Inputs = Record<string, unknown>;

export const requestTitle = (request: Pick<Approval, "title" | "tool">) =>
  request.title || readable(request.tool);

function strings(value: unknown): string[] {
  if (typeof value === "string") return value ? [value] : [];
  if (!Array.isArray(value)) return [];
  return value.flatMap((item) =>
    typeof item === "string"
      ? [item]
      : typeof item?.email === "string"
        ? [item.email]
        : [],
  );
}

export function recipient(inputs: Inputs): string | null {
  for (const key of ["to", "attendees", "signers"]) {
    const found = strings(inputs[key]);
    if (found.length) return found.join(", ");
  }
  return null;
}

const FIELDS: Record<string, string> = {
  to: "To",
  attendees: "Invited",
  signers: "Signers",
  subject: "Subject",
  title: "Title",
  start: "Starts",
  end: "Ends",
  location: "Where",
  amount: "Amount",
  body: "Message",
  notes: "Notes",
  called_number: "Number called",
  verified_by: "Checked by",
};
const ORDER = Object.keys(FIELDS);

export const fieldLabel = (key: string) => FIELDS[key] ?? readable(key);

// Ids and keys the system needs and nobody should have to read, or be able to retype.
export const isTechnical = (key: string) =>
  key === "idempotency_key" || /(^|_)id$/.test(key);

// Fields in reading order: who, what about, when, then the message itself.
export function fields(inputs: Inputs, technical = false): [string, unknown][] {
  const rank = (key: string) => (ORDER.indexOf(key) + 1 || 99) as number;
  const blank = (value: unknown) =>
    value === null ||
    (typeof value === "object" && Object.keys(value as object).length === 0);
  return Object.entries(inputs)
    .filter(([key, value]) => isTechnical(key) === technical && !blank(value))
    .sort(([a], [b]) => rank(a) - rank(b));
}

const ISO = /^\d{4}-\d\d-\d\dT\d\d:\d\d/;
export function fieldValue(key: string, value: unknown): string {
  if (typeof value === "string")
    return ISO.test(value) ? dateTime(value) : value;
  if (key === "amount" && typeof value === "number")
    return new Intl.NumberFormat(undefined, {
      minimumFractionDigits: 2,
    }).format(value);
  const list = strings(value);
  return Array.isArray(value) && list.length === value.length && list.length
    ? list.join("\n")
    : JSON.stringify(value, null, 2);
}

// Policy says "autonomy level 2 requires approval"; the owner set that rule.
export function whyAsked(reason: string): string {
  if (/^autonomy level [12] requires approval$/.test(reason))
    return "You approve every one of these.";
  if (reason === "no money limit configured")
    return "No money limit is set, so you approve every payment and invoice.";
  if (reason === "money action without an amount")
    return "This affects where money goes, so you always decide.";
  const over = /^amount (\S+) is over the limit (\S+)$/.exec(reason);
  if (over) return `${over[1]} is over your limit of ${over[2]}.`;
  return reason || "No additional reason supplied.";
}

// The question itself, when a role asks one instead of proposing an action.
export const preview = (request: Approval): string => {
  const { subject, body, title } = request.inputs;
  const text = [subject, title, body].filter(
    (part): part is string => typeof part === "string" && part !== "",
  );
  if (text.length) return text.join(" · ");
  const facts = Object.values(request.details);
  if (facts.length) return facts.slice(0, 2).join(" · ");
  return /^autonomy level/.test(request.reason) ? "" : request.reason;
};

export const STATES: Record<TaskState, string> = {
  needs_owner: "Needs you",
  waiting: "Waiting for approval",
  working: "In progress",
  done: "Done",
  closed: "Closed",
};

// Roles record codes and numbers; the owner needs to know what they mean.
const REPLIES: Record<string, string> = {
  question: "They asked a question, so it needs your answer.",
  reschedule: "They want a different time.",
  decline: "They are not going ahead.",
  other: "Their reply doesn\u2019t pick one of the times offered.",
};
export function handover(reason: string): string {
  if (/^confidence .* is below/.test(reason))
    return "The role was not sure enough to decide this by itself.";
  if (/^low confidence reading the reply/.test(reason))
    return "The role could not tell which time they want.";
  const intent = /^customer reply needs a person: (\w+)$/.exec(reason)?.[1];
  return (intent && REPLIES[intent]) || reason;
}

export function stateReason(task: Task): string {
  if (task.state === "waiting")
    return "A role has prepared something and is waiting for your decision.";
  if (task.state === "working") {
    if (task.run_status === "budget_stopped")
      return "On hold: the role has used its budget for this month.";
    if (task.run_status === "paused")
      return "On hold while everything is paused.";
    return "A role is working on this.";
  }
  if (task.state === "done")
    return "Finished, with the evidence recorded below.";
  if (task.state === "closed")
    return "Closed by a person. It is not counted as completed by a role.";
  if (task.run_status === "escalated" && task.reason)
    return handover(task.reason);
  switch (task.run_status) {
    case "failed":
      return "The role could not finish this, so it needs a person.";
    case "escalated":
      return "The role handed this to you instead of guessing.";
    case "rejected":
      return "The request was rejected, so the role stopped here.";
    case "shadowed":
      return "This was prepared but not sent, because shadow mode is on.";
    default:
      return "No role is working on this.";
  }
}

const EVENTS: Record<string, string> = {
  "approval.granted": "Approved",
  "triage.routed": "Sorted and passed on",
  "reply.handled": "Reply dealt with",
  "task.closed": "Task closed",
  "packet:message.sent": "Message sent",
  "packet:escalation.raised": "Handed to you",
  "packet:opportunity.qualified": "New enquiry confirmed",
  "packet:enquiry.declined": "Not taken forward",
  "packet:meeting.booked": "Meeting booked",
  "packet:service_request.received": "Service request logged",
};
export const eventLabel = (kind: string) =>
  EVENTS[kind] ?? readable(kind.replace(/^packet:/, ""));

const roleOf = (alert: Alert) =>
  readable(alert.subject.replace(/^heartbeat:/, "").split(/[@:]/)[0]);

export function describeAlert(alert: Alert): { title: string; hint: string } {
  if (alert.subject.startsWith("backup@"))
    return {
      title:
        alert.kind === "schedule.failed"
          ? "The last backup failed"
          : "The nightly backup has not run",
      hint: "Your data is not being backed up. Look at backup.err on the computer it runs on. This clears itself after the next good backup.",
    };
  switch (alert.kind) {
    case "sop.failed":
      return {
        title: alert.task_title
          ? `A role could not finish: ${alert.task_title}`
          : "A role could not finish its work",
        hint: "Open the task, deal with it yourself, then close it.",
      };
    case "poller.failed":
      return {
        title: `${alert.subject} isn\u2019t working`,
        hint: "New items may be waiting in the other system. Check that its sign-in or key is still valid.",
      };
    case "schedule.missed":
      return {
        title: `${roleOf(alert)} missed a check-in`,
        hint: "This clears itself when the role next runs. If it stays, check that the worker is on.",
      };
    case "schedule.failed":
      return {
        title: `${roleOf(alert)} hit a problem when it last ran`,
        hint: "Its work is kept and tried again. This clears itself when that succeeds.",
      };
    case "budget.warn":
      return {
        title: `${roleOf(alert)} is close to its monthly budget`,
        hint: "It keeps working until the budget is used up.",
      };
    case "budget.stopped":
      return {
        title: `${roleOf(alert)} has used up its monthly budget`,
        hint: "Its work is kept. Raise the budget in policy.yaml, or it starts again next month.",
      };
    case "comms.uncertain_send":
      return {
        title: "A message may or may not have been sent",
        hint: "Check your sent items before sending it again. It is never resent automatically.",
      };
    case "intake.mail_skipped":
      return {
        title: "An email could not be read",
        hint: "Open it in your mailbox and reply yourself.",
      };
    default:
      return { title: readable(alert.kind), hint: "" };
  }
}

const STEPS: [Intl.RelativeTimeFormatUnit, number][] = [
  ["day", 86400],
  ["hour", 3600],
  ["minute", 60],
];
export function ago(value: string | null, now = Date.now()): string {
  if (!value) return "";
  const seconds = Math.round((Date.parse(value) - now) / 1000);
  if (Number.isNaN(seconds)) return "";
  const format = new Intl.RelativeTimeFormat(undefined, { numeric: "auto" });
  for (const [unit, size] of STEPS)
    if (Math.abs(seconds) >= size)
      return format.format(Math.trunc(seconds / size), unit);
  return "just now";
}
