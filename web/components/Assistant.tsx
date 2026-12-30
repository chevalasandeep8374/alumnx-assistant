"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import {
  type Chat,
  type ChatRow,
  type Message,
  type Reply,
  type Total,
  Problem,
  keepTrying,
  listChats,
  offline,
  readChat,
  sendMessage,
} from "@/lib/api";
import ChatList from "./ChatList";
import Conversation from "./Conversation";

/**
 * One chat as the page knows it.
 * "key" stays the same when a new chat gets its id, so a half-typed message is not lost at that moment.
 * "resumed" means that the page was reloaded while the answer was still on its way.
 */
export type Talk = {
  key: string;
  messages: Message[];
  total: Total;
  waiting: "" | "sent" | "resumed";
  problem: Problem | null;
};

const NEW = "new"; // a chat that has no id yet
const NO_COST: Total = { input_tokens: 0, output_tokens: 0, cost_usd: 0 };
const ANSWER_TAKES_AT_MOST_MS = 3 * 60 * 1000;

export default function Assistant() {
  const selected = useSearchParams().get("chat"); // the address holds the open chat, so a reload opens it again
  const [chats, setChats] = useState<ChatRow[] | null>(null);
  const [talks, setTalks] = useState<Record<string, Talk>>({});
  const [newChats, setNewChats] = useState(0); // counts them, so each new chat starts with an empty text field
  const [trouble, setTrouble] = useState<Problem | null>(null);

  useEffect(() => keepTrying(listChats, setChats, report), []);

  useEffect(() => {
    const goOffline = () => report(offline());
    const goOnline = () => report(null);
    window.addEventListener("offline", goOffline);
    window.addEventListener("online", goOnline);
    return () => {
      window.removeEventListener("offline", goOffline);
      window.removeEventListener("online", goOnline);
    };
  }, []);

  // Only another chat starts this again. New messages of the open chat arrive through send().
  useEffect(() => {
    if (selected === NEW) return;
    forgetNew();
    const known = selected && talks[selected];
    if (!selected || (known && known.waiting !== "resumed")) return;
    return keepTrying(
      () => readChat(selected),
      (chat) => {
        const talk = talkOf(chat);
        setTalks((all) => ({ ...all, [selected]: talk }));
        return talk.waiting === "resumed"; // then look again for the answer
      },
      (problem) => {
        report(problem);
        if (problem?.kind === "missing") show(NEW, "replace");
      },
    );
  }, [selected]);

  /** "This chat does not exist" stays until the visitor does something. Everything else goes when it is over. */
  function report(problem: Problem | null) {
    setTrouble((old) => (old?.kind === "missing" && !problem ? old : problem));
  }

  function forgetMissing() {
    setTrouble((old) => (old?.kind === "missing" ? null : old));
  }

  /** The new chat got its id or was given up, so the next "New chat" is empty. */
  function forgetNew() {
    setTalks(({ [NEW]: old, ...rest }) => (old?.waiting ? { ...rest, [NEW]: old } : rest));
    setNewChats((number) => number + 1);
  }

  function open(id: string | null) {
    forgetMissing();
    if (id === NEW) forgetNew();
    show(id);
  }

  const empty: Talk = { key: `${NEW}${newChats}`, messages: [], total: NO_COST, waiting: "", problem: null };

  async function send(text: string, before: Talk) {
    const id = selected ?? NEW;
    if (!selected) show(NEW, "replace");
    forgetMissing();
    const now = new Date();
    const message: Message = { id: `sent ${now.getTime()}`, role: "user", text, created_at: now.toISOString() };
    const sent: Talk = { ...before, messages: [...before.messages, message], waiting: "sent", problem: null };
    setTalks((all) => ({ ...all, [id]: sent }));
    try {
      const reply = await sendMessage(text, id === NEW ? null : id);
      finish(id, reply.chat_id, withReply(sent, reply));
    } catch (error) {
      const problem = error as Problem;
      finish(id, problem.chatId ?? id, { ...sent, waiting: "", problem });
    }
    listChats().then(setChats, () => {}); // the backend shortens the title. If this fails, our own list stays
  }

  /** The first reply tells the id of a new chat. The address changes only if the visitor still looks at that chat. */
  function finish(id: string, realId: string, talk: Talk) {
    setTalks((all) => ({ ...all, [id]: talk, [realId]: talk }));
    if (realId !== NEW) setChats((rows) => moveUp(rows ?? [], realId, talk));
    if (id !== realId && openChat() === id) show(realId, "replace");
  }

  function sendAgain(talk: Talk) {
    const last = talk.messages.at(-1)!;
    send(last.text, { ...talk, messages: talk.messages.slice(0, -1) });
  }

  const isNew = !selected || selected === NEW;
  const talk = talks[selected ?? NEW] ?? (isNew ? empty : null); // null: still loading
  // A phone shows one side at a time. Somebody without chats sees the new chat at once.
  const side = selected || chats?.length === 0 ? "chat" : "list";

  return (
    <main className="app" data-side={side}>
      {trouble && (
        <p className="banner" role="status" data-kind={trouble.kind}>
          {trouble.message}
        </p>
      )}
      <ChatList chats={chats} selected={selected} onOpen={open} onNew={() => open(NEW)} />
      <Conversation
        key={talk?.key ?? selected}
        talk={talk}
        onBack={chats?.length ? () => open(null) : null}
        onSend={(text) => talk && send(text, talk)}
        onSendAgain={() => talk && sendAgain(talk)}
      />
    </main>
  );
}

function openChat() {
  return new URLSearchParams(window.location.search).get("chat");
}

function show(id: string | null, how: "push" | "replace" = "push") {
  const address = id ? `/?chat=${encodeURIComponent(id)}` : "/";
  if (how === "push") window.history.pushState(null, "", address);
  else window.history.replaceState(null, "", address);
}

/** The chat with the newest message stands first, and a new one appears at once. */
function moveUp(rows: ChatRow[], id: string, talk: Talk): ChatRow[] {
  const title = rows.find((row) => row.id === id)?.title ?? talk.messages[0]!.text;
  const row = { id, title, last_message_at: talk.messages.at(-1)!.created_at };
  return [row, ...rows.filter((other) => other.id !== id)];
}

function talkOf(chat: Chat): Talk {
  const last = chat.messages.at(-1);
  const talk: Talk = { key: chat.id, messages: chat.messages, total: chat.total, waiting: "", problem: null };
  if (last?.role !== "user") return talk;
  if (Date.now() - Date.parse(last.created_at) < ANSWER_TAKES_AT_MOST_MS) return { ...talk, waiting: "resumed" };
  return { ...talk, problem: new Problem("refused", "This message got no answer.") };
}

function withReply(talk: Talk, reply: Reply): Talk {
  const answer: Message = {
    id: reply.message_id,
    role: "assistant",
    text: reply.answer,
    created_at: new Date().toISOString(),
    sources: reply.sources,
    steps: reply.steps,
  };
  const total = {
    input_tokens: talk.total.input_tokens + reply.total.input_tokens,
    output_tokens: talk.total.output_tokens + reply.total.output_tokens,
    cost_usd: talk.total.cost_usd + reply.total.cost_usd,
  };
  return { ...talk, messages: [...talk.messages, answer], total, waiting: "", problem: null };
}
