// Types and requests of the Questions & Discussions boards (WBS-9.1, FR-46 to FR-51).
// Anyone reads the boards without an account; with a login, reads also carry the reader's own
// votes, so they go through the session. Writing always needs the session.
import { apiFetch } from "@/lib/api";
import type { AuthenticatedRequestOptions } from "@/lib/browser-session";

export type Scope = "general" | "institution" | "opportunity";
export type ThreadKind = "question" | "discussion";
export type PostKind = ThreadKind | "reply";
export type MemberLabel = "current_member" | "former_member";

export interface Board {
  id: string;
  scope: Scope;
  institution_id: string | null;
  opportunity_id: string | null;
}

export interface Post {
  id: string;
  board_id: string;
  kind: PostKind;
  parent_id: string | null;
  title: string | null;
  body: string;
  author_id: string | null;
  author_role: string;
  question_state: string | null;
  owner_answer: boolean;
  accepted: boolean;
  score: number;
  my_vote: 1 | -1 | null;
  member_label: MemberLabel | null;
  created_at: string;
  updated_at: string;
}

export interface ThreadSummary {
  thread: Post;
  reply_count: number;
  boost_credits?: number; // active public escrow; absent on older servers
}

export interface Thread {
  thread: Post;
  replies: Post[];
}

export interface VoteResult {
  post_id: string;
  score: number;
  my_vote: 1 | -1 | null;
}

export const PAGE_SIZE = 20;

type Request = <T>(path: string, options?: AuthenticatedRequestOptions) => Promise<T>;

const id = encodeURIComponent;

/** A read: through the session when logged in (own votes), otherwise without an account. */
function read<T>(path: string, request?: Request): Promise<T> {
  return request ? request<T>(path) : apiFetch<T>(path);
}

/** The board of the page: the general one, or that of an institution or an opportunity. */
export function getBoard(target: { opportunity?: string; institution?: string }): Promise<Board> {
  if (target.opportunity) return apiFetch<Board>(`/boards/opportunities/${id(target.opportunity)}`);
  if (target.institution) return apiFetch<Board>(`/boards/institutions/${id(target.institution)}`);
  return apiFetch<Board>("/boards/general");
}

export function listThreads(
  boardId: string,
  kind: ThreadKind,
  offset: number,
  request?: Request,
): Promise<{ items: ThreadSummary[] }> {
  const params = new URLSearchParams({ kind, limit: String(PAGE_SIZE), offset: String(offset) });
  return read<{ items: ThreadSummary[] }>(`/boards/${id(boardId)}/threads?${params}`, request);
}

/** The thread that contains the post: a link to any post (also a reply) opens it. */
export function getThread(postId: string, request?: Request): Promise<Thread> {
  return read<Thread>(`/posts/${id(postId)}`, request);
}

export function createThread(
  request: Request,
  boardId: string,
  data: { kind: ThreadKind; title: string; body: string },
): Promise<Post> {
  return request<Post>(`/boards/${id(boardId)}/threads`, { method: "POST", body: data });
}

export function reply(request: Request, threadId: string, body: string): Promise<Post> {
  return request<Post>(`/posts/${id(threadId)}/replies`, { method: "POST", body: { body } });
}

/** The same value again withdraws the vote; the other value changes it (FR-48). */
export function vote(request: Request, postId: string, value: 1 | -1): Promise<VoteResult> {
  return request<VoteResult>(`/posts/${id(postId)}/votes`, { method: "POST", body: { value } });
}

export function acceptAnswer(request: Request, questionId: string, answerId: string) {
  return request<{ question_id: string; answer_id: string }>(
    `/posts/${id(questionId)}/accepted-answer`,
    { method: "POST", body: { answer_id: answerId } },
  );
}

export function report(request: Request, postId: string, reason: string) {
  return request<{ id: string }>(`/posts/${id(postId)}/reports`, {
    method: "POST",
    body: { reason },
  });
}

/** Where a post is shown: its thread page, scrolled to the post. */
export function postLink(threadId: string, postId?: string): string {
  return postId && postId !== threadId ? `/posts/${threadId}#post-${postId}` : `/posts/${threadId}`;
}
