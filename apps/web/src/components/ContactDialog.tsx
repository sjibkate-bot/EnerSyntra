import { FormEvent, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Dialog } from "./Dialog";
import { Field } from "./LeadFields";
import { ApiError, api } from "../lib/api";
import { ContactChannel, Lead, useMeta } from "../lib/crm";
import { todayIso } from "../lib/format";

const MIN_NOTES = 10;
const FALLBACK_CHANNELS: { key: ContactChannel; label: string }[] = [
  { key: "call", label: "Phone call" }, { key: "visit", label: "Site visit" }, { key: "meeting", label: "Meeting" },
  { key: "whatsapp", label: "WhatsApp" }, { key: "email", label: "Email" },
];

/**
 * Record a contact with the customer: how they were reached and what was discussed.
 * The first contact marks a new lead as Contacted; every contact is kept in the lead's history.
 */
export function ContactDialog({ lead, onClose, onDone }: { lead: Lead; onClose: () => void; onDone: (msg: string) => void }) {
  const meta = useMeta();
  const qc = useQueryClient();
  const channels = meta.data?.contact_channels ?? FALLBACK_CHANNELS;
  const [channel, setChannel] = useState<ContactChannel>("call");
  const [notes, setNotes] = useState("");
  const [followUp, setFollowUp] = useState("");
  const [tried, setTried] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const notesRef = useRef<HTMLTextAreaElement>(null);
  const first = lead.status === "new";

  const trimmed = notes.trim();
  const notesError = !trimmed ? "Write what was discussed with the customer."
    : trimmed.length < MIN_NOTES ? `Add a little more about what was discussed (at least ${MIN_NOTES} characters).` : undefined;
  const followError = followUp && followUp < todayIso() ? "The follow-up date cannot be in the past." : undefined;

  const save = useMutation({
    mutationFn: () => api<Lead>(`/api/crm/leads/${lead.id}/contacted`, {
      method: "POST", body: JSON.stringify({ channel, notes: trimmed, follow_up_on: followUp || null }),
    }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["leads"] });
      qc.invalidateQueries({ queryKey: ["lead", lead.id] });
      qc.invalidateQueries({ queryKey: ["activity", "lead", lead.id] });
      onDone(first ? `${lead.company_name} marked as contacted. The conversation is saved in the lead's history.`
                   : `Contact with ${lead.company_name} saved in the lead's history.`);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "The contact could not be saved. Try again."),
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    setTried(true);
    setError(null);
    if (notesError) { notesRef.current?.focus(); return; }
    if (followError) return;
    save.mutate();
  }

  const who = lead.customer_type === "individual" ? lead.company_name : `${lead.contact_name} at ${lead.company_name}`;

  return (
    <Dialog title={first ? `Mark ${lead.company_name} as contacted` : `Log a contact with ${lead.company_name}`} onClose={onClose}>
      <form onSubmit={submit} noValidate>
        <p className="muted">Record your conversation with {who}. It is added to the lead's history and cannot be edited or deleted later.</p>

        <Field label="How did you reach them?" group required>
          <div className="segmented segmented-wrap" role="radiogroup" aria-label="How did you reach them?">
            {channels.map((c) => (
              <label key={c.key} className={channel === c.key ? "on" : ""}>
                <input type="radio" name="contact_channel" value={c.key} checked={channel === c.key} onChange={() => setChannel(c.key)} />
                {c.label}
              </label>
            ))}
          </div>
        </Field>

        <Field label="What was discussed?" required error={tried ? notesError : undefined} k="contact_notes"
               hint="For example: what the customer needs, documents promised, objections, and the agreed next step.">
          <textarea ref={notesRef} rows={5} value={notes} onChange={(e) => setNotes(e.target.value)} autoFocus
                    aria-invalid={tried && !!notesError} aria-describedby={tried && notesError ? "lf-contact_notes-err" : undefined}
                    placeholder="Spoke to the plant head about the HT bills and the roof; they will share 12 months of bills by Friday." />
        </Field>

        <Field label="Next follow-up" error={followError} k="contact_follow"
               hint="Optional. Shown on the lead list so the follow-up is not missed.">
          <input type="date" value={followUp} min={todayIso()} onChange={(e) => setFollowUp(e.target.value)}
                 aria-invalid={!!followError} />
        </Field>

        {error && <div className="form-error" role="alert">{error}</div>}
        <div className="form-actions">
          <button className="btn btn-primary" type="submit" disabled={save.isPending}>
            {save.isPending ? "Saving…" : first ? "Save and mark contacted" : "Save contact"}
          </button>
          <button className="btn btn-ghost" type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  );
}
