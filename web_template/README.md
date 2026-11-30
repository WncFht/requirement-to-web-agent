# Web application template

One npm project with React JSX, Express and SQLite. Node.js 22.12+, npm and Bash are required.

- `server.mjs`: database connection, idempotent schema/seeds, business API routes, HTML shell and static files. Exported `createDatabase` and `createApp` support isolated tests without starting the application on import.
- `app.jsx`: React entry and UI. Add components/modules when useful.
- `style.css`: ordinary CSS; no CSS framework or TypeScript compilation is required.
- `public/assets/`: optional application images, served at `/assets/`. Copy needed assets from the supplied requirements here.

## Deployment

Run `bash deploy.sh` from any directory. It installs dependencies, builds browser JS/CSS once with esbuild, and starts `server.mjs` in the foreground. `npm start` starts the existing build without rebuilding. All UI and API requests share one origin.

`PORT` defaults to 3000; the Runner supplies it. `PORT=0` selects a free port, printed in the startup log. `DATABASE_URL` is a SQLite filename (not a network URL); it defaults to `data/app.db`. Relative filenames resolve from the application directory. Use an absolute path or `:memory:` for isolated tests. Startup must initialize schema/seeds idempotently and preserve existing records.

The server provides `/api/health`, JSON 404 responses for unknown `/api` routes, and an HTML fallback for page navigation. Missing `/assets` and `/dist` files return 404. Put business routes before the API fallback and add initialization inside `createApp`.

## Checks

Run `npm install --include=dev --include=optional --no-audit --no-fund`, then `npm run build`.

Add meaningful backend tests under `tests/*.test.mjs`, importing `createDatabase` and `createApp` from `../server.mjs`. Run them with `npm run test:backend`; absent tests are an error. Use temporary databases, real HTTP requests and cleanup for persistence, validation and account ownership checks.

Use the supplied `scripts/run_check.py` and `scripts/scenario.cjs` for recorded checks as instructed by the agent workflow. A successful build/backend check does not certify browser scenarios. Implement and verify exact public roles/names, business behavior and reload persistence from the requirements.

Every `--case` invocation supplies the declared IDs as comma-separated `RUN_CASES`, including when checking an already running server. Test commands must honor this filter; the runner validates emitted events but cannot select code inside an arbitrary command. A `--check` invocation supplies an empty filter. Inherited `RUN_CASES` is always replaced. Execution records do not establish that assertions match the requirement; incomplete self-check counts are retained for diagnosis and do not block submission. Independently verified build/browser failures can still return repair feedback.

The runner also supplies `ARC_STOP_ON_TIMEOUT=1`. A scenario that raises `TimeoutError` records its failure and rethrows to return control for repair. Await scenario calls and let the error unwind through cleanup. Later declared cases stay `not_run`; rerun them after fixing the cause. Ordinary assertion failures still allow independent cases to continue. This does not infer that every timeout is a shared setup failure.

For shared GIVEN-only setup, import `prerequisite` from `scripts/scenario.cjs` and wrap the existing setup in `await prerequisite('entry-and-identity', async () => { /* navigate and assert readiness */ })`. After one failure, later calls with that key throw the same cause immediately; `scenario` records them as blocked. Successful setup executes on every call, including new browser sessions. Independent keys and ordinary assertion failures continue normally. Keep required WHEN/THEN outside the wrapper. Keys must distinguish entry paths and identity-dependent setup; a cached failure lasts for this Node process, so repair and rerun the command to retry it. This helper does not infer dependencies from arbitrary test code.

After building, audit a case independently with `python3 scripts/run_check.py --fresh-app --case SCN-ID -- node tests/check.cjs`. The runner starts `server.mjs` with `PORT=0` and a temporary database, sets `BASE_URL` and `RUN_CASES=SCN-ID` for the check, and stops the server and deletes that database afterward. Tests must use these variables, create a fresh browser context, execute only that ID, and prepare its own required GIVEN data. Exactly one `--case` is allowed. This checks independence from earlier cases; it does not certify assertion fidelity or replace required continuous journeys. Application startup must retain the supplied listening log format. Startup failures retain a server log and leave cases `not_run`.

Before implementing each group, preserve its public entry expectations in `.agent/ui-contracts.json`. Each entry has `source` (requirement ID), `quote` (source text), `name`, `roles` (array of allowed roles), optional `scope: {role, name}`, and optional `navigation: true` for page destinations. Import `checkControls` from `scripts/ui_contract.cjs` and call it in the appropriate GIVEN state before dependent scenarios. It checks exact accessible names, uniqueness and visibility; navigation links must be native anchors with meaningful hrefs. Unspecified control roles may allow both `button` and `link`. Correct expectations only against the original requirement, retaining its citation. This check does not execute a journey or emit scenario passes.

Outside FINALIZE, when at least 180 seconds remain, the adapter requests one source-based fidelity review at the first submission. Inspect original requirements against actual UI, business storage, negative actions and clock behavior, exercise entry contracts in their GIVEN states, repair evidenced mismatches and record remaining gaps in `.agent/source-review.md`. Then submit again within the existing runtime budget. This is a bounded workflow step, not independent acceptance or a self-check coverage gate.
