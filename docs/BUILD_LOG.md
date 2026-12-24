# Build log

## 2026-12-25 Design and function review

A review of `517481b` with realistic work rather than more unit tests: customer
emails, a phone-only form, an edited reply, a booked meeting, a failed backup and a
phone-sized screen. Findings and plan: [SPRINT_2026-12-25.md](SPRINT_2026-12-25.md).
HIVE stays shadow-only and M7-M9 stay frozen. No packet schema, port interface or
`policy.yaml` changed on the review branch, `claude/review-fixes-2026-12-25`.

### Decisions made (check these)

- **Handing work over is not finishing it.** Every procedure that raises an
  escalation now stops as `escalated` and leaves its task open. A new invariant
  checks every SOP for it. `handle_reply` was marking customer questions as done.
- **Closing a task is its own state.** The owner closes with a reason; the task
  becomes `cancelled` with `task.closed` evidence and never counts as completed.
- **An alert is one open problem.** Repeats of a lasting problem update it, and it
  clears when the problem recovers. Migration `0026` adds `cleared_at` and
  `cleared_by`. Alerts are never deleted.
- **Enquiries without an email address go to the owner** to call back, and so do
  missed calls that get no text. An opted-out caller is still never texted.
- **Graph is asked for plain text.** This is a request header inside the M365
  adapter; the mail port interface is unchanged. HTML that arrives anyway is
  converted, and a message that cannot be stored raises an alert.
- **An approval shows what its ids stand for.** `Tool.details` reads names, amounts
  and masked accounts from the records for display. It is never passed to the tool,
  and a test refuses a gated tool that names its subject only by id without it.
- **Edits are checked against the tool's schema on save**, not after approval.
- **Signing out revokes the session**, using the single-use token table.
- **The nightly job stops the writers itself.** `nightly.sh` restarts whatever was
  running even when the backup fails, and reports through `biz backup-report`.
- **The appliance console listens on 127.0.0.1** unless `--expose-web` is given. The
  database password no longer appears on a command line, and the bundle leaves out
  `.envrc` and the build machine's folder names.

### Checks

- `pytest`: 1368 passed, 1 skipped (1294 before). `ruff`, `mypy` (354 files) and
  `biz doctor` for both apps are clean.
- Console lint, type check, build and the two browser acceptance tests pass. A scan
  of every page at 320, 390, 820 and 1440 px found no text under 12 px, low contrast,
  small touch target, unnamed control or sideways scrolling.
- With the owner-decision changes on this branch: 1426 passed, 1 skipped, and a browser
  run edited an offer, was refused a bad edit, and sent exactly the approved text.
- The receptionist fixture smoke check passes all four cases. The populated upgrade
  drill passes from `bdf10e6` to schema `0026`.
- **Not run here:** anything that needs Docker or a virtual machine, which means the
  container build, the restore drill, `nightly.sh` against a real stack and the
  appliance's provisioning script. CI runs the first two on a pull request. Run
  `nightly.sh` once by hand on the Mac mini before relying on it.

### Waiting on the owner

- **Edited replies, local times and withheld numbers.** All three change what is
  sent, so they are on this branch, `claude/owner-decision-sends`, for a yes before
  it merges. Details are in the sprint document, section C.
- **Being told when something waits.** Nothing leaves the console when a request
  arrives or an alert is raised, so the owner has to look. An email or push is a new
  kind of send, so it needs a decision.
- **Three approvals for one booking** (the time, the calendar entry, the
  confirmation). Combining them would change policy.

### Follow-ups

- A send that fails cleanly (M365 429 or 401, a Twilio connection error) is not
  retried, and the console cannot retry it. Twilio 5xx is treated as failed, though
  the message may have gone out.
- Before the bookkeeper goes live: Xero invoices are created as drafts, but reminders
  treat them as sent; a voided payment is not reversed; the due date uses the UTC date.
- An exported appliance image still carries the builder's SSH key, `BIZ_SECRET_KEY`
  and database password. Making new ones on first boot has to be proved in a real VM.

## 2026-11-25 Correction training and receptionist pilot sprint

The next sprint builds on PR #15 without merging it. HIVE remains shadow-only;
M7–M9 and live activation remain gated by PLAN.md.

### Implemented

- Successful model drafts now capture immutable prompt, schema, untrusted source,
  observed output and available model metadata in the same transaction as the
  step ledger. Unknown revisions remain null; old drafts are not reconstructed.
- The owner can create one immutable rule/case proposal per approval correction,
  explicitly choose its source draft and supply schema-valid expected output.
  Duplicate requests are idempotent; changed requests conflict. Review accepts
  testing only, rejection is available while paused, and no deployed instruction,
  permission, autonomy level or external action changes.
- Training APIs and console are owner-only. Legacy incomplete proposals stay
  ineligible. Snapshot/candidate hashes bind their contents, identities and times;
  candidate hashes also bind correction and creator. Source selection checks the
  actual workflow/actor and requires a draft captured before the correction.
- Review proved and fixed three boundaries: relinked candidate provenance could
  retain its old hash; an unresolved conditional schema reference could escape
  validation; and a standalone private case could lose privacy in the evaluator.
  Integrity checks now reject altered evidence, schema resolution failures are
  sanitized, and per-case privacy can tighten but never loosen dataset privacy.
  Missing private integrity evidence prevents inference even with cloud consent.
- Service requests now publish linked owner escalation and leave an open task.
  The canonical booking renderer takes validated slots and an explicit timezone;
  meeting times no longer come from model-written text. Both apps and all four
  scenario fixtures verify the owner handoff, exact offer and zero shadow writes.
- Review exposed incompatible old draft/tool ledgers after the SOP change. New
  workflows pin SOP data, prompt content, tool allow-lists and escalation rules.
  API/worker startup and resume refuse unknown or changed unfinished definitions.
  Completed legacy work returns its recorded outcome without executing new steps.

### Upgrade and verification

Migration `0024` adds the three append-only training tables and workflow pins.
Before any schema change it refuses unfinished legacy work, leaving revision
`0023` usable by the original release so the owner can drain it. Populated training
history or workflow pins cannot be discarded by a normal downgrade. Follow
`deploy/README.md` before upgrading; no global DBOS version was blindly bumped.

Independent reviews cleared the fixes. Local verification passed: **1138 Python
tests in 326.29 seconds**, Ruff lint/format, mypy (321 source files), both composition
doctors, frontend lint/typecheck/build and real-backend Chromium acceptance
(32.5 seconds). Desktop and mobile training screenshots were inspected.
Packaged Docker and encrypted recovery are required CI checks on the stacked PR.

The first training slice is proposal and review, not a completed learning loop.
Candidate versioning, actual regression comparison, activation/rollback, production
outcome capture and operator notifications remain future work. Real model, mailbox,
appliance and owner baseline evidence are still needed for the live pilot.

## 2026-11-25 Receptionist shadow pilot coding sprint

The owner approved the sprint in `docs/SPRINT_2026-11-25.md`. This branch adapts
the useful scope of drafts #10, #12, #13 and #14 to current main and closes the
Ollama locality gap. M7–M9 remain frozen.

### Changes and review decisions

- Migration `0023` adds statement-level TRUNCATE guards to all seven append-only
  tables. Fresh metadata gets the same guards. Real database tests attempt the
  forbidden operations and check that rows survive; downgrade retains the row
  guards. Independent review found no blocker.
- Runtime, doctor and Compose preflight share resolved Ollama URL, generation
  model and embedding model checks. Runtime also checks concrete model overrides
  before embedding setup, including a cloud adapter supplied in a local slot.
  Compose retains its stricter appliance restriction; existing cloud permission
  semantics remain unchanged. Appliance HTTP calls bypass inherited proxies.
