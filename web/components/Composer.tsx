import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";
import Upload from "./Upload";

const MAX_LENGTH = 2000; // the same as MAX_MESSAGE_LENGTH in backend/settings.py
const SHOW_COUNT_FROM = 1800;

type Props = {
  blocked: boolean; // the visitor can type the next message already, but not send it
  onSend: (text: string) => void;
};

export default function Composer({ blocked, onSend }: Props) {
  const [text, setText] = useState("");
  const [uploading, setUploading] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null);
  const length = text.trim().length;
  const tooLong = length > MAX_LENGTH;

  // On a phone this would open the keyboard and cover half of the chat.
  useEffect(() => {
    if (!hasTouch()) field.current?.focus();
  }, []);

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if (blocked || uploading || !length || tooLong) return;
    onSend(text.trim());
    setText("");
    field.current?.focus();
  }

  /** Enter sends and Shift+Enter starts a new line. On a phone, Enter is a new line and the button sends. */
  function onKeyDown(event: KeyboardEvent) {
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing || hasTouch()) return;
    event.preventDefault();
    submit();
  }

  return (
    <form className="composer" onSubmit={submit}>
      <textarea
        ref={field}
        rows={1}
        value={text}
        placeholder="Type a message"
        aria-label="Message"
        aria-invalid={tooLong}
        aria-describedby="count"
        onChange={(event) => setText(event.target.value)}
        onKeyDown={onKeyDown}
      />
      <p id="count" role="status">
        {length > SHOW_COUNT_FROM && `${length} of ${MAX_LENGTH}${tooLong ? ": please make it shorter" : ""}`}
      </p>
      <button className="send" type="submit" aria-label="Send" disabled={blocked || uploading || !length || tooLong}>
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M4 12h15M13 6l6 6-6 6" />
        </svg>
      </button>
      <Upload blocked={blocked} busy={uploading} setBusy={setUploading} onSend={onSend} />
    </form>
  );
}

function hasTouch() {
  return window.matchMedia("(pointer: coarse)").matches;
}
