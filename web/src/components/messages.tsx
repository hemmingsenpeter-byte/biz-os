"use client";

import { Mail } from "lucide-react";
import { dateTime, readable, type TaskState } from "@/lib/api";
import { useData } from "@/lib/use-data";

type Message = {
  id: string;
  channel: string;
  to: string;
  subject: string;
  body: string;
  status: string;
  reasons: string[];
  created_at: string;
  sent_at: string | null;
};

function heading(message: Message, runStatus: string | null) {
  if (message.status === "sent") return "What was sent";
  if (message.status === "blocked") return "Stopped before sending";
  if (message.status === "uncertain")
    return "This may or may not have been sent";
  if (message.status === "failed") return "This could not be sent";
  return runStatus === "shadowed"
    ? "What would have been sent"
    : "What was written";
}

// Messages the task's roles wrote. In shadow mode this is where the owner judges a draft;
// while a request is waiting, the request itself shows it.
export function MessagesPanel({
  taskId,
  state,
  runStatus,
}: {
  taskId: string;
  state: TaskState;
  runStatus: string | null;
}) {
  const { data } = useData<Message[]>(
    state === "waiting"
      ? null
      : `/comms/tasks/${encodeURIComponent(taskId)}/messages`,
  );
  return data?.map((message) => (
    <section
      key={message.id}
      className="panel"
      aria-label={heading(message, runStatus)}
    >
      <div className="panel-heading">
        <h2>
          <Mail size={18} aria-hidden="true" />
          {heading(message, runStatus)}
        </h2>
        {message.sent_at && (
          <time className="muted" dateTime={message.sent_at}>
            {dateTime(message.sent_at)}
          </time>
        )}
      </div>
      <div className="source-body">
        <p className="source-contact">To {message.to}</p>
        {message.subject && <p className="source-subject">{message.subject}</p>}
        <p className="message-text">{message.body}</p>
        {message.status === "blocked" && message.reasons.length > 0 && (
          <p className="message-reasons">
            Why: {message.reasons.map(readable).join(", ").toLowerCase()}.
          </p>
        )}
      </div>
    </section>
  ));
}
