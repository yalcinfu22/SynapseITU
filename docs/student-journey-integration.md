# Student journey integration candidate

This draft combines the current auth candidate (#175), eligibility storage (#171),
search session handling (#158), applications UI (#167), board UI (#169), knowledge
search UI (#170), and recipient validation (#177). It is a review/test branch, not
a replacement for the owners' individual PRs.

## Run locally

1. Copy `.env.example` to `.env` (do not overwrite an existing configuration).
   Set `AUTH_SIGNING_KEY` to a randomly generated secret (e.g. `openssl rand -hex 32`).
   Keep the local browser origin consistent with the frontend port. Never use local
   development cookie settings for production.
2. Run `docker compose up -d --wait db`.
3. Run `docker compose run --rm --build migrate upgrade head`.
4. Run `docker compose up --build`. Open the frontend at localhost:3000,
   and Mailpit at localhost:8025. Use a disposable local database and synthetic
   accounts. Institutional domains and opportunities must first be populated via
   the existing catalogue/owner workflows.
5. Register, retrieve the verification link in Mailpit, sign in, search, open
   an opportunity, and inspect boards and application history.

## Deliberate limitations

Preserve the merged dev history: 010 -> auth_sessions -> verification_jobs -> 008 -> 009 -> hidden_opportunities.
Shared delivery follows at 011; 012 guards the verification cutover. Stop all
writers/workers and drain open legacy verification jobs with the old runtime before
upgrading an existing database. The guard refuses an undrained queue, and refuses
a downgrade with shared outbox events. Existing legacy rows are retained. This
cutover requires the auth/delivery owners to review and live PostgreSQL testing;
use a fresh disposable database for the demo.
Verification uses the shared outbox topic, a claim lease and a durable SMTP
dispatch fence. A known pre-submission failure may retry; an ambiguous SMTP
outcome or abandoned admitted send is terminal and requires explicit resend.
Verification takes the user lock before token locks. Ahmed and Najib should
review the adapter and harmonize original PRs before any merge; notification
worker activation is separate.
The application service now shares the database-backed profile reader used by
eligibility; a missing profile still blocks an application. Profile editing,
private CV storage, credits, AI execution, password reset and general
notifications are not integrated by this candidate. Do not bypass verification,
profile requirements or authorization for the demo.

## Verification

Python syntax compilation and static migration graph checks were performed.
The environment lacks Docker and the pinned dependencies; the test suite,
frontend build and browser walkthrough remain required on CI/a demo machine.

For a local browser login, the current production frontend build does not
permit the cross-origin development exception. See the follow-on profile
integration document for the supported localhost development setup.
