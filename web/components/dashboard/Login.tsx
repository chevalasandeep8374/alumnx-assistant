import { type FormEvent, useState } from "react";
import { type Problem, logIn } from "@/lib/api";

export default function Login({ onDone }: { onDone: () => void }) {
  const [password, setPassword] = useState("");
  const [waiting, setWaiting] = useState(false);
  const [wrong, setWrong] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    setWaiting(true);
    setWrong("");
    try {
      await logIn(password);
      onDone();
    } catch (error) {
      setWrong((error as Problem).message);
      setWaiting(false);
    }
  }

  return (
    <form className="card login" onSubmit={submit}>
      <h2>Log in</h2>
      <p className="help">This page is for the Alumnx team.</p>
      <label htmlFor="password">Password</label>
      <input
        id="password"
        type="password"
        autoComplete="current-password"
        autoFocus
        required
        value={password}
        onChange={(event) => setPassword(event.target.value)}
      />
      {wrong && <p role="alert">{wrong}</p>}
      <button type="submit" disabled={waiting}>
        {waiting ? "One moment…" : "Log in"}
      </button>
    </form>
  );
}
