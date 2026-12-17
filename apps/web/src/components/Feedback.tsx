import { useState } from "react";
import { useLocation } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { CheckIcon } from "./Brand";
import { Dialog } from "./Dialog";
import { ApiError, api } from "../lib/api";

type Kind = "problem" | "idea" | "question";
const KINDS: { key: Kind; label: string; hint: string }[] = [
  { key: "problem", label: "Something is wrong", hint: "What did you do, what happened, and what did you expect?" },
  { key: "idea", label: "An idea", hint: "What would make this better for your work?" },
  { key: "question", label: "A question", hint: "What would you like to know?" },
];

/** Send feedback from any page. The page address and screen size go with it, so the team can see what you saw. */
export function FeedbackButton() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button className="feedback-btn" onClick={() => setOpen(true)}>
        <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true"><path d="M2 3.5A1.5 1.5 0 0 1 3.5 2h9A1.5 1.5 0 0 1 14 3.5v6A1.5 1.5 0 0 1 12.5 11H7l-3.5 3v-3h0A1.5 1.5 0 0 1 2 9.5z" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" /></svg>
        Send feedback
      </button>
      {open && <FeedbackDialog onClose={() => setOpen(false)} />}
    </>
  );
}

function FeedbackDialog({ onClose }: { onClose: () => void }) {
  const loc = useLocation();
  const [kind, setKind] = useState<Kind>("problem");
  const [message, setMessage] = useState("");
  const [error, setError] = useState<string | null>(null);
  const page = loc.pathname + loc.search;
  const send = useMutation({
    mutationFn: () => api("/api/feedback", { method: "POST", body: JSON.stringify({ kind, message, page, screen: `${window.innerWidth}x${window.innerHeight}` }) }),
    onError: (e) => setError(e instanceof ApiError ? e.message : "It could not be sent. Try again."),
  });
  if (send.isSuccess) {
    return (
      <Dialog title="Thank you" onClose={onClose}>
        <p className="notice" role="status" style={{ margin: 0 }}><CheckIcon />Sent. The team will look at it, along with the page you were on.</p>
        <div className="form-actions"><button className="btn btn-primary" onClick={onClose}>Close</button></div>
      </Dialog>
    );
  }
  const k = KINDS.find((x) => x.key === kind)!;
  return (
    <Dialog title="Send feedback" onClose={onClose}>
      <form onSubmit={(e) => { e.preventDefault(); if (message.trim().length < 5) { setError("Write a few words, so we know what to look at."); return; } send.mutate(); }} noValidate>
        <div className="segmented fb-kinds" role="radiogroup" aria-label="Kind of feedback">
          {KINDS.map((x) => (
            <label key={x.key} className={kind === x.key ? "on" : ""}>
              <input type="radio" name="fb-kind" checked={kind === x.key} onChange={() => setKind(x.key)} />{x.label}
            </label>
          ))}
        </div>
        <label className="field"><span className="field-label">{k.hint}</span>
          <textarea className="full" rows={5} value={message} maxLength={2000} autoFocus onChange={(e) => { setMessage(e.target.value); setError(null); }} /></label>
        <p className="fine">Sent with this page ({page}) and your screen size. Don't include passwords or bank details.</p>
        {error && <div className="form-error" role="alert">{error}</div>}
        <div className="form-actions">
          <button className="btn btn-primary" type="submit" disabled={send.isPending}>{send.isPending ? "Sending…" : "Send"}</button>
          <button className="btn btn-ghost" type="button" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Dialog>
  );
}
