/** Our own sign, the same as app/icon.svg. The name stands next to it, so a screen reader can skip it. */
export default function Logo() {
  return (
    <svg className="logo" viewBox="0 0 48 48" aria-hidden="true">
      <rect width="48" height="48" rx="13" fill="#f36b23" />
      <path d="M24 9 11 38h6.6l2.5-6h7.8l2.5 6H37L24 9Zm0 12.6 2 5h-4l2-5Z" fill="#0b1b2b" />
    </svg>
  );
}
