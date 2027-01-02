import type { Job } from "@/lib/api";

/** The jobs of one answer. The links come from the portal, and the texts stay plain text. */
export default function Jobs({ jobs }: { jobs: Job[] }) {
  return (
    <>
      <ol className="jobs" aria-label="Jobs that fit">
        {jobs.map((job) => (
          <li key={job.link}>
            <p className="score">
              <strong>{job.score}</strong> <span>of 100</span>
            </p>
            <h2>{job.title}</h2>
            <p className="about">{[job.company, job.place, job.experience].filter(Boolean).join(" · ")}</p>
            <p>{job.reason}</p>
            <dl>
              <dt>You have</dt>
              <dd>{job.matched_skills.join(", ")}</dd>
              {!!job.missing_skills.length && (
                <>
                  <dt>Missing</dt>
                  <dd>{job.missing_skills.join(", ")}</dd>
                </>
              )}
              <dt>Score</dt>
              <dd>
                Skills {job.skills_score}, experience {job.experience_score}, role {job.role_score}, city {job.city_score}
              </dd>
            </dl>
            <a href={job.link} target="_blank" rel="noopener noreferrer">
              See this job<span className="hidden"> {job.title}</span>
            </a>
          </li>
        ))}
      </ol>
      <p className="how">
        The score is the sum of the four parts: skills up to 50, experience up to 25, role up to 15 and city up to 10.
      </p>
      <p className="how-short">
        A post that names fewer than 5 skills never gets all 50 points for skills, because we know less about the job.
      </p>
    </>
  );
}