- Historical triage scoring now follows role data: a correct `other` label may
  pass below 0.6; actionable categories retain the threshold. Confirmation resolves
  generic template conditions into frozen checks. New receipts bind schema,
  checks, task metadata and gate settings to the current template. Review exposed
  two older readiness gaps: an outdated deployed prompt and newly tightened gate
  settings could still produce a ready flag. Both now invalidate readiness and
  have regression tests. Legacy cohorts remain scoreable without being rewritten.
- Task-specific shadow meeting offers show **Prepared, not sent**. Shared job
  evidence retains its generic label. Browser acceptance checks no pending
  dispatch, no sent evidence, zero fake provider sends and mobile layout.
- The scenario runner exercises R01/R04/R12/R15 through isolated PostgreSQL/DBOS
  workflows, forced shadow mode and fake business providers. Fixture inference
  proves workflow wiring only. Missing R04 warranty escalation is explicitly false
  in readiness checks; offered-slot accuracy stays unverified. Actual-model runs
  fail unmet readiness checks or require manual review. Review found and fixed
  first-attempt interruption losing its report: the initial plan is persisted,
  interrupted counters stay provisional and the CLI exits 130 after cleanup.
- CI now runs fixture scenario assurance and the existing encrypted restore drill.
  Guides describe current activation, scoring receipts and shadow evidence.

### Verification and remaining acceptance

Ruff lint/format, mypy (307 source files), both composition doctors, frontend
lint/typecheck/build and the combined real-backend browser acceptance passed.
The disposable restore drill recovered three databases, both file stores, the
audit head and pending workflow; replay made one fake mail invocation total.
Its measured fixture RPO was 6.29 seconds and RTO 25.17 seconds.

The local packaged Docker build exceeded this computer's 8 GB filesystem under
Docker's VFS storage driver. Its generated layers and images were cleaned up;
packaged acceptance remains enforced by the PR's Docker smoke job before merge.
The clean full Python suite passed: **1042 tests in 276.04 seconds**.

No live provider or real model was exercised, and no HIVE cloud or supervised
authorization was added. Owner-labelled history, the timed baseline, actual model
and mailbox setup, appliance acceptance and two weeks of shadow evidence remain
the live pilot gates. The Stage 2 correction-to-rule training loop is future work.

## 2026-11-21 Owner decisions on the #7 to #9 open items

The owner asked for the best call on each open item, approved in advance.
Each change was written by a subagent, reviewed by a fresh one, fixed until
the review passed, and then merged into this branch. After the merge, pytest,
ruff, mypy and `biz doctor` for both apps passed. These decisions settle most
of the "Waiting on the owner" items in the 2026-11-20 entry below.

### Decided

- **Shadow suppression is terminal.** A suppressed staged operation becomes
  `shadowed` in the same transaction as its audit record. It leaves the
  approval queue, can't be approved, edited or rejected, and never executes
  later, even after the mode becomes supervised. Repeat calls write no new audit.
- **Only the owner can loosen the mode.** `BIZ_EXECUTION_MODE` can only make
  it stricter. Supervised needs `supervised_authorization` (`authorized_by`,
  `authorized_on`, `pilot_exit_evidence`) in the composition. The runtime
  refuses to start without it, and doctor and preflight report it. A
  composition without `execution_mode` now defaults to shadow. HIVE has no
  authorization. apps/demo has a fixture one, since its ports are fakes.
- **Shadow audit keeps the would-be verdict.** `PolicyEngine.evaluate` is a
  side-effect-free twin of `check`. Shadow mode refuses a cloud model port
  unless policy sets `shadow.allow_cloud_model: true` (only apps/demo, fake).
  Approvals made in shadow mode still count toward autonomy promotion, which
  stays an owner action.
- **Private eval data fails closed to the cloud.** It needs
  `--allow-cloud-data` and `eval.cloud_data: allow` in app policy; no app
  has the opt-in. Every case carries a private or public provenance, and a run
  that leaves the machine refuses cases without one. The harness enforces the
  loopback check for the local tier. Each disclosure is written to
  `cloud_disclosures.jsonl` in the private workspace before the first cloud
  call, with no case content. In-process forgery is out of scope.
- **Eval follow-ups.** Failed cases keep their spend, but port errors keep
  their type and stay retryable. The owner receipt binds the threshold and
  prompt hash, so older receipts must be confirmed again. Reports show the
  scored and deployed prompt hashes. `eval-data confirm` takes `--operator`.
- **Outside signers reach DocuSeal again, narrowly.** The public gateway
  routes only signer paths on `DOCUSEAL_HOST`, which defaults to
  `signing-disabled.invalid`. Every route checks the raw URI and returns 404
  for encoded `.`, `/`, `\`, `%`, `#`, a raw `#`, `\`, `//`, dot-segments and
  method overrides. Preflight requires the exact guards, and fails on any
  DocuSeal route outside them. `APP_URL` is `https://${DOCUSEAL_HOST}`.
- **Storage and proxies.** The README has steps for migrating stored object
  paths. memory_sources and audit_log are cited history and are not
  rewritten. The app network is pinned to `BIZ_APP_SUBNET` (172.30.250.0/24),
  which `BIZ_TRUSTED_PROXIES` defaults to. Existing installs must run
  `down`, then `up`.

### Still open

- **Caddy not run.** `caddy validate` and live attack requests against
  PublicCaddyfile haven't been run anywhere. The reviewer confirmed the Caddy
  v2.11.9 behaviours the guards rely on from source. Run both on the
  appliance, or let CI's docker-smoke load it, before enabling a signing host.
- **DocuSeal free edition.** The port posts to `/api/submissions/pdf`, which
  is paid-only in DocuSeal 3.3.8, so `request_signature` will probably fail.
- **Cloud model behind Ollama.** A cloud model run through `model_ollama` is
  caught only by preflight's model-name check, not by runtime or doctor.
- **Cosmetic.** A `Case(**asdict(c))` rebuild is refused with AttributeError,
  not a clear message. The mount check refuses one directory reached by two
  spellings.

## 2026-11-20 Review and merge of #7, #8 and #9

Subagents reviewed each PR, fixed what the reviewers proved, then re-reviewed
the fixes. #8 merged by squash. #7 and then #9 merged by merge commit to keep
the stack clean. Before #9 merged, the #7 head was merged into it. After each
merge, pytest, ruff, mypy and `biz doctor` for both apps passed on main.

### Fixes made during review

- **#7 backups fail closed on mount drift.** `deploy/backups/common.sh` checks
  the object bind mount of biz-api and biz-worker. It reads the live
  containers when they exist, otherwise `docker compose config`. Backup or
  restore stops unless that mount is the directory being archived. Recovery
  step 2 in the README now says `BIZ_STORAGE_HOST_ROOT`.
- **#7 preflight** rejects `network_mode: service:*` and `container:*`.
- **#8 unreported usage is unmetered.** `Usage.take()` returns `None` when an
  adapter reports nothing. The router counts `unmetered_calls`, and the eval
  counts those cases as unmetered instead of free.
- **#8 the kernel names no role.** Private eval reads its task, categories,
  prompt, schema and dataset from the role's `_task.yaml` (`historical:` block).
  `eval-data confirm` now takes `--template`. A new invariant,
  `test_shared_code_names_no_role`, enforces this.

### Waiting on the owner

