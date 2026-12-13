import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckIcon, Wordmark } from "../components/Brand";
import { ApiError, User, api, session } from "../lib/api";

const MIN = 10;

/**
 * Change your own password. With `forced`, it is the whole screen: a user signing in
 * with a temporary password from an administrator sees nothing else until they set one.
 */
export default function ChangePassword({ forced, onSignOut }: { forced?: boolean; onSignOut?: () => void }) {
  const qc = useQueryClient();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const [tried, setTried] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  const nextError = next.length < MIN ? `Use at least ${MIN} characters.` : next === current ? "Choose a password different from the current one." : undefined;
  const repeatError = repeat !== next ? "The two new passwords do not match." : undefined;

  const save = useMutation({
    mutationFn: () => api<User>("/api/auth/change-password", { method: "POST", body: JSON.stringify({ current_password: current, new_password: next }) }),
    onSuccess: (me) => {
      session.setUser(me);
      qc.setQueryData(["me"], me);
      setCurrent(""); setNext(""); setRepeat(""); setTried(false);
      setDone(true);
    },
    onError: (e) => setError(e instanceof ApiError ? e.message : "The password could not be changed. Try again."),
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    setTried(true);
    setError(null);
    setDone(false);
    if (!current || nextError || repeatError) return;
    save.mutate();
  }

  const form = (
    <form onSubmit={submit} noValidate className="password-form">
      <label className={`field${tried && !current ? " has-error" : ""}`}>
        <span className="field-label">{forced ? "Temporary password" : "Current password"}<span className="req" aria-label="required"> *</span></span>
        <input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} autoFocus />
        {tried && !current && <span className="field-error" role="alert">Enter your {forced ? "temporary" : "current"} password.</span>}
      </label>
      <label className={`field${tried && nextError ? " has-error" : ""}`}>
        <span className="field-label">New password<span className="req" aria-label="required"> *</span></span>
        <input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} />
        {tried && nextError ? <span className="field-error" role="alert">{nextError}</span> : <span className="field-hint">At least {MIN} characters. A short sentence is easy to remember.</span>}
      </label>
      <label className={`field${tried && repeatError ? " has-error" : ""}`}>
        <span className="field-label">Repeat new password<span className="req" aria-label="required"> *</span></span>
        <input type="password" autoComplete="new-password" value={repeat} onChange={(e) => setRepeat(e.target.value)} />
        {tried && repeatError && <span className="field-error" role="alert">{repeatError}</span>}
      </label>
      {error && <div className="form-error" role="alert">{error}</div>}
      <div className="form-actions">
        <button className="btn btn-primary" type="submit" disabled={save.isPending}>{save.isPending ? "Saving…" : forced ? "Set password and continue" : "Change password"}</button>
        {forced && <button className="btn btn-ghost" type="button" onClick={onSignOut}>Sign out</button>}
      </div>
    </form>
  );

  if (forced) {
    return (
      <div className="forced-password">
        <div className="panel">
          <Wordmark height={30} />
          <h1>Set your own password</h1>
          <p className="muted">Welcome, {session.user()?.name.split(" ")[0]}. You signed in with a temporary password from your administrator. Choose a new one to continue.</p>
          {form}
        </div>
      </div>
    );
  }

  return (
    <div className="page">
      <nav className="crumbs" aria-label="Breadcrumb"><Link to="/app">Home</Link> / Password</nav>
      <div className="page-head"><div><h1>Change your password</h1><p>You will stay signed in on this device.</p></div></div>
      {done && <div className="notice" role="status"><CheckIcon />Password changed.</div>}
      <section className="panel narrow-panel"><div className="panel-body">{form}</div></section>
    </div>
  );
}
