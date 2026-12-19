// The knowledge search over past board posts (WBS-10.1, FR-52, UC-14). Anyone can search.
import { apiFetch } from "@/lib/api";

export interface Snippet {
  post_id: string;
  thread_id: string;
  board_id: string;
  kind: string;
  thread_title: string;
  excerpt: string;
  link: string; // /posts/{thread_id}#post-{post_id}
}

export interface SearchResult {
  items: Snippet[];
  /** "full_text": the AI part did not answer in time, only words were matched (FR-52.3). */
  mode: "hybrid" | "full_text";
  answer_found: boolean;
}

export const MAX_QUESTION = 500;

export function searchKnowledge(question: string, limit = 5): Promise<SearchResult> {
  const params = new URLSearchParams({ q: question, limit: String(limit) });
  return apiFetch<SearchResult>(`/knowledge-search?${params}`);
}
