import type { Message, Rating } from "@/lib/api";
import type { Ratings } from "@/lib/ratings";

const WORDS: [Rating, string][] = [
  ["happy", "Happy"],
  ["neutral", "Neutral"],
  ["not_happy", "Not happy"],
];

/** Three buttons under an answer. The choice can be changed at any time. */
export default function Feedback({ message, ratings }: { message: Message; ratings: Ratings }) {
  const { rating, failed } = ratings.choiceOf(message);
  return (
    <div className="feedback" role="group" aria-label="How was this answer?">
      {WORDS.map(([value, word]) => (
        <button key={value} type="button" aria-pressed={rating === value} onClick={() => ratings.rate(message, value)}>
          {word}
        </button>
      ))}
      {failed && <p role="alert">Your choice was not saved. Please try again.</p>}
    </div>
  );
}
