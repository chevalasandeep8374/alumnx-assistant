/** How times, costs and sources look on the page. */

const DAY_MS = 24 * 3600 * 1000;

export function clock(date: string) {
  return new Date(date).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export function day(date: string) {
  const midnight = (moment: Date) => new Date(moment.getFullYear(), moment.getMonth(), moment.getDate()).getTime();
  const daysAgo = Math.round((midnight(new Date()) - midnight(new Date(date))) / DAY_MS);
  if (daysAgo === 0) return "Today";
  if (daysAgo === 1) return "Yesterday";
  return new Date(date).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" });
}

/** For the list of chats: the time for today, otherwise the day. */
export function clockOrDay(date: string) {
  const name = day(date);
  return name === "Today" ? clock(date) : name;
}

export function dollars(amount: number, digits = 6) {
  return `$${amount.toFixed(digits)}`;
}

export function count(tokens: number) {
  return tokens.toLocaleString("en-US");
}

/** "3. Our programs > 3.1 AI FDE Accelerator" becomes "AI FDE Accelerator". Several can have the same last part. */
export function shortSources(headings: string[]) {
  return [...new Set(headings.map((heading) => heading.split(" > ").at(-1)!.replace(/^[\d.]+\s+/, "")))];
}
