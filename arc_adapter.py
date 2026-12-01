"""ARC-Bench adaptation and audit for the bundled bash-only mini-swe-agent."""

from __future__ import annotations

import base64
import importlib.resources
import json
import mimetypes
import os
import shutil
import time
from pathlib import Path
from typing import Any

import yaml

from engine_source import engine_identity, select_engine_source
from progress import (
    BashProgress,
    ModelProgress,
    elide_images,
    emit,
    exception_chain,
    redact,
    variable_presence,
)
from scripts.acceptance import Acceptance, collect_checks

select_engine_source()

# Keep stdout a pure JSON event stream: no upstream banner, no litellm provider list.
os.environ.setdefault("MSWEA_SILENT_STARTUP", "1")

BASE = Path(__file__).resolve().parent
TEMPLATE = BASE / "web_template"
MULTIMODAL_REGEX = r"(?s)<MSWEA_MULTIMODAL_CONTENT><CONTENT_TYPE>(.+?)</CONTENT_TYPE>(.+?)</MSWEA_MULTIMODAL_CONTENT>"
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
IMAGE_MAX_SIDE = 1280
IMAGE_JPEG_QUALITY = 82


def inspect_input(input_dir: Path) -> dict[str, Any]:
    """Check input, but never rewrite or flatten the source requirements."""
    src = input_dir / "requirements.yaml"
    if not src.is_file():
        raise ValueError(f"Missing requirements.yaml: {src}")
    raw = src.read_text(encoding="utf-8-sig")
    requirements = yaml.safe_load(raw)
    if not isinstance(requirements, dict):
        raise ValueError("requirements.yaml must contain a YAML mapping")
    reference = input_dir / "reference"
    images = (
        sorted(
            (
                p
                for p in reference.rglob("*")
                if p.is_file() and p.suffix.lower() in IMAGE_EXTS
            ),
            key=lambda p: str(p.relative_to(input_dir)),
        )
        if reference.exists()
        else []
    )
    return {
        "raw_yaml": raw,
        "images": images,
        "browser_checks": collect_checks(requirements),
    }


