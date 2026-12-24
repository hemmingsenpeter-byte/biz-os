"use client";

import { MessageSquareText } from "lucide-react";
import { dateTime, type Enquiry, type Source } from "@/lib/api";
import { useData } from "@/lib/use-data";

const HEADINGS: Record<string, string> = {
  mail: "What they emailed",
  form: "What they wrote on your website",
  sms: "Their text message",
  phone: "A missed call",
};
const text = (value: unknown) => (typeof value === "string" ? value : "");

// What the customer (or whoever started the work) actually sent. It is their text, so it
// is only ever shown as text.
export function SourcePanel({ taskId }: { taskId: string | null }) {
  const source = useData<Source | null>(
    taskId ? `/tasks/${encodeURIComponent(taskId)}/source` : null,
  );
  const payload = source.data?.payload ?? {};
  const enquiryId = text(payload.enquiry_id);
  const enquiry = useData<Enquiry>(
    enquiryId ? `/intake/enquiries/${encodeURIComponent(enquiryId)}` : null,
  );
  if (!source.data || (enquiry.loading && !enquiry.data)) return null;
  const isReply = source.data.type === "reply.received";
  const first = enquiry.data;
  const message = {
    channel: (isReply ? "" : first?.channel) || text(payload.channel),
    from: (isReply ? "" : first?.contact) || text(payload.sender),
    subject: (isReply ? "" : first?.subject) || text(payload.subject),
    body: (isReply ? "" : first?.body) || text(payload.body),
    at: (isReply ? null : first?.received_at) ?? source.data.at,
  };
  const contact = [
    first?.name,
    message.from,
    first?.phone && first.phone !== message.from ? first.phone : "",
  ].filter(Boolean);
  const heading = isReply
    ? "What they replied"
    : (HEADINGS[message.channel] ?? "What started this");
  return (
    <section className="panel source-panel" aria-label={heading}>
      <div className="panel-heading">
        <h2>
          <MessageSquareText size={18} aria-hidden="true" />
          {heading}
        </h2>
        <time dateTime={message.at}>{dateTime(message.at)}</time>
      </div>
      <div className="source-body">
        {contact.length > 0 && (
          <p className="source-contact">{contact.join(" · ")}</p>
        )}
        {message.subject && <p className="source-subject">{message.subject}</p>}
        <p className="message-text">
          {message.body || (message.subject ? "" : source.data.summary)}
        </p>
        {isReply && first?.body && (
          <details>
            <summary>Their first message</summary>
            <p className="message-text">{first.body}</p>
          </details>
        )}
      </div>
    </section>
  );
}
