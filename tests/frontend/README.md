
# Frontend verification

## Automated tests

Run from the `frontend/` directory:

```sh
npm ci
npm run lint
npm run typecheck
npm test
npm run build
```

The frontend tests are located in `tests/frontend/`.
Vitest resolves frontend dependencies through
`frontend/vitest.config.mts`.

## WBS-14.4 browser verification

The `shell-browser-check.cjs` script verifies:

- Home, Search and Most Fitting at 375px and 1366px.
- Turkish and English layouts without horizontal overflow.
- Populated results with long opportunity titles.
- Keyboard skip-link behavior.
- Mobile navigation expansion.
- Language switching without additional search or AI requests.
- Preservation of search input during language switching.

The script intercepts API requests using synthetic responses.
A running backend, database and LLM are not required.

### Windows PowerShell reproduction

Build and start the frontend from `frontend/`:

```powershell
npm run build
npm run start -- --port 3001
```

In a second terminal, from the same directory:

```powershell
$uiAudit = Join-Path $env:TEMP "synapseitu-ui-audit-101"

New-Item -ItemType Directory -Force $uiAudit

npm install --prefix $uiAudit --no-save --package-lock=false playwright@1.65.2

& "$uiAudit\node_modules\.bin\playwright.cmd" install chromium

$env:NODE_PATH = Join-Path $uiAudit "node_modules"

node ..\tests\frontend\shell-browser-check.cjs

Remove-Item Env:NODE_PATH -ErrorAction SilentlyContinue
```

Playwright is installed outside the repository to avoid
changing application dependencies.

The default frontend URL is `http://localhost:3001`.
It can be overridden with the `UI_CHECK_URL` environment
variable.

## Verification evidence — 2026-12-08

Implementation: WBS-14.4, issue #101.

| Check | Result |
|---|---|
| ESLint | Passed |
| TypeScript | Passed |
| Automated frontend tests | 66/66 passed |
| Original frontend baseline | 35 tests |
| Additional frontend tests | 31 |
| Production build | Passed |
| Responsive browser combinations | 12/12 passed |
| Additional browser checks | 5/5 passed |

### Lighthouse accessibility

Manually reported Chrome Lighthouse accessibility scores:

| Page | Mobile | Desktop |
|---|---:|---:|
| Home | 100 | 100 |
| Search | 100 | 100 |
| Most Fitting | 100 | 100 |

The accessibility threshold is 90/100 (NFR-14, MC-09).
The responsive target is no horizontal overflow at
375px and 1366px (NFR-13, MC-08).

### Limitations

- Browser checks use synthetic API responses.
- Lighthouse audits cover available standalone page states.
- Individual Lighthouse report files were not retained.
- Real authentication and reactive session integration
  remain dependent on WBS-1.1.
- Navigation for unavailable routes is non-interactive.
- Full keyboard traversal, native modal focus behavior,
  authenticated workflows and future pages require further
  verification.
- Runtime language selection is not persisted across reloads.
- Full-system SUS and performance measurements remain
  part of WBS-15.5.
