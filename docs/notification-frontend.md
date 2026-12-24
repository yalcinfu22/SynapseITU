# Notification frontend integration

This frontend-only review follows authentication and administration. The notification API was preserved in `7c03a2f`. The root mounts the notification context for inbox and preference routes. WBS-14.4 owns placement of the global unread link and the shared language controls.

| Requirement | Frontend behavior |
| --- | --- |
| FR-61, US-47 | The reviewed unread link displays the signed-in user's server unread count when mounted. Placement in shared navigation awaits shell integration. It reloads on focus, every minute and after marking a notification read. |
| FR-62, SC-FR-62 | /inbox uses GET /notifications and preserves server order. Pagination passes the last row's original after_time and after_id. PUT /notifications/{id}/read updates read state from the returned row. The notification kinds have English and Turkish descriptions. Object destinations await their authorized detail pages. |
| FR-63, US-48 | /inbox/preferences uses GET /notifications/preferences and sends one boolean update to PUT /notifications/preferences/{category}. The stored value changes in the UI when the server confirms the update. The controls are for in-app notifications. |
| NFR-03, NFR-16 | The inbox and badge require the shared live account. Identity loss or change removes private content and ignores old pending responses. The inbox, preferences and badge have a shared runtime English/Turkish toggle. Global language integration remains with WBS-14.4. |

The UI prefix /inbox avoids the same-origin API prefix /notifications. The preserved repository authorizes recipient ownership and ignores repeat mark-read writes after the first timestamp. The frontend requests 20 items per page. The API has no has-more flag, so a full page can lead to an empty terminal page. Inbox rows omit object IDs and do not link to the general search page as a substitute for a missing object detail page.

BrowserSession retains its existing Web Lock and 15-second per-request timeout. The two notification PUTs reuse the pre-write refresh and account marker checks used by administration PATCH. Each update sends a single mutation. Pending controls block additional submissions. A failed or uncertain update prompts a reload before another attempt. The request never uses a user ID to choose the recipient.

The separately preserved Chromium harness expects the shared unread link to be mounted. It runs the production build over isolated loopback HTTPS with intercepted auth and notification API requests. Each refresh replaces the accepted JTI in the double, and every read and write checks the selected recipient. The previous automatic approval rejection for starting disposable PostgreSQL was respected. Real backend/browser acceptance is pending.

Production requires approved schema placement and authentication and notification API mounting. Worker scheduling, producer adapters, final reward-only behavior, deadline revalidation and authorized destination navigation remain integration work. The existing notification router and database code are inherited.

## WBS-16.5

OpenAI Codex gpt-6.2-sol verified the reviewed administration tree, corrected its audit projection and pending-state behavior, and implemented the notification frontend and tests. Validation caught CRLF normalization in the repaired administration test and an unused placeholder context parameter. The focused diff was regenerated after fixing both. Human review time and token usage were not recorded.

## A3 lifecycle correction

Inbox and preferences mutations now fence late state updates and badge refresh by the originating identity generation and component lifetime. The inbox and navigation badge are keyed by identity and generation. No mutation replay or new backend producer is introduced.