- **Approvals left behind by shadow mode (#9).** An action approved but
  suppressed stays `approved`. If the mode later becomes supervised,
  `staged.execute` (e.g. payables /apply) would send it with no fresh
  approval. Should suppression cancel it?
- **Exit from shadow mode (#9).** `BIZ_EXECUTION_MODE=supervised` overrides
  HIVE's default, and preflight accepts it. Nothing enforces the pilot-exit
  evidence or owner sign-off.
- **No policy verdict in shadow audit (#9).** Suppression runs before
  `policy.check`, so the audit never says whether policy would have allowed,
  asked or denied. Shadow mode also has no rule against cloud models.
- **Cloud data in private eval (#8).** `--allow-cloud-data` is the only gate
  on sending historical enquiries to a cloud model. It bypasses `policy.check`
  and the approval queue.
- **Private eval gaps (#8).** The prompt is frozen at confirm time, so
  `deployment_ready` can be true for a prompt that isn't deployed. The shadow
  threshold isn't covered by the owner receipt. Spend on cases where every
  cloud attempt failed isn't recorded. A cloud adapter that reports no usage
  is still free in budgets.
- **Signing links (#7).** The public gateway no longer routes DocuSeal `/s`
  and `/d`, so HIVE's outside signers can't open signing URLs.
- **Storage path (#7).** The container path is now fixed. Existing installs on
  another path need a migration note for stored `file://` URIs.
  `BIZ_TRUSTED_PROXIES` is unset by default, which trusts the Docker bridges,
  and preflight doesn't check it.

### Minor follow-ups

- `read_template` raises a raw AttributeError or TypeError on some malformed
  schemas, not a CLI error.
- The backup mount check refuses one directory reached by two spellings.

## 2026-11-20 Receptionist shadow mode

- HIVE defaults to shadow mode, with the receptionist and on-appliance
  Ollama. API and worker take the same mode from Compose.
- The dispatch guard blocks gated and composite effects even when replaying
  prior approvals. Suppressions are audited, with recipient details when
  present, and linked to workflow evidence. Staff magic-link delivery is also
  suppressed. Tasks without send evidence stay open.
- Fake-provider tests verify inbound classification and a saved draft with
  zero outbound sends. A crash before recording the suppression can replay
  without making a provider call.

## 2026-11-20 Compose configuration and ingress

- The API and worker share a durable, restricted document bind mount and use
  the same adapter configuration. Backups check the installed bind against the
  configured host source. Installed container images and base images have
  multi-platform digest pins.
- The owner listener is loopback-only for Tailscale Serve. The Cloudflare
  profile attaches only to its dedicated gateway, which forwards the two
  inbound intake POST routes. The CI smoke checks both origins using fake
  providers and recreates the API container to verify storage persistence.
- The offline preflight verifies composition, policy, active adapter settings,
  database topology, storage and public bridge selection without starting
  services or printing configured values.

## 2026-11-20 Backup and recovery

- The backup command covers `biz`, `biz_dbos`, `docuseal`, local documents and
  DocuSeal files. Capture requires a quiesced Compose install. The job verifies a
  byte-for-byte download before retention, pins the verified generation during
  retention, and checks that its snapshot ID remains available before reporting success.
- The clean-target command restores the same data at the original absolute
  document path. Operators recover deployment settings and credentials from
  their separate off-box records.
- The disposable Docker/PostgreSQL/DBOS and restic drill recovered the pending
  approval, in-flight workflow, sealed audit chain and both file stores. After
  approval and replay, the fake mail adapter logged one call total. The quiesced
  recovery point was 7.42 s old at simulated loss. Verified recovery and replay
  took 30.85 s. The fixture used local restic and no live provider credentials.

## 2026-11-16: one line again (PR #3 merged into the working branch)

`main` had PR #4. Two lines had grown apart from it: this branch (owner decisions, review
fixes, sender verification, audit chain) and draft PR #3 `codex/reliability-integration`
(the 2026-11-09 retry, opt-out, budget, tax and payment fixes that never reached `main`,
plus its own hardening of pause, edits, metrics and evaluation). This merge joins them.
PR #3 is now contained in this branch.

### Decisions made (check these)

- **Where the two lines did the same job differently, one design was kept:**
  - **Evaluation: PR #3's.** Its harness, `biz eval` options (`--json`, `--output`,
    `--gate`), dataset metadata in `_task.yaml` and `numeric_min` checks replace this
    branch's gate report and check types (`any_of`, `not_equal`, `not_contains`,
    `min`/`max`), which no case used. Synthetic, unreviewed sets can pass the technical
    gate but can't claim readiness, which is what the plan wants.
  - **Edit version: PR #3's.** `version` is required on `POST /v1/approvals/{id}/edit`
    (this branch had it optional). The console sends the version the editor loaded and
    keeps unsaved changes on a conflict. Deploy the API and console together.
  - **Pause locking: both, on one lock.** Pause and resume take one advisory lock
    exclusively. Approvals and dispatches take it shared without waiting (`control.admit`),
    after their row and budget locks, and hold it to commit. This branch's waiting lock
    for approvals is gone: it made a pause wait behind an approval that was itself
    waiting on a row. Event times still come from the database clock (this branch).
    Approving a suggestion while paused is refused (this branch).
- **The audit chain migration is now `0022`,** after PR #3's `0021` (which reconciles the
  two historical `0020` layouts). Nothing had been deployed with the old number.
- **The reply-handling held-out set (57 cases) now follows PR #3's dataset format** and
  is covered by its production-contract test, like the other three folders.
- Statements in the two entries below that this supersedes: "the field is optional in
  the API", the `biz eval` exit-code and check-type description, and "migration `0021`"
  for the audit chain.

### Checks

Ruff, format, mypy, `biz doctor` for both apps, the full Python suite, web lint,
typecheck and build, and the browser acceptance test all pass on the merged code.

## 2026-11-13: owner decisions, review fixes, eval gate, sender verification

The owner approved the three open decisions and the mail port change.

### Decisions made (check these)

- **Cosmetic edits keep the promotion streak.** An approval extends it when every edit
  since the draft is a correction tagged cosmetic. The role's own rewrites, unattributed
  edits and untagged, factual or policy corrections still reset it.
- **Edits name the version they change.** `POST /v1/approvals/{id}/edit` takes
  `version`; a stale one is a 409. The field is optional in the API so older clients
  still work; the console always sends it.
- **Complaints, refund and billing questions, and failed earlier work are
  `service_request`.** The triage prompt now says so, matching the test set's labels.
- **Kill switch review fixes** (a fresh-eyes review of PR #4 found four defects, each
  proven by a failing test, now in `tests/invariants/test_kill_switch_races.py`):
  - The pause state is the newest event by the database clock, written under an
    exclusive advisory lock. Before, the highest uuid7 id won, so a pause from a machine
    whose clock was behind, or two events in one millisecond, could sort the wrong way.
  - Every approval path takes the same lock shared and refuses while paused, so a pause
    and an approval can't interleave. Approving a suggestion while paused was possible
    and is now refused.
  - A tick that started paused raises no missed-schedule alerts, even if the owner
    resumes during it.
  - A pause now waits for approvals already in progress to commit (normally
    milliseconds).
- **`biz eval` reports the promotion gate.** It prints passed, total, pass rate and a
  verdict (at least 95% of at least 50 cases, set per task in `_task.yaml`). It exits 0
  only when the gate passes, so the tuning folders (under 50 cases) always exit 1. New
  check types: `any_of`, `not_equal`, `not_contains`, `min`/`max`.
- **Reply handling has a held-out set:** 57 cases (choose_slot 23, reschedule 10,
  question 9, decline 7, other 8; 10 injection attempts).
- **Sender verification (defect #3).** The mail port's `InboundMessage` gains `auth`
  (DMARC, SPF and DKIM results). A sender is verified only on a DMARC pass for their own
  From domain. The Microsoft 365 adapter trusts only the topmost `Authentication-Results`
  header carrying `BIZ_M365_AUTHSERV_ID`; with that unset, nothing is verified. Intake
  passes the verdict into reply handling. Unverified senders are still flagged and the
  owner still confirms every booking.
- **Overdue reminders never pile up.** Each poll publishes at most one reminder per
  invoice, the latest step now due; steps that came due unseen (a pause, a stopped
  worker) are skipped, not caught up. Nothing is published while paused. The reviewer
  suspected this; it was real.
- **Deploys no longer strand waiting runs.** DBOS 3.4 recovers only workflows whose
  application version matches, and by default the version is a hash of the workflow
  source, so any deploy touching the runner left every run waiting on an approval stuck
  for good (the reviewer suspected this for pauses; it applied to every deploy). The
  worker now pins `application_version` to `WORKFLOW_VERSION` ("1", overridable with
  `BIZ_WORKFLOW_VERSION`). Bump it only when the SOP workflow's step sequence changes in
  a way an in-flight run can't replay, and drain waiting runs before that deploy.
  - **The first deploy of this change** still meets runs started under the old hashed
    version. Before deploying, check for waiting runs; if any exist, set
    `BIZ_WORKFLOW_VERSION` to the old version name (in the DBOS system database's
    application versions table) for that deploy, or approve or reject them first.
- **The audit log is hash-chained** (migration `0021`). Rows are written as before, with
  no lock; each worker heartbeat seals new rows into a SHA-256 chain in its own short
  transaction. The append-only trigger allows exactly one update: sealing an unsealed row
  with nothing else changed. `biz audit verify <app>` seals, then reports changed rows,
  broken links, deleted rows, gaps, and rows left unsealed over 10 minutes; it exits 1 on
  any problem. A first design that locked on every write was rejected: it would have held
  a global lock across mail and accounting calls.
  - **Tamper window:** a row is unprotected until the next seal (one heartbeat, 60 s by
    default). Deleting rows from the end of the chain can't be detected without keeping
    a copy of the chain head somewhere else (see "Waiting on the owner").
- **Test order fix:** the production-app test left a stub DBOS client behind, which made
  in-process DBOS tests fail depending on order. It now restores it.

### Waiting on the owner

- **Exchange Online's header format.** Exchange Online may stamp `Authentication-Results`
  with no authserv-id. If so, M365 mail can never be verified as built. Choices: confirm
  Exchange removes sender-inserted copies and trust the topmost header without an id,
  verify ARC instead, or accept verification stays off. Needs one real message header
  from HIVE's tenant to decide.
- New enquiries (not replies) carry no sender verdict, and meeting offers still go to the
  unverified address. Changing that touches sending.
- `reply.received/v1` does not declare `sender_verified` in its schema.
- **Where to keep the audit chain head** so truncation is detectable: for example in the
  daily brief to the owner, or an off-box backup. `biz audit verify` prints it.

### Not done yet

- **Unproven review suspicion:** `TRUNCATE` is not blocked on append-only tables.
- No local or cloud model has been scored on the test sets.

## 2026-11-12: Claude branch integration and reliability review

- Integrated `claude/zen-edison-rurxg7` (`b47f688`) with
  `claude/nifty-lamport-ixolby` (`474c3c2`), preserving controls/corrections and the
  older retry, alert, opt-out, budget, tax and payment fixes. M7–M9 stay frozen.
- Pause transitions now serialize and use strictly increasing event timestamps.
  Dispatch and approval mutations coordinate with transitions, after blocking
  preflight. Pause acknowledgement waits for already admitted transactions;
  queued actions cannot dispatch afterwards. Workflow contention rolls back
  before parking, releasing budget and operation locks.
  API transactions finish before the HTTP response, so a commit failure cannot
  acknowledge a successful transition or correction.
- Edits require the loaded version. Stale requests return 409 without overwriting
  another correction; the console retains unsaved changes for explicit review.
- Scorecard acceptance uses every proposal in its denominator. Missing or partial
  historical edit provenance remains unknown. Serious errors are unmeasured;
  demotion events are disclosed separately. No timed baseline means no time-saving
  claim. These corrections supersede the measurement limitations recorded below.
- Evaluations score complete passing cases, refuse missing/empty datasets and
  unavailable tiers, enforce exact finite confidence minima, and record reproducible
  dataset/prompt/backend metadata. Gates require outcome checks and held-out volume;
  synthetic unreviewed fixtures cannot claim deployment readiness. Added CI checks
  tying all 108 fixtures to production contracts; no actual model accuracy is claimed.
- Reconciled the historical duplicate `0020` migrations into one canonical `0020`
  plus schema-aware `0021`. Fresh and either existing layout preserve data; existing
  combined layouts are supported. Incompatible definitions roll back. Tax-dropping
  downgrade requires the explicit boolean `allow_data_loss=True`.
- Browser acceptance now covers real staff pause/owner resume, two-tab correction
  conflicts, and genuinely missing metric baselines/legacy history, using fake ports
  and disposable services.

Upgrade/API notes, exact acknowledgement semantics and remaining business gates:
[Reliability integration](RELIABILITY_INTEGRATION.md).

Validation: the combined Python suite passes **702 tests**. Ruff, formatting,
mypy and both composition doctors pass. The production frontend build and real
Chromium flow pass, including staff permissions, concurrent edits and genuinely
unmeasured metrics. All model checks use fakes; real model/business gates remain
unproven. Packaged API/worker/web acceptance is also exercised by PR CI.

## 2026-11-12 (later): plan v2.1, kill switch, corrections, metrics

PRs #1 (container packaging and smoke checks) and #2 (owner console) were merged to
`main` at the owner's request; this work sits on top of them.

### Decisions made (check these)

- **`docs/PLAN.md` now sets the build order.** It is the owner's v2 plan reconciled with
  the repo. SPEC milestones M7 to M9 are frozen until its Stage 2 gate passes.
- **Kill switch** (`kernel/biz_kernel/control`, migration `0020`). One control pauses
  every role. While paused: the heartbeat starts no role and wake-ups stay pending; a
  running SOP parks before its next step (run status `paused`); no `external` or `money`
  tool runs, not even one replaying an approval (`Paused` is raised, and the API answers
  409); nothing can be approved. Rejecting and editing still work.
  - **Inbound work is still collected while paused** (pollers and webhooks keep running),
    because mail older than the look-back window would otherwise be lost. Nothing leaves.
  - **Anyone signed in may pause; only the owner may resume.** `biz pause` and
    `biz resume` do the same from the command line when the web app is down.
  - Parked runs are woken by the first heartbeat after the resume, so a resume takes up
    to one tick (60 seconds by default) to take effect.
  - Missed-schedule alerts are not raised while paused.
  - Pause events are append-only; the newest row is the state.
- **Corrections** (`approval_corrections`, migration `0020`, append-only). An edit to a
  proposal by anyone but the proposing role stores the draft, the edit, a reason and a
  severity (`cosmetic`, `factual` or `policy`). `POST /v1/approvals/{id}/edit` takes the
  optional `reason` and `severity`; `GET /v1/corrections` lists them. An untagged edit
  counts as an error. A correction can't be re-tagged later.
  - **Autonomy promotion is unchanged:** any edit still breaks the approved-unchanged
    streak, including a cosmetic one. Letting cosmetic edits count toward promotion is a
    policy change for the owner to decide.
- **Metrics** (`kernel/biz_kernel/metrics`, `GET /v1/metrics`, `biz metrics <app>`). The
  six measures in the plan, read-only. Unmeasured numbers are null, never 0. Weaker than
  their definitions today: the level shown is the stored one, not the effective one;
  tasks count as completed only through a finished SOP run; serious errors are the
  demotions recorded in the audit log.
  - Time saved needs `metrics.baseline_minutes` and `review_minutes_per_approval` in
    `policy.yaml`. Demo has invented values; HIVE's is commented out.

### Waiting on the owner

- Time yourself on about 20 tasks and set HIVE's `metrics:` section.
- Should cosmetic-only edits count toward autonomy promotion?
- Still open from the plan: sender verification (a mail port change), hash-chained audit.

- **Owner console** now has the kill switch on every page (a banner while paused, approve
  disabled), an edit form that requires a reason and a severity, and a scorecard page
  with recent corrections. The browser acceptance test covers all three against the real
  API. Not checked against the real backend: the staff view of pause and resume (the
  test seeds only an owner) and the "not measured yet" display (stubbed).
- **Receptionist test set (synthetic).** `roles/receptionist/tests/eval/`: triage has 30
  tuning cases and 57 held-out cases (18 injection attempts between them); `handle_reply`
  has 21 tuning cases. Held-out cases are never used to tune prompts. No model has been
  run against them yet, so there are no scores.
  - Complaints, refunds and billing disputes are labelled `service_request`, because the
    triage prompt has no category for them and `other` ends in `enquiry.declined`.

### Waiting on the owner (added)

- Confirm the `service_request` label for complaints and refunds, or add a category.
- `POST /v1/approvals/{id}/edit` has no version check, so two people editing at once
  overwrite each other. Adding an expected version is an API change.

### Not done yet

- Corrections do not yet become rule suggestions or test cases (Stage 2).
- `biz eval` prints a mean partial score and has no "category X or low confidence"
  check; the gate needs the share of cases passed.
- `handle_reply` has no held-out split and `book_meeting` has no cases.

## 2026-11-12: owner console first slice

- **A working Next.js owner console replaces the web placeholder.** It provides
  passkey invitation enrolment and sign-in, the approval queue and exact action
  details, version-bound approve/reject actions, tasks and completion activity.
  Stale approvals refresh their details and require a fresh decision. The desktop
  sidebar becomes a mobile drawer, and wide tables scroll within their panels.
- **First-owner setup is a local administration command:**
  `biz owner-invite apps/demo --email owner@example.invalid --name Owner`.
  It serializes creation, refuses implicit staff promotion and additional first
  owners, commits before exposing the invitation and supports explicit
  `--reissue` recovery for an existing active owner. Audit records omit the token.
- **Task activity is an authenticated read API.** It returns task-specific
  evidence and applicable job-level events in order, excluding sibling tasks and
  unrelated jobs, matching the kernel's evidence-bound completion rules.
- **The web server proxies the private API at runtime.** It forwards an explicit
  header allowlist, preserves HttpOnly cookies, disables response caching and
  keeps untrusted action text as text. Browser mutation origin checks apply in
  both the proxy and API so requests routed directly through Caddy are covered.
- **The browser acceptance flow uses real services and virtual passkeys.** It
  creates its own Postgres/DBOS databases, starts the production API and standalone
  Next server, and uses fake ports. It verifies enrolment/login, exact approved
  contents, one execution, completion evidence, rejection, stale-version conflicts,
  repeat-request handling and logout. Its servers and databases are removed on
  exit; desktop/mobile/evidence screenshots are generated under ignored test output.
- **Deployment and CI include the web app.** Compose builds its standalone
  non-root image, serves the local console on loopback port 3000 and checks the
  proxied API. CI also runs frontend lint, fresh route type generation, type checks,
  the production build and browser acceptance. Setup and recovery are documented
  in `docs/OWNER_CONSOLE.md`.

### Validation

- Real Chromium browser acceptance passed, including a 390-pixel mobile layout.
- Frontend lint, fresh-checkout type generation/type checks and production build
  passed; independent backend and frontend review found no blocking issues.
- Focused backend checks passed for owner setup, evidence scoping and browser
  origin enforcement.
- Full Python suite: **570 passed**, including the concurrent first-owner test;
  Ruff lint/format, mypy and both composition doctors passed.
- Both Docker builds passed. The four-service stack passed real passkey enrolment,
  sign-in, HttpOnly session, mobile layout, sign-out and direct/proxied browser
  origin checks. All task containers, images, volumes and build cache were removed.

HIVE live integrations, customer/subcontractor portal, scheduling, procurement and
bank-change screens remain future work.

## 2026-11-12: demo deployment readiness

- **CI formatting blocker fixed:** `routes_approvals.py` now passes `ruff format --check`.
- **The container includes the whole Python workspace.** The Dockerfile copies
  `capabilities/`, pins uv to 0.13.6, and installs against the lockfile. The old
  dependency step that swallowed failures is removed. `.dockerignore` excludes
  local environments, caches and credentials from the build context.
- **PDF runtime dependencies ship in the image:** Pango, HarfBuzz and a font.
  An optional BuildKit `proxy_ca` secret supports dependency downloads behind a
  TLS-inspecting proxy.
- **Repeatable offline deployment check:** `deploy/smoke_demo.py` creates scratch
  databases, runs the real demo SOP with fake ports, verifies the pending approval
  has sent nothing, kills its workflow process, recovers and approves it, and
  checks task completion evidence. Replaying the completed workflow must leave
  exactly one fake mail invocation with the approved inputs. It also renders a
  PDF and checks its extracted text. Scratch databases are removed on exit.
- **CI now builds and starts the demo core.** The `docker-smoke` job checks API
  health, waits for the packaged worker's startup log and rejects restart loops,
  runs both composition doctors and the smoke script, then removes its volumes.
- **Booking test dates respect the fake calendar.** `_sent_with_slots` previously
  chose three days ahead even on a weekend. It now advances to the next weekday,
  preserving the successful-booking assertions on every day of the week.
- **Deployment instructions include a disposable demo setup and cleanup.** The
  command explicitly selects `apps/demo`, including when the caller has exported
  another `BIZ_APP_DIR`.

### Validation

- Built the application image and ran its API and worker against Postgres 16 with
  pgvector. API health returned `{"status":"ok"}`; the worker completed startup
  and did so again after an explicit container restart.
- The packaged smoke script passed PDF text extraction, approval/recovery,
  evidence-bound completion and replay checks. No scratch databases remained.
- Full suite: **544 passed** (including PDF tests), with the test suite's live
  network guard enabled.
- Ruff lint/format, mypy and `biz doctor` for demo and HIVE passed.

HIVE live integrations, the Mac mini deployment, owner web UI and backup acceptance
remain open. Compose still needs the relevant provider environment variables and
persistent storage configuration wired before enabling HIVE's real ports.
## 2026-11-09: review fixes (CI, failed runs, lost spend, opt-outs, Xero payments)

A review of M0 to M6 found four defects, each reproduced first. The owner said to fix them in this order.

### Decisions made (check these)

- **CI is green again.** `routes_approvals.py` was the one file `ruff format --check` flagged; that step had failed the last two pushes to `main`.
- **A SOP run never dies silently.** A step that raised used to leave the DBOS workflow in `ERROR` and the run `running` for good, with no alert and no retry. Now a passing fault (a provider being down) is retried after 1 minute, 10 minutes and 1 hour (`MAX_ATTEMPTS = 4`). A refusal, a bad input or missing evidence is not retried. A run that cannot go on ends as **`failed`**, raises one **`sop.failed`** alert, and leaves its task open. This replaces the old behaviour where a gate-blocked message ended the run with an `EvidenceMissing` error: it now ends `failed` with the alert.
- **A decision made before the run started waiting is seen at once**, not after the poll timeout (up to an hour).
- **A refused cloud draft still counts against the budget.** The draft step rolled back the session the router had written its cost rows into, so paid calls that failed validation left no trace. It now commits the cost before it raises.
- **One opt-out list.** comms owns it and publishes the new read tool **`comms.is_suppressed`**. Intake checks it before `text_back` and `reply`, and records every stop it takes through `comms.opt_out`. Intake keeps its own rows too, so it still works in a composition without comms. No packet schema or port interface changed.
- **Xero payments are money in only.** `list_payments` keeps `ACCRECPAYMENT` rows on `ACCREC` invoices; supplier payments and credit-note, prepayment and overpayment rows are skipped.
- **Checks:** full `pytest` green (566), `ruff check`, `ruff format --check` and `uv run mypy .` clean, `biz doctor` passes for demo and HIVE.

- **Tax: stored amounts are tax-exclusive (the owner's decision), and the tax sits beside them.** New `tax.rate_pct` in `policy.yaml` (default 0; **15 in both apps, check HIVE's**). Invoices and bills gain a `tax` amount (migration `0020`). Posting to Xero is unchanged: exclusive lines, Xero adds the tax. What is *owed* now includes it: an invoice is `paid` only at amount plus tax, and reminders, `invoice.overdue`'s `outstanding_minor`, `invoicing.receivables`, `payables.due`, the payment-run total and so the cash forecast all use the tax-inclusive figure. The approval for posting, `invoice.issued`'s `total_minor` and PO matching stay tax-exclusive. `payables.bill_record` takes an optional `tax` for a supplier whose tax differs (0 for one that charges none). A bad rate fails when the runtime starts. No packet schema or port interface changed.

- **Port interface change (approved by the owner): posting returns the accounting system's own figures.** `AccountingPort.create_invoice` and `create_bill` now return a **`PostedDocument`** (an `ExternalRef` plus `tax` and tax-inclusive `total`, both `None` if the system cannot say). The Xero adapter fills them from `TotalTax` and `Total`, on a fresh create, on a repeat (it reads the invoice back) and on a reconciled create. `invoice_post` and `bill_post` replace our figure with it, and the audit entry keeps both. So `tax.rate_pct` is only the estimate shown before posting; after posting, what is owed is Xero's number. The fake has a settable `tax_rate_pct`, and the contract suite checks the figures add up and a repeat returns the same ones.

### Waiting on the owner

- Nothing on tax: 15% is confirmed, and the tax is now read back from Xero (below).
- A failed run has no "try again" button yet: after the alert, the owner can only act by hand.
- Phone numbers are normalised differently by intake (country code added) and comms (punctuation stripped), so a comms opt-out typed in national format does not match intake's international form.

### Still open from the review (not fixed here)

- Nothing calls `comms.reconcile`, and M365 cannot report "not sent", so an uncertain send stays uncertain.
- A signed-PDF download that fails leaves the signature at `signed_pending_copy`.
- A mail message skipped by `poll_mail` is lost once the cursor moves on.
- No alerter is wired: alerts are only readable at `GET /v1/health/alerts`.
- Approval edits are not checked against the tool's schema.
- M5 and M6 have no entry points outside tests (jobs, stages, bills, milestones).

## 2026-11-09: M6 code close-out (block 1)

The owner approved the schema changes below in advance ("approve all").

### Decisions made (check these)

- **`po.issued` now carries `number` and `job_id`** (both required; `job_id` may be null). Nothing published it yet, so v1 was changed in place. The bookkeeper's new `po_recording` SOP consumes it, calls `payables.po_record`, and publishes the new **`po.recorded`** packet as its evidence (a tool step can't record evidence; only a publish step can). Procurement (M7) only has to publish `po.issued`; it never calls payables directly. `payables.po_record` also takes `total_minor` (exactly one of `total` and `total_minor`) and a null `job_id`.
- **Weekly cash forecast.** The cash capability has a poller that publishes the new **`cash.review_due`** packet once per local week (Monday-started, in `limits.day_timezone`), keyed by the week. It carries `cash.floor` from `policy.yaml` (null for none). The bookkeeper's new `cash_review` SOP reads the bank balance, receivables and payables, runs `cash.forecast`, and publishes the new **`cash.forecast_ready`** packet (the opening balance, the low point and its week). If the low point is under the floor, `cash_below_floor` (now in the bookkeeper's `escalate_when`) escalates to the owner instead. This doesn't wait for `brief.daily` (M8); the daily brief can read `cash.forecast_ready` later.
- **Floors:** demo has `cash.floor: 0` (escalate when the forecast goes negative). HIVE's is commented out for the owner, so HIVE's forecast never escalates until it is set. `cash.forecast` now accepts a null `floor`.
- **Reminder wording is per business.** It comes from `invoicing.reminder_template` (`subject` and `body`, either optional) with the fields `{lead} {reference} {amount} {currency} {due} {reminder}`. The current plain wording is the default. An unknown field, an attribute or index lookup, a format spec or empty text is refused, and both a bad template and a bad `cash.floor` fail when the runtime starts, not on the first send.
- **Every heartbeat can now also wake the bookkeeper** for the week's cash review. The demo acceptance test checks that `demo_clerk` is among the woken roles rather than the only one, and the bookkeeper e2e fixture gives the fake bank a balance.
- **Pushed** the 26 earlier commits to `origin/main`. The old `stash@{0}` (quoting work replaced by `fd480a9`) is **still there**: dropping it was blocked by the permission check, so the owner can run `git stash drop` themselves.
- **Checks:** full `pytest` green, `ruff check` clean, `uv run mypy .` clean, and `biz doctor` passes for demo and HIVE. `ruff format --check` still flags `kernel/biz_kernel/api/routes_approvals.py`, which was already unformatted before this session and is untouched.

### Waiting on the owner

- HIVE `cash.floor` (with `limits.max_daily`, still commented out).
- HIVE's own reminder wording, if the default is too plain.
- The bank-change web screen still waits on the web shell (block 5).
- Until HIVE's Xero is connected, the weekly `cash_review` run fails at `cash.bank_balance` on the Mac mini and, like any failed run, is retried on each heartbeat; set `BIZ_XERO_*` before deploying M6.

## 2026-11-07 (evening): owner's open decisions, then M6 money (invoicing, payables, cash)

The owner asked for these decisions to be made for them. Each one is below, with the reason.

### Decisions made (check these)

- **Escalation signals merged** (`49d17b2`). The `escalation.raised` packet schema already existed, so the only schema addition is the optional `signals:` key in `capability.yaml`. The "declared but not yet enforced" warning is gone.
- **Which `escalate_when` conditions a SOP is checked against** (`5e464bc`). The old skip turned off every role condition for any SOP with its own stop step, so a low-confidence pricing draft went through unchecked. Removing the skip outright broke `handle_reply`, which reads the draft's confidence itself and finishes with its own `reply.handled`. The rule now: `confidence_below` is skipped only for a draft whose confidence a later step reads; signals are skipped only in a SOP with its own escalation step (the estimator's pricing SOPs already escalate on margin themselves). Pricing drafts are checked for confidence again (new test).
- **Autonomy: policy.yaml is an upper bound** (`00d6fb4`). For a key named in `policy.yaml`, the effective level is the lower of the stored level and the configured one. Lowering the file always takes effect; demotions still stick; a promotion or owner-set level can't go above the file. Keys the file doesn't name still use the stored level.
- **#2 daily running totals built** (`901f5df`). New `limits.max_daily` (keyed like `max_amount`; a tool or decision-type key counts only that key's spend, `default` counts all) and `limits.day_timezone` (default UTC; HIVE set to `Pacific/Auckland`). The total is **business-wide**, not per role, because it guards what leaves the business in a day. A ledger (`money_spend`, migration `0019`) records every money tool call that runs; the check and the insert share an advisory lock held to commit. Over the total needs approval, or is denied when `over_limit: deny`. Demo has `max_daily: 2000`; HIVE's is commented out for the owner to set. `biz doctor` now checks money limits and the time zone.
- **mypy** (`f8fce1d`). `explicit_package_bases` plus an exclude list fixes the duplicate `conftest`; with that, only 14 test typing errors were left (not 66), and they are fixed. `uv run mypy .` is clean and CI now runs it.
- **The confidence field on the receptionist's drafts stays required.** `confidence_below` fails closed on a missing value anyway, so requiring it only makes the failure visible earlier.
- **Infinite and text money limits stay refused**, and the 2-not-3 cloud calls test stays: both are the fail-closed behaviour.
- **`autonomy_defaults` in role.yaml is now read, but it can only tighten.** For a key `policy.yaml` doesn't name, the level is the lower of the composition's `default` and the pack's own default, so a role pack can never raise trust. A key `policy.yaml` names is decided by the file. Every current pack declares 2, the same as the apps' default, so nothing changes today.
- **A budget-stopped run waits until the budget covers what it needs.** The resume reason now carries the amount (`budget-resume:<run>@<USD>`), and a wake-up made only of such reasons stays pending until `can_afford` that amount. Before, a raise too small for the stopped call woke the run and stopped it again on every heartbeat.
- **Worktrees:** all four removed (the signals branch is merged). About 1.3 GB freed.
- **M6 started, built on fakes, nothing live.**
  - **Xero adapter uses Xero's REST API over httpx, not xero-python** — this departs from CLAUDE.md's reuse list, like M365 did with msgraph-sdk. xero-python is synchronous (urllib3), our ports are async, and httpx is mocked the same way as every other port. The dependency is removed. Invoices and bills are created as **DRAFT only**, with a durable ledger (`port_xero_posts`, migration `0014`) plus Xero's `Idempotency-Key`. A create that may have reached Xero is reconciled by reference before any retry; a "sending" row under 2 minutes old is treated as in flight. It uses a Xero custom connection (client credentials); see `deploy/.env.example`.
  - **Invoicing:** payment stages per job (share of value or fixed); one invoice per reached milestone, never past the job value; due date from `invoicing.payment_terms_days` (default 20). `invoice_post` is **external, not money**: it creates a receivable draft and moves no money, so HIVE's `max_amount: 0, deny` doesn't block it. The owner still approves each one (`invoice_posting: 2`), and the posted amount must equal the stored total. A poller reconciles payments (35-day look-back, deduped by external id) into `payment.received` and marks invoices paid.
  - **Payables:** bills match a PO by number, or by supplier and total when there is no number, within `payables.match_tolerance_pct` (0 in both apps); a mismatch escalates. Matched bills post to Xero as drafts after approval.
  - **Bank details change only by verified call-back.** `bank_change_request` records the change as pending, with the phone number from our own records, never one from the request. `bank_change_confirm` applies it only when the number called matches. It is a money action with no amount, so policy sends it to the owner at every autonomy level, and an invariant test bars every role pack from listing it. Payment runs include only suppliers with verified bank details.
  - **Port interface change (additive): `AccountingPort.bank_balance()`** returns the bank accounts' total closing balance in the base currency. The Xero adapter sums the account rows of the Bank Summary report (not its total row); the fake has a settable balance; the contract suite checks it. `cash.bank_balance` exposes it, so the forecast opens at the books' balance and reconciles with Xero at week 0.
  - **Cash:** `cash.forecast` is pure arithmetic over what it is given: 13 Monday-started weeks, overdue items in week 0, a `later` total, other currencies listed rather than converted, and `cash_below_floor` when the floor is breached. `invoicing.receivables` and `payables.due` are new read tools that feed it, so no capability reads another's tables.
  - **Owner bank-change routes** (under `/v1`, owner only): `POST /payables/bank_changes` records the request and returns the number on record; `POST .../{id}/confirm` (the number called must match) stages the confirmation in the approval queue; `POST .../{id}/apply` runs it once it is approved. The approval queue only wakes SOP runs, so the apply step is what runs a standalone approved operation.
  - **Debtor sequence:** a poller publishes the new **`invoice.overdue` packet** (a new schema) once per reminder step, at `invoicing.reminder_days` past due (default 7, 14 and 30). The bookkeeper's `debtor_reminder` drafts a plain reminder (`invoicing.reminder_draft`, no model) and sends it through comms' gate. The owner approves each one (`debtor_reminder_sending: 2`). With no contact email it escalates (`no_contact_email`). Payments are polled before reminders, so an invoice paid since the last poll isn't chased.
  - **Bookkeeper role** (both apps): `milestone_invoicing`, `bill_matching` and `debtor_reminder`. It may not touch bank changes.
  - Migrations `0014`-`0016` were empty stubs that were never deployed, so they were filled in place rather than adding new revisions.
- **Checks:** full `pytest` green, `ruff` clean, `uv run mypy .` clean, `biz doctor` passes for demo and HIVE. Nothing pushed.

### Waiting on the owner

- **HIVE's Xero:** create a custom connection and set `BIZ_XERO_*`. Confirm the sales (200) and purchases (300) account codes. Tax uses each account's default; `LineItem.tax_rate` is not sent.
- **HIVE `limits.max_daily`** (commented out) and a cash floor.
- **M6 acceptance, not done yet:**
  - Reminder wording is a fixed, plain template in the capability; adjust it if HIVE wants its own voice.
  - The bank balance is in Xero's base currency, so a forecast in another currency must be given its own opening balance.
  - No SOP runs the forecast yet (no trigger packet; `brief.daily` is M8).
  - POs reach payables only through `payables.po_record`: `po.issued` has no PO number, so procurement (M7) should call the tool or the schema needs a `number`.
  - The owner routes for bank changes exist, but there is no web screen for them yet.


## 2026-11-07: kernel review fixes (before M6 money code)

### Decisions made (check these)

- **Bad money values are denied** (#1): an amount or a configured limit that is negative, NaN, ±inf, a string or a bool is a `Deny`, not an approval. That covers an infinite limit and a string limit like `"500"`. A draft tool that wraps a money tool used to come back as Allow; it now takes the strictest inner gate.
- **Budgets can't overshoot** (#3): each charge takes a per-role advisory lock and checks the new amount. The registry runs a cost check before a paid tool, charges up front and refunds on failure. Before a cloud call, the router estimates the cost from that task's priciest call this month. Free local calls are no longer recorded. `test_router_budget` now expects 2 cloud calls, not 3.
- **Budget-stopped runs** (#6) get the new run status `budget_stopped` instead of hanging in `running`. Their wake-up stays pending, and they resume once the limit is raised. `BudgetExceeded` now survives pickling, which DBOS needs.
- **Approver edits keep the idempotency key** (#4). Every new version keeps the original key, and an edit still sends the run back to waiting.
- **Approval links** (additive): approvals carry their run, task and job IDs. New read routes: `GET /v1/approvals/{id}` and `GET /v1/tasks/{id}`. No packet schema changed.
- **Mail in production** (#8a): `api/main.py` now builds the runtime first and passes its mail port to `create_app`. Before this, magic-link login returned 503 in production.
- **Evidence rules merge to the strictest** (#8b): rules are combined, not overwritten. Conflicting declarations fail `biz load` and `biz doctor`.
- **Configured autonomy levels survive** (#7): the first approval used to write a level-1 row that overrode `policy.yaml`, which would have pinned a configured level 3 or 4 down to 1 (latent for HIVE). `autonomy_levels.level` is now nullable (migration `0018`).
- **`escalate_when` is enforced** (#5, `d51d863`): `confidence_below: N` is checked on draft outputs, and missing or bad confidence escalates. A match ends the run as escalated with the task left open, through the existing stop-step path. The loader and doctor reject unknown conditions. A role with `confidence_below` must require `confidence` in every draft schema, so `book_meeting` and `handle_request` gained it. Signal conditions (the estimator's `margin_below_policy` and `unknown_trade_item`) load with a "declared but not yet enforced" warning.
- **Test Postgres is deleted at exit** (`712eea0`): each `pytest` run had left a `bizpg-*` folder of 100-900 MB in TMPDIR. 258 of them (36 GB) filled the disk.
- **Checks on the merge:** `pytest` and `ruff` pass, `mypy kernel/biz_kernel capabilities ports` is clean, and `biz doctor` passes for both apps.

### Waiting on the owner

- **#2: daily running totals for money limits.** A new policy concept, not built.
- **Escalation signals** (branch `worktree-agent-ad3448cd501d446e5`, commit `49d17b2`, not merged): adds a `signals:` key in `capability.yaml`, quoting emitting signals, and a new `escalation.raised` packet that the kernel publishes. These are schema additions, so they need approval. Even once merged, the hook skips SOPs that already have a stop step or publish `escalation.raised`, which includes the estimator's. The estimator signals would still not fire until that is resolved.
- **Stored vs configured autonomy:** an owner-set or promoted level in the DB still beats a later `policy.yaml` edit for the same key.
- **`autonomy_defaults` in role.yaml** is never read anywhere.
- **A raised budget that still can't cover the next call:** the run wakes and stops again on every heartbeat until it can.
- **`uv run mypy .` fails** on the duplicate module `conftest` (root and `kernel/tests`); it did before this session too. Checking `tests/` as well shows 66 errors in 18 test files that already existed. Fixing it needs a mypy config change.

## 2026-11-06 to 11-07: M4-M5 review fixes, cloud fixes, merge

### Decisions made (check these)

- **Quoting costs come only from the price book** (`fd480a9`). A cost the caller supplies for a price-book line is ignored with a `cost_override_ignored` warning. Price overrides still work, with a `price_override` warning, and the margin check covers them.
- **Negative values are refused** (`negative_value`): costs, prices, discounts and contingencies, and any discount of 100% or more. Negative quantities are refused on estimates but **allowed on variations**, where they price removed work as a credit.
- **Any unpriced line makes `margin_ok` false**, so it escalates to the owner. `estimate_check` recomputes from the stored lines, and `proposal_build` refuses a superseded estimate, a superseded scope, or a failed margin re-check.
- **Intake matches replies through a published comms tool**, `comms.match_reply` (read), instead of reading `cap_comms_outbox` (`cd65c60`). On the merge, the reply-token expiry rule from `922f0f0` moved into that tool, so an expired token matches nothing and the mail becomes a new enquiry.
- **Reply threads** (`922f0f0`): tokens expire, a thread books at most once, unverified senders are flagged, and customer text is fenced in approval cards.
- **Documents** (`ea79969`): the DocuSeal ledger is keyed on the idempotency key and webhooks match by submission id, so a re-request after a decline works; a signed copy is a separate document that references the signed version; template mode is opt-in (`BIZ_DOCUSEAL_ALLOW_TEMPLATE_MODE`).
- **The stopped agent's partial quoting work** is kept in `git stash` (`stash@{0}`) rather than discarded. `fd480a9` replaces it.
- **The reviewer's proof tests** (`review3/`) were run against the merge: the 5 quoting bypasses are all blocked, and the 2 documents defects are covered by `ea79969`'s own regression tests.
- **Checks on the merge** (`942a516`): 413 passed and 1 skipped (PDF, no Pango on the Mac); mypy, ruff and `biz doctor` for both apps are clean.

### Waiting on the owner

- **Defect #3, sender verification.** It is always false today. Fixing it means adding authentication results (`Authentication-Results`) to the mail port's inbound message, which is a port interface change.
- **`SignPort` idempotency key.** Whether to add an optional `idempotency_key` to the interface. The adapter works without it.

## 2026-11-06: first build session (M0 to M3)

### Decisions made during the build (check these)

- **Money fails closed.** A money action with no configured limit needs approval at every autonomy level. A `deny` limit can't be approved past.
- **Autonomy is the strictest of the two keys.** The level is the lower of the tool's own setting and the SOP's decision type. A decision type can never loosen a tool, and inner tools are judged by their own setting.
- **Approval messages are only hints.** The staged operation's row is the source of truth. A run acts only on an approval at the current version, and edits after approval send the run back to waiting.
- **Failed heartbeats keep their work.** A failed run re-queues its packet reasons rather than dropping them. A budget-stopped role keeps its wake-up pending until the limit is raised.
- **Evidence is enforced twice:** by an ORM hook, and by a Postgres trigger on `tasks` (migration `0004`).
- **Tokens are single-use.** Magic links and invites can't be replayed (`auth_used_tokens`, migration `0002`).
- **Gated tools must be idempotent.** `build_runtime` refuses any `external` or `money` tool without an `idempotency_key`.
- **No live network in tests.** The root `conftest.py` blocks every non-Unix-socket connection.
- **M365 uses Graph REST over httpx, not `msgraph-sdk`.** It is easier to mock and lighter. Bookings use Graph `transactionId` for idempotency.
- **New port contract: `CalendarPort`** (`free_slots`, `book`). No existing port interface was changed.
- **One webhook contract.** Ports parse `{"form", "headers", "url"}`. Twilio signatures are checked against `BIZ_TWILIO_WEBHOOK_URL`, the public URL, because the URL behind the proxy differs.
- **HIVE's composition drops the M0 `demo_clerk` placeholder** and runs the receptionist with real port names (`telephony_twilio`, `mail_m365`, `model_ollama`, `model_claude`).
- **Public routes only under `/webhooks/*`.** Telephony and form are at `/webhooks/telephony` and `/webhooks/form`; `/v1` stays private (Tailscale only).
- **Inbound contacts are rung 0 (unverified).** Enquiries never link to an existing party by a claimed email or phone.
- **Only a missed call gets the text-back,** at most once per number per 24 hours. Inbound SMS goes to triage.
- **The receptionist offers meeting slots but doesn't book yet.** Booking needs the customer's reply, which comes once comms reads replies.
- **The receptionist sends through comms.** Every reply passes the gate and opt-outs. The approver sees the exact to, subject and body, and `comms.send` refuses any mismatch.
- **Send ledgers are durable** (`port_twilio_sends`, `port_m365_sends`). A send that was claimed but not finished is treated as uncertain and never resent blindly.

### Waiting on the owner

- **Trusted proxies for rate limiting** default to loopback plus private ranges, which suits Caddy in Docker. Set `BIZ_TRUSTED_PROXIES` to narrow it.
- **Missed-call text-back autonomy for HIVE.** It is at level 2 now, so the owner approves each SMS. Raise it to 3 in `apps/hive/policy.yaml` for an instant templated text-back.
- **Real HIVE material** for `apps/hive/memory/` (offer, voice samples, past jobs). The files there are placeholders.
- **Local model choice.** Ollama isn't installed on this dev box. Run `biz eval <task> --tier shadow` on the Mac mini.
- **Claude prices** in `ports/model_claude/biz_port_model_claude/config.py` are placeholders.
- **Microsoft 365 or Google Workspace** (a spec open question). M365 is built; Google isn't.
- **Business time zone** for working hours (`BIZ_M365_TZ`).

### Not done yet

- Mac mini deploy and backups. The compose stack has not been run: there is no Docker on the dev box.
- **Reply handling is subject-token only:** replies are matched by the `[ref:...]` token in the subject (the mail port exposes no In-Reply-To/References), so a customer who rewrites the subject starts a new enquiry.
- **A gate-blocked reply ends the run with `EvidenceMissing`,** so the task stays open for the owner, rather than completing with a `message.blocked` packet.
- **Web shell (`web/`)** isn't started.

## 2026-12-04 Review and merge of #18 (virtual appliance)
- Fresh-eyes review found one defect: the exported QCOW2 image (guest secrets, databases) was written 0644 during `qemu-img convert` and stayed 0644 if `qemu-img check` failed. Fixed with umask 077 around the convert; tests/test_virtual_appliance_export_private.py proves it.
- Merged to main as a8f9ccb. Checks: ruff, mypy, 1294 passed / 1 skipped, biz doctor clean for demo and hive.
- Follow-ups (not blocking a private test VM): bind the console forward to 127.0.0.1 by default (it is on all interfaces; the api/model forwards cannot reach guest loopback services); regenerate the root SSH key, BIZ_SECRET_KEY and DB password on first boot of an exported image instead of shipping the builder's; send the DB password to psql on stdin; leave `.envrc` out of the bundle and keep host paths out of its manifest.
- The claude/busy-pasteur-uon2e2 sprint branch (cloud-Ollama port check, #12 console work) is superseded by main's 71b6a04 and the #17 release and is not being merged.
