import { type ChangeEvent, useEffect, useRef, useState } from "react";
import { type Problem, uploadResume } from "@/lib/api";
import { FILE_TYPES, problemWith } from "@/lib/resume";

const FIND_JOBS = "Find jobs that fit my resume.";

type Props = {
  blocked: boolean;
  busy: boolean; // a resume is on its way
  setBusy: (busy: boolean) => void;
  onSend: (text: string) => void;
};

/** The file goes to the backend, which keeps only a short profile. Then a normal message asks for the jobs. */
export default function Upload({ blocked, busy, setBusy, onSend }: Props) {
  const [problem, setProblem] = useState<string | null>(null);
  const field = useRef<HTMLInputElement>(null);
  const gone = useRef(new AbortController());

  // The visitor opened another chat. Then this upload stops, because its jobs would appear in the wrong chat.
  useEffect(() => {
    gone.current = new AbortController();
    return () => gone.current.abort();
  }, []);

  async function onChoose(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = ""; // so the same file can be chosen again
    if (!file) return;
    const { signal } = gone.current;
    setBusy(true);
    let wrong = await problemWith(file);
    if (!wrong) {
      setProblem(null);
      wrong = await uploadResume(file, signal, (trouble) => setProblem(trouble?.message ?? null)).then(
        () => null,
        (error: Problem) => error.message,
      );
    }
    if (signal.aborted) return;
    setProblem(wrong);
    setBusy(false);
    if (!wrong) onSend(FIND_JOBS);
  }

  return (
    <div className="upload">
      <input ref={field} type="file" accept={FILE_TYPES} hidden aria-label="Resume file" onChange={onChoose} />
      <button type="button" disabled={blocked || busy} aria-describedby="privacy" onClick={() => field.current?.click()}>
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 16V5M7 10l5-5 5 5M5 19h14" />
        </svg>
        {busy ? "Reading your resume…" : "Upload resume"}
      </button>
      <p id="privacy">
        Your file is not saved. We remove your name, email, phone and links before the AI reads it. The Talent Hunt
        organisers can read the rest.
      </p>
      {problem && (
        <p className="wrong" role="alert">
          {problem}
        </p>
      )}
    </div>
  );
}
