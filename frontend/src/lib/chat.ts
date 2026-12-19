// Types and requests of the chatbot (WBS-10.3; Design Spec 4.5.4).
import type { AuthenticatedRequestOptions } from "@/lib/browser-session";
type Request = <T>(path: string, options?: AuthenticatedRequestOptions) => Promise<T>;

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
export function startConversation(request: Request): Promise<{ conversation_id: string }> {
  return request<{ conversation_id: string }>("/chat/conversations", { method: "POST" });
}

export function sendMessage(request: Request, question: Question): Promise<SendResult> {
  return request<SendResult>("/chat/messages", {
    method: "POST",
    timeoutMs: 60_000,
    body: {
      conversation_id: question.conversationId,
      text: question.text,
      key: question.key,
    },
  });
}

/** Opportunities have a page on the platform; university records link to their source page. */
export function sourceHref(source: ChatSource): string | null {
  if (source.type === "opportunity") return `/opportunities/${encodeURIComponent(source.id)}`;
  if (!source.source_url) return null;
  try {
    const url = new URL(source.source_url);
    return ["http:", "https:"].includes(url.protocol) && !url.username && !url.password
      ? source.source_url : null;
  } catch {
    return null;
  }
}
