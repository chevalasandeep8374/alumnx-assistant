/** The words on the page for the short names in the database. */

import type { Rating } from "./api";

export const RATINGS: [Rating, string][] = [
  ["happy", "Happy"],
  ["neutral", "Neutral"],
  ["not_happy", "Not happy"],
];

const RATING_WORDS = Object.fromEntries(RATINGS) as Record<Rating, string>;

export const ratingWord = (rating: Rating | null | undefined) => (rating ? RATING_WORDS[rating] : null);

const STEPS: Record<string, string> = {
  understand: "Understand",
  "complete question": "Follow-up",
  search: "Search",
  write: "Write answer",
  "which program": "Check answer",
  retry: "Second try",
  "answer from chat": "Look in the chat",
  summary: "Remember",
  profile: "Read resume",
  "read jobs": "Read jobs",
  "explain jobs": "Explain jobs",
};

export const stepWord = (step: string) => STEPS[step] ?? step;

/** "success stories" becomes "Success stories". */
export const topicWord = (topic: string) => topic.charAt(0).toUpperCase() + topic.slice(1);
