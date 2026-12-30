import type { ChatRow } from "@/lib/api";
import { clockOrDay } from "@/lib/format";
import Logo from "./Logo";

type Props = {
  chats: ChatRow[] | null; // null: still loading
  selected: string | null;
  onOpen: (id: string) => void;
  onNew: () => void;
};

export default function ChatList({ chats, selected, onOpen, onNew }: Props) {
  return (
    <nav className="list" aria-label="Your chats">
      <header className="top">
        <Logo />
        <div>
          <h1>Alumnx AI Labs</h1>
          <p>Your chats</p>
        </div>
      </header>
      <button className="new" type="button" onClick={onNew}>
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path d="M12 5v14M5 12h14" />
        </svg>
        New chat
      </button>
      {chats === null && <p className="quiet">Loading your chats…</p>}
      {chats?.length === 0 && <p className="quiet">Your chats will appear here.</p>}
      {!!chats?.length && (
        <ul>
          {chats.map((chat) => (
            <li key={chat.id}>
              <button
                type="button"
                className="row"
                aria-current={chat.id === selected ? "page" : undefined}
                onClick={() => onOpen(chat.id)}
              >
                <span>{chat.title}</span>
                <time dateTime={chat.last_message_at}>{clockOrDay(chat.last_message_at)}</time>
              </button>
            </li>
          ))}
        </ul>
      )}
    </nav>
  );
}
