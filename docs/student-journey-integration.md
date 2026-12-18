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

The migration chain now follows 010 -> auth_sessions -> verification_jobs. This
is the auth candidate's independent e-mail job design; coordinate the final
chain and ownership with the credits and shared delivery PRs before merging.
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
