// Types and requests of the chatbot (WBS-10.3; Design Spec 4.5.4).
import { apiFetch } from "@/lib/api";

export type ChatOutcome = "ok" | "switch_off" | "limit_reached" | "conversation_full";
export type ChatKind = "answer" | "clarify" | "not_in_data";

/** A record that an answer used (NFR-24). The page makes the link from type and id. */
export interface ChatSource {
  type: string; // opportunity, program, lab or position
  id: string;
  title: string;
  source_url: string | null;
}

export interface ChatMessage {
  kind: ChatKind;
  language: "tr" | "en";
  text: string;
  sources: ChatSource[];
}

export interface SendResult {
  outcome: ChatOutcome;
  conversation_id: string | null;
  message: ChatMessage | null;
}

export interface Question {
  conversationId: string | null; // null starts a new conversation
  text: string;
  key: string; // a new UUID for each request
}

/** An empty conversation (no AI run). The page starts one before its first question, so a
 *  failed first question keeps its conversation (FR-54). */
export function startConversation(): Promise<{ conversation_id: string }> {
  return apiFetch<{ conversation_id: string }>("/chat/conversations", { method: "POST" });
}

export function sendMessage(question: Question): Promise<SendResult> {
  return apiFetch<SendResult>("/chat/messages", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      conversation_id: question.conversationId,
      text: question.text,
      key: question.key,
    }),
  });
}

/** Opportunities have a page on the platform; university records link to their source page. */
export function sourceHref(source: ChatSource): string | null {
  if (source.type === "opportunity") return `/opportunities/${encodeURIComponent(source.id)}`;
  return source.source_url;
}
