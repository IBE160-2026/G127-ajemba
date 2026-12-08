---
title: 'Example Lecture and Demo Mode (story 5.1, issue #32)'
type: 'feature'
ticket: '1'
created: '2026-12-07'
status: done
baseline_revision: '6e87c7679bc4820b9aa762bd0c85474fbc04dfb3'
route: 'full'
route_source: 'auto'
risk: 'high'
review: 'thorough'
review_source: 'pinned'
lenses_ran: ['quick', 'edge-case-hunter']
review_loop_iteration: 0
context: []
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** Without a Gemini key a visitor cannot try Recall: there is no example content, and every page needs an account.

**Approach:** Load one reviewed Example Lecture (the builder's own hand hygiene deck, real stored AI output) from `example_lecture.json`, open it publicly through the same Summary, Multiple choice and Results screens, and keep its quiz progress in the server-side session.

## Boundaries & Constraints

**Always:**
- The builder reviews the exact summary, key terms and questions before `example_lecture.json` is written.
- No Gemini call, `AiCallLog`, `UploadLog`, `RateLimitState`, `Attempt` or `Answer` row from anything on the example, with or without a key.
- Works on a fresh clone with no `.env` and no key.
- The example is the only privacy exception. Other users' and missing ids keep today's behaviour (logged in: bare 404; logged out: login redirect). `for_user()` stays owner-only.
- A banner that says this is example data is on every demo page and cannot be closed.
- AI text escaped; keyboard use; 320 px.

**Never:** new quiz types, essay or fill-in content, `fresh_clone_check.ps1` and sample PDF (story 5.2), course material, separate demo templates, new JavaScript, migrations, reading `.env`, git add/commit/push.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Open demo | logged out, GET `/demo/` | redirect to the example Summary | not loaded: plain page saying to start with `python run.py` |
| Demo quiz | answer, skip, next, start again | progress in session `demo_progress`; Results show score and Review List | same refusal messages as real quiz |
| Write on example | quiz start/retry, lecture retry, anyone | bare 404 | no job queued |
| Two visitors | two sessions | independent progress | N/A |
| Upload without key | logged in | "Processing needs an API key. See the README." | nothing created or counted |
| Reload data | `load_example` twice; changed JSON | one example; changed content is replaced | invalid file: command fails, old rows stay |
| Anonymous, other lectures | every lecture, quiz, results, status and upload address | login redirect or bare 404, no lecture data | N/A |

## Decisions (builder, 2026-12-07)

- Source is lecture 15, hand-edited. Every edit is recorded in the data file: original AI text, correction, slide, reason. Corrections: the builder's list for Q2, Q3, Q4, Q5, Q6, Q8 and Q10.
- The final `example_lecture.json` is shown to the builder before it is saved.
- Banner: "Demo mode: this is example data." plus a list: only the example lecture is available; uploading your own slides needs an API key. No essay wording (deviation from AC 5, essays were cut).
- Keyless "Try again" and "Make my questions" on real lectures stay as they are.
- The example is not listed in My lectures; the empty list links to the demo.
- Title: "Hand hygiene (example lecture)".
- The example is identified by the `is_example` field (with no owner), never by id.
- It can never be edited, deleted, retried or have an AI job queued, by anyone. `load_example` is its only writer.
- The data file names no person and no HPR number; reviewer is "registered nurse".
- Options are shuffled when stored, as usual; the correct key must still point at the same text.

</frozen-after-approval>

## Code Map

- `lectures/models.py` -- `Lecture.is_example`, `example_key`, nullable `user` exist; no migration.
- `lectures/services.py` -- `get_lecture` (read door, add example), `get_lecture_for_write` (keeps rejecting examples), content queries use `X.objects.for_user(user)` and must go through the lecture instead; `answer_question`, `skip_question`, `next_question`, `start_again`, `attempt_results`, `get_quiz_page` already take `store=`; `_finished_scores` reads `Attempt` directly.
- `lectures/progress.py` -- `ProgressStore` interface; add session implementation and a `finished(quiz_id)` method.
- `lectures/views.py`, `config/views.py` -- `@login_required` on every lecture route; `_post_only` uses the write door.
- `config/test_url_access.py` -- `PUBLIC_URL_NAMES`.
- `config/middleware.py` -- `no-store` only for logged-in users.
- `run.py` -- `serve()` runs migrate, createcachetable, reap_stale.
- `templates/base.html`, `accounts/login.html`, `lectures/upload.html`, `lectures.html`, `static/css/recall.css`.
- `lectures/quiz_testing.py`, `lectures/tests.py` -- spy on `ai_client._genai_transport`; upload tests run keyless today.
- Source rows: local `db.sqlite3`, hand hygiene lecture (read-only).

## Tasks & Acceptance

**Execution:**
- [ ] `example_lecture.json` -- the reviewed content plus date, model, prompt versions, author, reviewer, review notes
- [ ] `lectures/example.py`, `lectures/management/commands/load_example.py` -- validate and load in one IMMEDIATE transaction
- [ ] `run.py` -- run `load_example` with the other preparation steps
- [ ] `lectures/progress.py` -- `SessionProgressStore`, `finished()`
- [ ] `lectures/services.py` -- example-aware read door, progress door, store chosen per lecture, jobs ignore examples, keyless upload refusal
- [ ] `lectures/views.py`, `config/views.py`, `urls.py` -- `/demo/`, "login required unless example" decorator, `no-store` on demo pages
- [ ] templates and CSS -- demo banner (one sentence plus a `<details>` list of limits), "Try the demo" link, keyless banners
- [ ] `lectures/test_demo.py` -- the story's test names, the matrix rows, escaping, banner on every demo page, no rows written, and a subprocess test: empty environment file, no key, temporary database, migrate + `load_example` + full demo walk with the Gemini transport and network blocked
- [ ] `lectures/tests.py`, `config/test_url_access.py` -- give upload tests a fake key; add `demo` as public
- [ ] `README.md`, `docs/required_readme_headings.txt` -- "Demo Mode" section; correct the "stored sample answers" sentence

**Acceptance Criteria:**
- Given `example_lecture.json`, when opened, then it holds only reviewed content of the builder's own deck, with provenance.
- Given no `.env` and no key, when `python run.py` runs on a new database, then the app starts, exactly one Example Lecture exists, and the login page shows a banner and "Try the demo".
- Given a real key, when any action runs on the example, then the AI is never called, and real uploads still work.
- Given any demo page at 320 px with keyboard only, when used, then the banner is readable, its list opens with the keyboard and nothing scrolls sideways.

## Implementation Notes

## Plan Change Log

## Review Triage Log

**2026-12-08 20:22** — Lenses: quick (Q) and edge-case-hunter (E, focused on anonymous access). E found no path to another lecture and no web path that changes the example. 17 findings, 12 distinct. All were shown to the builder before any fix.

**Builder's decisions, 2026-12-08 20:24:** patch 1 to 5 (author "the builder", no other change to the reviewed content); defer 6, 8 and 10 to `deferred-work.md`; reject 7, 9, 11 and 12.

| # | From | Finding | Verdict | Route | Evidence |
|---|------|---------|---------|----------------|----------|
| 1 | E, Q | Demo quiz stuck after the example is replaced (attempt ids collide in the session) | medium | patch | `_new` numbers per quiz, `_find` searches all quizzes; both lenses reproduced it |
| 2 | Q | Header likely scrolls sideways at 320 px for a logged-in visitor | medium | patch | `.bar` and `.bar nav` do not wrap; read from CSS, not measured |
| 3 | E, Q | `load_example` would delete an owned lecture marked `is_example` | low | patch | `example.py:118` has no owner condition; no app path makes such a row |
| 4 | E, Q | README says closing the session removes demo progress | low | patch | no session expiry setting, so the cookie lasts two weeks |
| 5 | E, Q | No `author` entry in the data file's provenance | low | patch | the plan's task lists it; only `source` mentions the builder |
| 6 | E | Cookieless demo POSTs each add a session row; expired rows are never removed | low | defer | `run.py` runs no `clearsessions`; local-only app in v1 |
| 7 | E | A refused demo POST can still create a session attempt | low | reject | own lectures behave the same way (`store.current()` runs before the check); the empty attempt is harmless |
| 8 | E | Anonymous example pages run `reap_stale()` | low | defer | it only changes rows that are already stale |
| 9 | E, Q | Two simultaneous answers in one session: the last one wins | low | reject | needs two requests at the same instant and affects only that visitor's own demo score |
| 10 | E | Open demo tab after a reload of the data gets the login page inside the quiz panel | low | defer | needs a data change while the tab is open; a page reload clears it |
| 11 | E | Keyless "Try again" and "Make my questions" fail with the generic message | low | reject | the builder had already decided to leave this as is (choice 4) |
| 12 | E | `check_summary` on the example reports every slide as broken | low | reject | a developer command; the example stores no slide text, and tests check its slide numbers are in range |

## Design Notes

The example uses the real addresses (`/lectures/<id>/…`), so there is one set of screens (AD-10). Only the door changes: example rows are readable by anyone, writable by nobody; quiz progress is not a write to the example.

## Verification

**Commands:**
- `.venv/Scripts/python manage.py test` -- expected: all pass
- `.venv/Scripts/python manage.py check` and `makemigrations --check --dry-run` -- expected: clean, no migration

**Manual checks:**
- Builder: demo flow in a browser, keyboard only and at 320 px.

## Status note

**2026-12-07 22:30** — Stopped for the night. Implementation is written, nothing is committed.

Done:
- `example_lecture.json` saved after the builder's review (lecture 15; seven questions and three summary places corrected, all under `edits`).
- Full test suite with no `.env` (`RECALL_ENV_FILE` pointing to a missing file, no `GEMINI_API_KEY`): 394 tests run, 394 passed, 0 failed.
- `manage.py check` clean and no migration needed (run before the data file was saved; no model change since).
- The builder accepted the `check_terms` change in `core/validation.py`.

Changes beyond the plan, for the reviewer:
- Older bug, also on the last commit: 41 quiz and results tests failed without a key. `QuizTestCase` now sets a fake key.
- The shuffle guard test now allows `lectures/example.py` as a second place that shuffles when storing.
- New setting `EXAMPLE_LECTURE_FILE` (default: the file in the project root).

Left to do:
1. Reviewer subagent (step 4). Show all findings to the builder before fixing anything. Not started. `status` stays `in-progress`.
2. Session log (`sesjonslogg`), not written.
3. Builder's browser test: `python run.py` (stop any older server first), then the demo with the keyboard only and at 320 px.

**2026-12-08 20:28** — Review done, findings 1 to 5 fixed, 6, 8 and 10 deferred. Full suite with no `.env`: 396 run, 396 passed. Session log written. Left: the builder's browser test and commit.

**2026-12-08 20:56** — Two findings from the builder's browser test fixed (wrong pick looked like the correct answer; no "Try the demo" on `/`). Full suite with no `.env`: 399 run, 399 passed. Details in the session log.

Not part of the commit unless the builder wants it: `_bmad-output/initiative-recall/demo-candidates.md`. `docs/refleksjonsrapport.md` was already changed before this story.
