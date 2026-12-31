"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import {
  type Chat,
  type ChatRow,
  type Message,
  type Reply,
  type Total,
  Problem,
  keepTrying,
  listChats,
  newId,
  offline,
  readChat,
  sendMessage,
} from "@/lib/api";
import { useRatings } from "@/lib/ratings";
import { forget, remember, unanswered } from "@/lib/unanswered";
import ChatList from "./ChatList";
import Conversation from "./Conversation";

/**
 * One chat as the page knows it.
 * "key" stays the same when a new chat gets its id, so a half-typed message is not lost at that moment.
 */
export type Talk = {
  key: string;
  messages: Message[];
  total: Total;
  waiting: boolean;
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
  const ratings = useRatings(report);
  const onTheWay = useRef(new Map<string, Set<string>>()); // each message that waits for its answer -> where it is shown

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

  // Only another chat starts this again. New messages of the open chat arrive through deliver().
  useEffect(() => {
    if (selected === NEW) {
      const question = unanswered(NEW);
      if (question && !talks[NEW]) resume(NEW, { ...empty, messages: [question] });
      return;
    }
    forgetNew();
    if (!selected || talks[selected]) return;
    return keepTrying(
      (signal) => readChat(selected, signal),
      (chat) => resume(selected, talkOf(chat)),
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
    if (!talks[NEW]?.waiting) forget(NEW);
    setTalks(({ [NEW]: old, ...rest }) => (old?.waiting ? { ...rest, [NEW]: old } : rest));
    setNewChats((number) => number + 1);
  }

  function open(id: string | null) {
    forgetMissing();
    if (id === NEW) forgetNew();
    show(id);
  }

  const empty: Talk = { key: `${NEW}${newChats}`, messages: [], total: NO_COST, waiting: false, problem: null };

  function send(text: string, before: Talk) {
    if (!selected) show(NEW, "replace");
    forgetMissing();
    const id = newId();
    const question: Message = { id, sent_id: id, role: "user", text, created_at: new Date().toISOString() };
    deliver(selected ?? NEW, { ...before, messages: [...before.messages, question] });
  }

  /** After a reload, a question without an answer goes to the backend again. Only an old one waits for "Try again". */
  function resume(id: string, talk: Talk) {
    const last = talk.messages.at(-1);
    const noAnswer = last?.role === "user";
    if (noAnswer && Date.now() - Date.parse(last.created_at) < ANSWER_TAKES_AT_MOST_MS) return deliver(id, talk);
    const problem = noAnswer ? new Problem("refused", "This message got no answer.") : null;
    setTalks((all) => ({ ...all, [id]: { ...talk, problem } }));
  }

  /** Bring the last message of a chat to the backend, for the first time or again. Its sent_id stays the same. */
  async function deliver(id: string, before: Talk) {
    const question = before.messages.at(-1)!;
    const talk: Talk = { ...before, waiting: true, problem: null };
    setTalks((all) => ({ ...all, [id]: talk }));
    const shownIn = onTheWay.current.get(question.sent_id!);
    if (shownIn) return void shownIn.add(id); // the visitor opened the same chat from the list
    const places = new Set([id]);
    onTheWay.current.set(question.sent_id!, places);
    remember(id, question);
    try {
      const reply = await sendMessage(question, id === NEW ? null : id, report);
      forget(id);
      finish(places, reply.chat_id, withReply(talk, reply));
    } catch (error) {
      const problem = error as Problem;
      finish(places, problem.chatId ?? id, { ...talk, waiting: false, problem });
    }
    onTheWay.current.delete(question.sent_id!);
    listChats().then(setChats, () => {}); // the backend shortens the title. If this fails, our own list stays
  }

  /** The first reply tells the id of a new chat. The address changes only if the visitor still looks at that chat. */
  function finish(places: Set<string>, realId: string, talk: Talk) {
    const news = Object.fromEntries([...places, realId].map((id) => [id, talk]));
    setTalks((all) => ({ ...all, ...news }));
    if (realId !== NEW) setChats((rows) => moveUp(rows ?? [], realId, talk));
    const lookingAt = openChat(); // null: the list, on a phone
    if (lookingAt && lookingAt !== realId && places.has(lookingAt)) show(realId, "replace");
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
        ratings={ratings}
        onBack={chats?.length ? () => open(null) : null}
        onSend={(text) => talk && send(text, talk)}
        onSendAgain={() => talk && deliver(selected ?? NEW, talk)}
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

/** The saved chat, and the last question if the page was reloaded before the backend had it. */
function talkOf(chat: Chat): Talk {
  const question = unanswered(chat.id);
  const lost = question && !chat.messages.some((message) => message.sent_id === question.sent_id);
  const messages = lost ? [...chat.messages, question] : chat.messages;
  return { key: chat.id, messages, total: chat.total, waiting: false, problem: null };
}

function withReply(talk: Talk, reply: Reply): Talk {
  const answer: Message = {
    id: reply.message_id,
    role: "assistant",
    text: reply.answer,
    created_at: new Date().toISOString(),
    sources: reply.sources,
    jobs: reply.jobs,
    steps: reply.steps,
  };
  return { ...talk, messages: [...talk.messages, answer], total: reply.chat_total, waiting: false };
}