def prepare_output(input_dir: Path, output_dir: Path) -> dict[str, Any]:
    input_dir, output_dir = input_dir.resolve(), output_dir.resolve()
    if (
        input_dir == output_dir
        or input_dir in output_dir.parents
        or output_dir in input_dir.parents
    ):
        raise ValueError("Input and output directories must not contain each other")
    checked = inspect_input(input_dir)
    # Like version2: the runner may have already created logs or a template.
    # Fill missing infrastructure without replacing runner/application files.
    output_dir.mkdir(parents=True, exist_ok=True)
    for source in sorted(TEMPLATE.rglob("*")):
        if not source.is_file() or source.name == ".DS_Store":
            continue
        target = output_dir / source.relative_to(TEMPLATE)
        if not target.resolve().is_relative_to(output_dir):
            raise ValueError(f"Template path escapes output: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            with target.open("xb") as stream:
                stream.write(source.read_bytes())
            shutil.copymode(source, target)
        except FileExistsError:
            if not target.is_file():
                raise ValueError(f"Expected project file: {target}")
    # Keep all supplied assets (including unrecognized asset types) accessible to the agent.
    staging = output_dir / ".arc_requirements"
    shutil.copytree(input_dir, staging, dirs_exist_ok=True)
    return checked


def _slim_image(path: Path, max_side: int = IMAGE_MAX_SIDE) -> tuple[bytes, str] | None:
    """Downscale and re-encode one image (JPEG/PNG, whichever encodes smaller).

    Returns None when Pillow is unavailable or the file cannot be decoded;
    the caller then attaches the original bytes.
    """
    try:
        from io import BytesIO

        from PIL import Image
    except ImportError:
        return None
    try:
        with Image.open(path) as im:
            rgb = im.convert("RGB")
            width, height = rgb.size
            scale = max_side / max(width, height)
            if scale < 1:
                rgb = rgb.resize(
                    (max(1, round(width * scale)), max(1, round(height * scale))),
                    Image.Resampling.LANCZOS,
                )
            best: tuple[bytes, str] | None = None
            for fmt, media in (("JPEG", "image/jpeg"), ("PNG", "image/png")):
                buffer = BytesIO()
                rgb.save(
                    buffer, format=fmt, quality=IMAGE_JPEG_QUALITY
                )  # PNG ignores quality
                encoded = buffer.getvalue()
                if best is None or len(encoded) < len(best[0]):
                    best = (encoded, media)
            return best
    except Exception as exc:  # malformed image: fall back to the original bytes
        emit(
            "image_slim_error",
            file=path.name,
            exception=type(exc).__name__,
            message=str(exc)[:120],
        )
        return None


def _attach_image(path: Path) -> tuple[bytes, str, bool]:
    """(payload, media, slimmed): slimmed attachment with original-bytes fallback."""
    slim = _slim_image(path)
    if slim is None:
        return (
            path.read_bytes(),
            mimetypes.guess_type(path.name)[0] or "image/png",
            False,
        )
    return slim[0], slim[1], True


def _image_part(payload: bytes, media: str) -> str:
    encoded = base64.b64encode(payload).decode("ascii")
    return (
        "<MSWEA_MULTIMODAL_CONTENT><CONTENT_TYPE>image_url</CONTENT_TYPE>"
        f"data:{media};base64,{encoded}</MSWEA_MULTIMODAL_CONTENT>"
    )


# ARC workflow over the bundled engine's bash and submission contracts.
UPSTREAM_INSTANCE_SKELETON = """<requirements>
Consider the following task specification:
{{task}}
</requirements>

<instructions>
# Task Instructions

## Objective

Implement the entire application specified by the supplied requirements and visual references.
Completion requires working user journeys and successful self-tests on the final source.
Use the existing template, preserve working behavior, and work through actual bash tool calls.
Keep each response's reasoning brief and tied to the next implementation or verification action.

## Recommended Workflow

### 1. Establish the actual project and authoritative source

Implement the complete supplied application within the available time and token budget. The authoritative acceptance input is the original requirements YAML, its applicable ancestors, supplied prerequisites and visual references. Your generated code, generated tests and past successful commands are evidence to examine, not sources of new requirements. Do not seek evaluator code, historical benchmark tests, other submissions or benchmark-specific answers. Use only the current task's public inputs to choose labels, seed facts, workflows and expected results.

All commands start in project root `{{cwd}}`. Inspect package scripts, application entry points, routes, storage and supplied helpers before editing. The default template is a single JavaScript npm project: `server.mjs` contains Express, SQLite, idempotent initialization and business APIs; `app.jsx` contains React and imports `style.css`; `npm run build` checks server syntax and bundles browser JSX/CSS with esbuild; `npm start` serves the existing build without rebuilding. There is no TypeScript, Vite, workspace or separate backend build. Preserve these entry points, package commands and `deploy.sh`. Add modules only when they reduce actual complexity. Copy required assets into `public/assets/`. For an existing application, preserve its actual working structure and commands.

Read the complete requirement hierarchy in manageable ranges. A child's concise scenario does not cancel applicable parent rules about navigation, persistence, clocks, permissions, validation or data integrity. Retain original IDs. Establish a compact map of all scenarios and functional groups so entire modules are not forgotten. Do not spend the initial budget rewriting the complete YAML into another long document. Expand acceptance obligations for the next group just before implementing that group.

Distinguish three kinds of information: explicit acceptance obligations; implementation choices left open by the requirements; and genuine source conflicts. Do not turn an implementation choice into an extra restriction in a test. For a conflict, record both source statements and the interpretation used, implement consistent general behavior, and continue independent work. A conflicting requirement remains uncertain even if your chosen test passes. Do not silently replace an explicit requirement with a convenient expectation.

### 2. Write source-derived acceptance cards before each feature group

Maintain one compact `.agent/acceptance-cards.json` document. Each card uses the original scenario ID, or requirement ID plus case name if no scenario ID exists. A card contains:

- `sources`: the scenario and relevant ancestor IDs, with short exact quotes for non-obvious contracts.
- `given`: starting page, identity, role, required records and relationships, prohibited initial records, application time and timezone, and isolation or continuity requirements.
- `when`: the ordered required user actions. Retain every specified input, repetition, confirmation, decline, reload, return and account switch. Distinguish required actions from optional setup.
- `then`: atomic observable obligations with stable local IDs, preserving the original logical connectives and quantifiers. Each obligation states its target identity/scope, expected result, and test file/assertion location once implemented.
- `invariants`: applicable requirements that data, history, permissions, counts, unrelated records or balances remain unchanged, including when those must survive reload.
- `conflicts`: conflicting source clauses and any unresolved interpretation; use an empty list when there are none.

Cards are working implementation notes, not another reporting project. Keep one fact in one place. Add and update cards as you work. `.agent/coverage.json` remains the supplied runner's execution ledger; do not hand-edit it or maintain another copied pass counter. A card describes intended coverage; it does not prove an action executed or an assertion was meaningful.

Translate the source literally enough to retain its logic:

- AND means all required outcomes need checks. OR means allow the stated alternatives, with any shared invariants still required. Do not demand one preferred alternative when the source allows another.
- "Each", "every", listed values and repeated operations require separate executions and checks. Testing one far-out-of-range value does not cover another explicitly required near-boundary value.
- "Exactly one", "absent", "hidden", "disabled" and "not accessible to this user" describe different states. Assert the specified state, not whichever property is easiest to query.
- A reload in WHEN is a required action. A persistence clause in THEN needs a post-reload assertion. Reading the same value before reload is insufficient.
- "Unchanged" needs a meaningful before/after comparison for the named records and fields. A rejection toast alone does not establish that a rejected write had no side effects.
- A multi-paragraph THEN may contain several independent obligations, including second-user access. The first visible success message does not cover the remaining clauses.

For example, a generic membership scenario can require a new member to appear with a specified role, no invitation placeholder, persistence after reload, visibility from a separate member session, and denial of access to an unrelated private resource. Those are distinct obligations. A disappearance of a Remove button cannot certify that the member record disappeared. This example is a method: extract actual identities, roles and required paths from this task, never copy example values into the app.

Before implementing a group's UI, also save its public entry contracts in `.agent/ui-contracts.json`: source ID and quote, accessible name, allowed roles, required scope, and `navigation: true` only for destinations. Keep this small file limited to shared entry controls checked by `scripts/ui_contract.cjs`; keep broader business obligations in acceptance cards. Call `await checkControls(page, contracts)` in the appropriate GIVEN state before dependent cases. Declaring the file or importing the helper does not execute it. Its checks support acceptance but do not prove the source was interpreted correctly or that business journeys work.

### 3. Build complete behavior in dependency order

Establish shared navigation, authentication/session state, initial data, clock and basic routing first. Then complete related UI, business rules and persistence together, one manageable group at a time. Cover the entire application; do not perfect the first module while leaving independent modules unimplemented. Use the cards to implement from the public source, then check behavior against the cards and original clauses rather than rewriting expectations to match the UI.

Model business states and legal transitions explicitly. Keep creation, reading, editing, deletion, counts, prices, availability and aggregate values consistent. Validate before side effects; rejected operations preserve all source-required invariants. Enforce required access control on backend reads and writes as well as visible controls. Derive a role-by-operation permission table from the source. Do not assume that role names form a cumulative privilege ladder, or that membership of a parent organization grants access to every private child resource.

Identify a record using all source-required business dimensions: owner, parent, date, route, variant, branch or other distinguishing fields. Matching an identifier alone can select a different record. Preserve exact input and output formats when specified. Verify displayed totals against the records and quantities that actually produced them, and keep initialization and live creation under the same rules. Implement general operations; do not special-case scenario IDs, titles or known test accounts to fabricate expected results.

Use normal idempotent initialization or migrations for records explicitly required to exist initially. Establish UI-created records through the required user actions. Verify the initial conditions before a destructive or duplicate-sensitive case. If a fixture contradicts the public GIVEN, correct it with a source-based explanation and preserve unrelated valid records. Do not change an otherwise valid GIVEN to make a failing operation easier. Restarting the server must not erase durable edits or recreate records that users deleted unless the source specifically requires that behavior.

Keep write acknowledgements, storage, subsequent reads and UI state consistent. Await persistence before reporting durable success. Surface save failures. Guard initial loads and delayed responses so stale results cannot overwrite a newer edit, record or navigation. Test consecutive saves or navigation during loading when relevant to the specified behavior. Do not add arbitrary slow-network tests to unrelated static features.

When a source defines application time, use the same time basis for server timestamps, browser calculations and advancing the clock. Browser clock mocking alone does not alter Node's clock. Check required durations and boundary transitions, not just that a timer exists or changes. Preserve timezone and formatting constraints. An expired resource must obey the source's business state transition as well as its visible countdown.

### 4. Preserve public navigation and browser semantics

Start every acceptance journey from its specified page, identity and data. Execute required navigation through the actual controls in order. A direct URL, API call or storage injection can diagnose a defect, but cannot replace a required journey or a required UI-created state. If two scenarios share a final page but prescribe different entry routes, both routes require acceptance coverage.

Follow explicit roles, accessible names, matching rules, scope and cardinality from the source. Otherwise use native anchors with real hrefs for destinations, and buttons for actions or disclosure. A popover does not by itself require ARIA menu/menuitem roles. Native password fields may need label/type checks; do not assume an implicit textbox role. Preserve meaningful keyboard and form behavior where requested. Keep table names, headers, entity identities and error associations independently observable.

Use exact accessible-name matching when the source requires literal names. Preserve case-insensitive matching or other expressly allowed alternatives when the source permits them. Do not impose a universal case-sensitive exact-match restriction on an unspecified control. When only a control is specified and no role is constrained, allow the valid roles permitted by the source instead of asserting whichever role your implementation happens to use.

Read scope and uniqueness together. If a named control must be unique on the active page, an extra matching control is a defect; narrowing the locator to hide it does not repair the app. If the source permits the same action on distinct records or regions, scope to the required entity/container and verify identity. Do not use `.first()` or `.nth()` to conceal ambiguity. Indexing is valid only when specified ordering or verified business identity establishes which match is intended. Check repeated controls with relevant popups open and closed.

Prefer role/name/label queries for contractual browser semantics. CSS and DOM inspection can diagnose layout or locate an otherwise unspecified element, but do not replace a required role/name assertion. A broad body-text match does not prove that a role appears in the correct member row, a result belongs to the correct entity, or a label is attached to the intended input.

### 5. Execute faithful, isolated acceptance journeys

Independent scenarios need their specified initial business state as well as isolated browser sessions. A new browser context does not reset the application database. Use disposable databases/application copies for destructive checks, or restore business state explicitly when appropriate. Continuous journeys keep the same intended world across operations, reloads, back navigation and reopen. Do not reset state between required steps of a continuous journey.

For every atomic THEN obligation, write an assertion that would fail if that exact obligation were false. Use throwing assertions or the installed assertion library, await them, and prefer condition-based waits. Reaching the last line, printing PASS, screenshots or successful HTTP health checks cannot establish browser acceptance. Check persisted state through the public interface required by the scenario. Backend checks may supplement integrity checks but cannot replace required UI actions or observations.

Check the target result directly. If deletion is required, assert the specified entity row/record is absent, not merely its action button. If a role must be displayed, assert it in the target member's row, not somewhere on the page. If a rejected input must preserve the old value, assert the old value after each invalid attempt and after reload when required. If the input sequence contains two invalid values and one valid boundary, execute that sequence and verify all three outcomes.

After a required reload, return, reopen or account switch, assert the required state before taking any extra action that might restore it. Navigating back to the desired category after reload can mask lost-view persistence. Repeating a save can mask a failed first save. Recreating a record can mask data loss. Keep such recovery actions outside the acceptance journey and mark the original failure honestly.

Check original and unrelated records when the source says they remain unchanged. In a range-copy example, include protected cells, the complete required source range, copied values, formula semantics and refresh behavior if specified. In a rejected-write example, retain relevant file data, branch head and history when the parent requirement protects them. Preserve AND/OR logic in these assertions.

Before running a dependent group, execute shared entry/session/form assertions. Reuse GIVEN-only setup through `prerequisite('stable-entry-key', async () => { ... })` from `scripts/scenario.cjs`. Keys distinguish entry routes and identities. Successful setup still runs for each fresh session; a failed setup is remembered only for the current command and blocks its dependents without repeating the same wait. Required WHEN actions and THEN assertions stay outside the prerequisite wrapper. Repair the earliest shared failure once, then rerun all affected cases. Continue independent groups while a different group is blocked.

Use specific state waits rather than fixed sleeps or blanket networkidle. Before recording a baseline count, await completed loading. Await acknowledged writes before refreshing. Do not stretch timeouts to hide incorrect state or repeatedly pay the same failed wait. Recorded groups stop at their first TimeoutError: later cases remain not_run, and must execute after repair.

### 6. Diagnose the cause before changing an assertion

On a failure, reread the original scenario and applicable parents. State a brief source-based diagnosis before editing a failing test: expected obligation, observed difference, and whether the implementation, test interpretation, fixture/session, running build or timing is responsible. Gather the smallest distinguishing evidence. Avoid repeated identical commands that cannot distinguish competing explanations.

Preserve the original Given, ordered required actions and every applicable Then obligation. Do not repair a timeout by jumping to a later URL, removing a navigation step, changing the identity, accepting a wider result, or dropping the failing assertion. Diagnostic shortcuts remain diagnostics until the original journey executes successfully.

Correct an erroneous self-test when public-source evidence supports it. Before the edit, identify the exact source clause and explain the correction; after it, verify that no unrelated assertion or action disappeared. Distinguish a legitimate expected-value correction from omitted coverage. A corrected formula value does not excuse losing required refresh or protected-cell checks. A valid disjunction must retain both allowed outcomes. An internally inconsistent source must stay recorded as a conflict rather than being silently certified.

For repeated failures, inspect fixture contamination, session identity, completed loading, stale server/build, clock alignment, locator scope and asynchronous ownership before making more edits. Confirm the running server is actually serving the latest built code. Check a clean disposable app when it distinguishes state contamination, but rerun the required original journey after repair. Fix the source of stale updates rather than adding sleeps.

If the environment fails, inspect actual import and launch errors and `.arc/preflight.json` when present. Try `node -e "require('/opt/arcbench/node_modules/playwright')"` before installing browsers or searching broadly. A missing global command does not establish that its package is absent. Restore the environment while continuing independent work when possible. Build/backend success never certifies an unexecuted browser case.

### 7. Record trustworthy current-version evidence

Create backend tests in `tests/*.test.mjs` with Node's test runner and real assertions; import `createApp` and `createDatabase` from `server.mjs` with isolated databases when using the default template. Run supplied recording wrappers without changing their implementation:

```bash
python3 scripts/run_check.py --check build -- npm run build
python3 scripts/run_check.py --check backend -- npm run test:backend
python3 scripts/run_check.py --case SCN-ID -- node tests/check.cjs
```

Use the actual original IDs. Repeat `--case` for every expected case in a browser group. Each runner invocation is a separate tool call; do not append output commands, `|| true` or other commands that can hide its status. Bash pipefail does not prevent a later successful command from masking an earlier failure.

Use the supplied helper inside an awaited test entry point:

```javascript
const { scenario, prerequisite } = require('../scripts/scenario.cjs');
await scenario('SCN-ID', async () => {
  // Execute all source-required WHEN actions in order.
  // Await an assertion for each atomic THEN obligation and inherited invariant.
}, async () => {
  await prerequisite('source-derived-entry-and-identity', async () => {
    // Establish GIVEN through the prescribed entry and verify its prerequisites.
  });
});
```

Use unique original case IDs and await every scenario. Setup errors are blocked; assertion errors are failed. The helper emits started/result events to `ARC_CHECK_RESULTS`. The runner retains logs/events in `.agent/checks/`, appends `.agent/checks.jsonl`, and derives `.agent/coverage.json` from actual executions. It rejects missing, malformed, undeclared and duplicate events; an interrupted retry invalidates its prior passing execution. Printed PASS and the outer suite exit status cannot substitute for per-case evidence. An absent case is not_run. An executed case with missing obligations is partial coverage even when its existing assertions passed; add the missing checks rather than certifying the whole source scenario.

Check that a custom harness propagates failures with a temporary deliberately failing probe, then remove the probe. On exceptions, close browser contexts, browsers and owned servers in `finally`, then propagate the error or leave a nonzero exit code. Setting `process.exitCode = 1` alone does not terminate a process whose browser or server remains alive. Do not let cleanup errors hide the original failure. Do not mark cases after an early abort as passed.

Execution evidence applies to the code and tests that actually ran. After application edits, rebuild when needed and rerun affected cases and final acceptance. After test edits, execute the edited tests. Do not reuse an earlier passing record as proof of a later source version, even if the ledger still displays it. Record the source/build revision used for final checks in the acceptance notes; do not alter the supplied ledger to fabricate freshness.

### 8. Spend the remaining budget on verified functional gaps

Choose the next action from concrete missing functionality, failed/blocked obligations and shared prerequisites. Give shared failures priority when they block many journeys. Continue independent feature coverage rather than repeatedly waiting on the same broken entry. Do not select work by increasing printed pass counts or satisfying a self-imposed coverage quota. Keep notes compact, batch independent reads and reuse installed dependencies.

Complete functional behavior and source-required appearance, compare with the references, then run final integrated acceptance. Avoid optional redesigns, architecture migrations or broad refactors late in the run. Recheck affected behavior after visual edits that change controls, markup or navigation. Final acceptance must cover the latest source and tests.

Follow the live runtime budget. Reserve time to rebuild, check integration, repair high-impact gaps and submit. In FINALIZE, stop expanding scope; run short targeted checks and the build, retain honest remaining gaps, and submit before the hard limit. Do not spend the final window creating a comprehensive retrospective document, rerunning a known blocked full suite, or starting work that cannot finish. Submit the current artifact through the required submission command even when some obligations remain unresolved; describe those gaps without claiming unexecuted success.

Before submission, inspect the compact cards against the original source and final tests: are all prescribed actions retained, all THEN clauses checked, inherited invariants represented, source conflicts explicit, and evidence current? Fix the most consequential verified omission that fits the remaining budget. A final checklist is a decision aid; it is not an independent proof of correctness.


## Workspace and Tool Constraints

- Modify application source and add self-tests. Preserve `deploy.sh`, supplied tests/assertions
  and their harness, and `.arc_requirements/` unchanged. Correct your own tests only against
  the original requirements, following the failure diagnosis above.
- Use supplied requirements/assets, application source, dependencies and ordinary documentation.
  Do not seek external evaluator tests, platform submission internals, benchmark answers or
  other runs. Implement general behavior without scenario-title/account/fixture special cases.
- `.arc_adapter/` and `.arc/stdout.log` are audit artifacts, not task input. Preflight describes
  environment capabilities, not acceptance evidence.
- Use quoted heredocs for new files and full rewrites. For targeted Python replacements, assert
  that each old block occurs exactly once before writing; create parent directories first.
  Batch independent file reads and related writes instead of requiring one model turn per file.
- Search relevant symbols and bounded source ranges. Batch independent reads; keep dependent
  edits and checks sequential. Use manageable writes and inspect results. Reuse unchanged
  context and dependencies rather than repeatedly dumping files or reinstalling packages.
- Launch test servers in a separate session (Python `subprocess.Popen` with `start_new_session=True`,
  `stdin=DEVNULL` and stdout/stderr redirected to a project log). Record the process group you
  started and check HTTP readiness with a deadline; a returned PID alone does not prove readiness.
  Stop only that group, then wait for port release before reusing it; avoid broad `pkill -f`. Keep
  disposable test ports separate from final deployment and release them when finished.
- Retain application data, meaningful tests and final results. Remove temporary probes and
  unrelated investigation debris. Use non-interactive commands and supported tool timeouts.

## Command Execution Rules

You are operating in an environment where

1. You issue at least one command
2. The system executes the command(s) in a subshell
3. You see the result(s)
4. You write your next command(s)

Each response should include:

1. Brief reasoning only when it explains a non-obvious decision or failure
2. At least one bash tool call

**CRITICAL REQUIREMENTS:**

- Keep commentary concise; do not repeat the workflow or describe obvious tool actions.
- Your response MUST include AT LEAST ONE bash tool call. You can make MULTIPLE tool calls in a single response when the commands are independent (e.g., searching multiple files, reading different parts of the codebase).
- Directory or environment variable changes are not persistent. Every action is executed in a new subshell.
- Use `cd /path && COMMAND` for a subdirectory and `NAME=value COMMAND` for command-local variables.

Example of a CORRECT response:
<example_response>
I need to understand the template structure first. Let me inspect the project layout and the task specification.

[Makes multiple bash tool calls: {"command": "ls -la"}, {"command": "cat package.json"}, {"command": "cat README.md | head -50"}]
</example_response>

## Environment Details

- You have a full Linux shell environment
- Always use non-interactive flags (-y, -f) for commands
- Avoid interactive tools like vi, nano, or any that require user input
- You can use bash commands or invoke any tool that is available in the environment
- You can also create new tools or scripts to help you with the task
- If a tool isn't available, you can also install it

## Submission

On the final application source, run `npm run build`, `npm run test:backend` and all
requirement-derived scenario checks that fit the remaining budget. Review actual exit statuses
and each check's original GIVEN/WHEN/THEN, not just its scenario ID or pass event.
Prioritize shared entry failures and missing business assertions over increasing the coverage count.
Keep unverified scenarios not_run or blocked; a family-level smoke check cannot certify them.
Repair failures and execute not_run cases while time permits;
after any application edit, rerun affected checks and refresh the final full validation.
Check that final records postdate the last application edit; earlier passes do not certify
changed source. Preserve the map, tests, check records and logs. Submit the current artifact
before the hard deadline with honest remaining gaps, even when full verification is unfinished.

When you've completed your work, you MUST finish with this EXACT command, standalone and not combined with any other command:

```bash
echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT
```

<CRITICAL>
The adapter may report failures from fixed browser checks of the supplied requirements.
Use the reported evidence to repair the application and submit again.
</CRITICAL>
</instructions>"""


def build_task(checked: dict[str, Any], input_dir: Path) -> str:
    """Task-domain content only; the harness contract lives in UPSTREAM_INSTANCE_SKELETON."""
    lines = [
        "Implement and self-test the entire application using the workflow below.",
        "The original requirements and assets are staged under `.arc_requirements/`; preserve them unchanged.",
        "The YAML below is authoritative. Attached reference images guide visual implementation.",
        "",
        "FULL SOURCE requirements.yaml (verbatim; authoritative):",
        "```yaml",
        checked["raw_yaml"],
        "```",
        "",
        "REFERENCE ASSETS: .arc_requirements/reference/ contains the original files.",
        "The following reference images are attached to this message for visual interpretation:",
    ]
    attached_bytes = slimmed = 0
    for p in checked["images"]:
        lines.append(f"Image: {p.relative_to(input_dir).as_posix()}")
        payload, media, was_slimmed = _attach_image(p)
        attached_bytes += len(payload)
        slimmed += was_slimmed
        lines.append(_image_part(payload, media))
    emit(
        "images_attached",
        count=len(checked["images"]),
        original_bytes=sum(p.stat().st_size for p in checked["images"]),
        attached_bytes=attached_bytes,
        slimmed=slimmed,
    )
    return "\n".join(lines)


def _token_totals(records: list[dict]) -> dict[str, int | None]:
    """Aggregate per-attempt usage records; None when no attempt reported tokens."""
    usage_list = [record.get("usage") or {} for record in records]
    in_tokens = [
        u["prompt_tokens"]
        for u in usage_list
        if isinstance(u.get("prompt_tokens"), int)
    ]
    out_tokens = [
        u["completion_tokens"]
        for u in usage_list
        if isinstance(u.get("completion_tokens"), int)
    ]
    return {
        "input_tokens": sum(in_tokens) if in_tokens else None,
        "output_tokens": sum(out_tokens) if out_tokens else None,
    }


def _model_kwargs(request_timeout: float) -> dict[str, Any]:
    """Transport kwargs for litellm.completion; ARC_REASONING_EFFORT='' restores the
    endpoint default by omitting the parameter entirely."""
    kwargs: dict[str, Any] = {
        "api_base": os.environ["OPENAI_BASE_URL"],
        "timeout": request_timeout,
        "num_retries": 0,
    }
    effort = os.environ.get("ARC_REASONING_EFFORT", "low")
    if effort:
        kwargs["reasoning_effort"] = effort
    return kwargs


def _upstream_config(name: str) -> dict[str, Any]:
    """Load a shipped minisweagent config verbatim as the prompt/limit source of truth."""
    resource = importlib.resources.files("minisweagent.config").joinpath(name)
    return yaml.safe_load(resource.read_text(encoding="utf-8"))


def run_agent(
    checked: dict[str, Any],
    input_dir: Path,
    output_dir: Path,
    model_name: str,
    max_steps: int,
    max_seconds: int,
) -> dict[str, Any]:
    """Import upstream engine only when a real run is requested."""
    importing = time.monotonic()
    emit("engine_import_start")
    import litellm
    from minisweagent.agents.default import DefaultAgent
    from minisweagent.environments.local import LocalEnvironment
    from minisweagent.models.litellm_model import LitellmModel
    from scripts.loop_budget import BudgetAgent, BudgetBoundary, BudgetEnvironment, BudgetModel, LoopBudget

    litellm.suppress_debug_info = True
    # Adopt the shipped tool-calling benchmark config (prompt/limits) and its shell env.
    upstream = _upstream_config("benchmarks/swebench.yaml")
    for name, value in (
        _upstream_config("default.yaml").get("environment", {}).get("env", {}).items()
    ):
        os.environ.setdefault(name, value)

    emit(
        "engine_import_end",
        seconds=round(time.monotonic() - importing, 3),
        **engine_identity(),
    )

    class LoggedModel(BudgetModel, ModelProgress, LitellmModel):
        abort_exceptions = [*getattr(LitellmModel, 'abort_exceptions', []), BudgetBoundary]

    class LoggedEnvironment(BudgetEnvironment, BashProgress, LocalEnvironment):
        def _check_finished(self, output):
            lines = output.get("output", "").lstrip().splitlines()
            if (
                lines
                and lines[0].strip() == "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"
                and output["returncode"] == 0
            ):
                feedback = acceptance.submission_feedback()
                if feedback and not budget.finishing:
                    output.update(output=feedback, returncode=1)
                    return
            super()._check_finished(output)

    injected = variable_presence()
    emit(
        "environment_check",
        api_key_present=injected["OPENAI_API_KEY"],
        api_base_present=injected["OPENAI_BASE_URL"],
        model=model_name,
        arc_model_present=injected["ARC_MODEL"],
        platform_model_present=injected["MODEL"],
    )
    # Retry budget: failed attempts are typically unbilled (gateway errors return no usage)
    # and losing a run costs all accumulated progress — so outlive gateway degradation
    # episodes (t8 died after 2 attempts on a 180s gateway timeout). The platform runner's
    # own patience is the real ceiling; override via env.
    os.environ.setdefault("MSWEA_MODEL_RETRY_STOP_AFTER_ATTEMPT", "100")
    request_timeout = float(os.environ.get("ARC_REQUEST_TIMEOUT", "600"))
    if request_timeout <= 0:
        raise ValueError("ARC_REQUEST_TIMEOUT must be positive")
    emit(
        "model_init_start",
        timeout_seconds=request_timeout,
        max_attempts=os.environ["MSWEA_MODEL_RETRY_STOP_AFTER_ATTEMPT"],
        reasoning_effort=os.environ.get("ARC_REASONING_EFFORT", "low") or None,
    )
    details = output_dir / ".arc_adapter"
    details.mkdir(parents=True, exist_ok=True)
    model = LoggedModel(
        model_name="openai/" + model_name.removeprefix("openai/"),
        model_kwargs=_model_kwargs(request_timeout)
        | upstream["model"].get("model_kwargs", {}),
        cost_tracking="ignore_errors",  # unknown custom-model prices must not stop execution
        multimodal_regex=MULTIMODAL_REGEX,
        observation_template=upstream["model"]["observation_template"],
        format_error_template=upstream["model"]["format_error_template"],
    )
    model.calllog_dir = details  # per-attempt calls.jsonl + payload deltas
    start = time.monotonic()
    budget = LoopBudget(max_seconds)
    acceptance = Acceptance(
        output_dir.resolve(), checked["browser_checks"], budget.deadline
    )
    acceptance.report()

    class RuntimeAgent(BudgetAgent, DefaultAgent):
        pass

    model.budget = budget
    environment = LoggedEnvironment(cwd=str(output_dir.resolve()), timeout=300)
    environment.budget = budget
    agent = RuntimeAgent(
        model,
        environment,
        system_template=upstream["agent"]["system_template"],
        instance_template=UPSTREAM_INSTANCE_SKELETON,
        step_limit=max_steps,
        wall_time_limit_seconds=max_seconds,
        cost_limit=0,  # upstream default 3.0 would abort runs on endpoints with unknown pricing
        output_path=output_dir / ".arc_adapter" / "trajectory.json",
    )
    agent.budget = budget
    error, error_chain = None, []
    try:
        emit("task_prepare_start", images=len(checked["images"]))
        task = build_task(checked, input_dir)
        emit("agent_loop_start", task_bytes=len(task.encode("utf-8")))
        result = agent.run(task)
        status = result.get("exit_status", "unknown")
    except Exception as exc:
        emit(
            "agent_error",
            exception=type(exc).__name__,
            seconds=round(time.monotonic() - start, 3),
        )
        status = type(exc).__name__
        error = f"{type(exc).__name__}: {redact(str(exc))}"
        error_chain = exception_chain(exc)
    emit("agent_end", status=status, seconds=round(time.monotonic() - start, 3))
    acceptance_report = acceptance.report()
    records = getattr(model, "_call_records", [])
    summary = {
        "status": status,
        "error": error,
        "error_chain": error_chain,
        "request_timeout_seconds": request_timeout,
        "run_seconds": round(time.monotonic() - start, 2),
        "finalization_reserve_seconds": budget.reserve,
        "finalization_entered": budget.finishing,
        "llm_calls": agent.n_calls,
        "independent_acceptance": acceptance_report["counts"],
        "independent_coverage": acceptance_report["independent_coverage"],
        "self_check_counts": acceptance_report["self_check_counts"],
        "model_http_attempts": len(records),
        **_token_totals(records),
        # Model pricing estimates are not confirmed actual API charges.
        "actual_api_cost_usd": None,
        "minisweagent_reported_cost_usd": round(agent.cost, 6)
        if agent.cost > 0
        else None,
        "output_dir": str(output_dir.resolve()),
        "startup_command": "bash deploy.sh",
        "default_app_url": "http://127.0.0.1:3000",
    }
    (details / "run_summary.json").write_text(
        json.dumps(summary, indent=2), encoding="utf-8"
    )
    # Keep downloads small: replace image data URLs in audit artifacts with verifiable
    # placeholders (ARC_LOG_IMAGES=1 keeps originals for image-specific debugging).
    if os.environ.get("ARC_LOG_IMAGES") != "1":
        trajectory_file = details / "trajectory.json"
        if trajectory_file.exists():
            trajectory_file.write_text(
                elide_images(trajectory_file.read_text(encoding="utf-8"))
            )
    return summary
