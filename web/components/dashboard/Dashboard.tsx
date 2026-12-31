"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { type Overview, type Problem, keepTrying, logOut, readOverview } from "@/lib/api";
import Logo from "../Logo";
import Login from "./Login";
import Numbers from "./Numbers";
import OneChat from "./OneChat";

/** The page for the Alumnx team. The backend sends nothing without the login, so this page itself holds no secret. */
export default function Dashboard() {
  const chat = useSearchParams().get("chat"); // the address holds the open chat, so a link to it can be shared
  const [overview, setOverview] = useState<Overview | null>(null);
  const [locked, setLocked] = useState(false);
  const [problem, setProblem] = useState<Problem | null>(null);

  useEffect(() => {
    if (!locked) return keepTrying(readOverview, setOverview, report);
  }, [locked]);

  /** A login that is over brings back the form. After that the same page opens again. */
  function report(problem: Problem | null) {
    if (problem?.kind === "login") setLocked(true);
    setProblem(problem?.kind === "login" ? null : problem);
  }

  async function leave() {
    try {
      await logOut();
      setOverview(null);
      setLocked(true);
    } catch (error) {
      report(error as Problem);
    }
  }

  return (
    <div className="dashboard">
      <header className="top">
        <Logo />
        <div>
          <h1>Alumnx Assistant dashboard</h1>
          <p>What visitors ask, how they feel and what it costs</p>
        </div>
        {!locked && overview && (
          <button type="button" onClick={leave}>
            Log out
          </button>
        )}
      </header>
      {problem && (
        <p className="banner" role="status" data-kind={problem.kind}>
          {problem.message}
        </p>
      )}
      <main>
        {locked ? (
          <Login onDone={() => setLocked(false)} />
        ) : chat ? (
          <OneChat key={chat} id={chat} tell={report} />
        ) : overview ? (
          <Numbers overview={overview} />
        ) : (
          <p className="quiet">Loading the numbers…</p>
        )}
      </main>
    </div>
  );
}
