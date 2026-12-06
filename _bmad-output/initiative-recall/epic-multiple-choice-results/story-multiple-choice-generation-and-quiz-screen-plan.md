---
title: 'Multiple choice generation and quiz screen'
type: 'feature'
ticket: '2'
created: '2026-12-06'
status: 'built'
baseline_revision: '5af44a514b44c3e85ddba7c67071502d3e83bd1b'
route: 'full'
route_source: 'auto'
risk: 'high'
review: 'thorough'
review_source: 'pinned'
lenses_ran: [quick, blind-hunter, edge-case-hunter, verification-gap]
review_loop_iteration: 0
context: ['{project-root}/_bmad-output/initiative-recall/architecture-recall/architecture-recall.md', '{project-root}/_bmad-output/initiative-recall/ux-recall/DESIGN.md', '{project-root}/_bmad-output/initiative-recall/ux-recall/EXPERIENCE.md']
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** A Ready lecture has no quiz. Questions must be made once by the AI, checked before they are stored, and shown one at a time with saved progress, without any view computing a score and without lecture text leaking into queues, logs or errors.

**Approach:** A quiz job (same claim pattern as the Summary job) makes `N_MC`=10 questions from the stored Summary Parts through `ai_client`, a pure validator checks them, and one write stores them. A Multiple choice tab (wireframe `06-quiz-multiple-choice.md`, DESIGN.md, EXPERIENCE.md, the resolved accessibility fixes A1–A12) shows them. Right or wrong comes only from `score()`; the finish card uses `score()` and `build_review_list()`.

## Boundaries & Constraints

**Always:**
1. Right/wrong and the final score come only from `core.scoring.score`; the Review List only from `build_review_list`. One question is judged by `score()` on one record. A guard test scans app code for inline scoring and for a score that is not from `score()`; a temp tree proves the guard fails on a view that scores itself.
2. `prompts/questions.md` has version + changelog, plain-language rules for a second-language reader, no double negatives or idioms. Only `core/ai_client.py` loads it.
3. Summary Parts (derived from slides) go between random-token markers with `<<`/`>>` neutralised; the prompt says marked text is data. Checked before storing: exactly `N_MC` questions, four options, one correct key (A–D), distinct options, `part_id` of a real part of this lecture, Source Reference copied from that part, no `http://`, `https://`, `www.`, `<`, `>`, `hx-` (same list as the Summary; the word HTTP is allowed). At most 2 retries, one shared `JobBudget`, busy retries stay inside `call()`.
4. The job claims the quiz first (`claimed_by`, cleared by every status change); store and fail are conditional on the claim. Quiz status: `not_made → making → ready | failed`, `failed → making` at most `RETRY_LIMIT` (3); stale `making` becomes `failed`.
5. Queue gets only the quiz id. Logs and errors carry ids and reason codes. One `AiCallLog` row per real request, from `_attempt`.
6. Every read and write goes through `for_user` managers after `get_lecture`; wrong owner and missing id give the same bare 404. AI text is printed with default escaping only (a test searches templates for `|safe`).
7. Every new test class blocks `_genai_transport`; a test checks that no test class in the new files lacks the block.
8. POST only for start, retry, answer, skip, next, start again. GET is safe. An answer is written once; the key is not in the page until the answer exists.
9. Option order (user rule, 2026-12-06): the options are shuffled once, when the questions are stored, and that order is saved (`options` and the correct key are written already shuffled). The order never changes between page loads or on a retake. A test checks it.

**Never:** Fill-in or essay tabs, the Results tab or page (story 4.3), "Report this question" (FR-22), text-size control, demo or session `ProgressStore`, regenerating a ready quiz, editing `core/scoring.py`, `core/review_list.py` or Summary rows. No `git add`, `commit` or `push`. No `.env` reading. No real Gemini call before the user says yes.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| First open | Ready lecture, no quiz | Page posts start; `not_made → making`; one job; polling card | Budget used up: message, stays `not_made` |
| Open again / retake | Quiz `ready` | Same stored questions, no job, no AI call | none |
| Good answer | 10 valid questions | One write, quiz `ready`, options shuffled once and saved in that order | none |
| Same order always | stored quiz, page loaded twice, retake | Identical option order and key each time; no new shuffle | none |
| Broken answer | 9 questions, 2 correct keys, bad `part_id`, link, HTML | Retry ≤ 2, then `failed`, nothing stored | "We could not make the questions. Please try again." + Try again (≤ 3) |
| Old job after retry | token no longer matches | Writes nothing | silent drop |
| Answer | option picked | Saved once; right/wrong, correct option, source chip; focus on result line | Nothing picked: "Choose one answer first." |
| Second answer | same question | Refused, stored answer stays | plain message |
| Skip | question open | Saved as skipped, next question | none |
| Reload at question 4 | in-progress attempt | Resumes at 4; one open attempt per user and quiz | none |
| Last question | all done | "You finished this quiz.", score from `score()`, Review List entries | none |
| Other user, logged out | any quiz URL | Shared 404, or login redirect | none |

</frozen-after-approval>

## Code Map

- `lectures/models.py` -- add `Quiz` (lecture, type `mc`, status, `status_changed_at`, `retry_count`, `generated_with`, `claimed_by`; unique lecture+type), `Question` (quiz, summary_part PROTECT, order, text, options JSON, correct key, source_refs JSON), `Attempt` (user, quiz PROTECT, status, `current_index`, started/finished; partial unique index on `in_progress`), `Answer` (attempt, question PROTECT, value, `is_correct`, `is_skipped`; unique attempt+question). Each has `for_user` (pattern of `SummaryPart`). Migration `0007`.
- `lectures/services.py` -- reuse `get_lecture`, `get_lecture_for_write`, `ai_budget_left`, `claim_lecture`/`store_summary`/`run_summary` as the pattern. Add quiz twins: `start_quiz`, `retry_quiz`, `claim_quiz`, `store_questions`, `fail_claimed_quiz`, `run_quiz`, stale handling in `reap_stale`, answer/skip/next/finish, `quiz_results` (builds records, calls `score`, `build_review_list`). Do not change the Summary functions.
- `lectures/progress.py` (new) -- `ProgressStore` interface + `DatabaseProgressStore`; the session version belongs to epic-demo-readme.
- `core/ai_client.py` -- `QUESTIONS_SCHEMA`, `build_questions_prompt`, `generate_questions`; share the retry loop with `generate_summary` (do not change its behaviour). `load_prompt`, `neutralise`, `JobBudget`, `call`, `_attempt` stay as they are.
- `core/validation.py` -- add pure `validate_questions(output, parts, n)` and a pure option shuffle that takes a random source (so the key is not always one letter); `store_questions` calls it once and saves the shuffled order; reuse `_text`, `FORBIDDEN_FRAGMENTS`, `ValidationFailed`.
- `core/jobs.py` -- `QUIZ = "quiz"`, `quiz_job`, register in `JOBS`.
- `core/sample_responses/` -- `questions__sample-1.json` and broken ones for replay tests.
- `config/settings.py`, `.env.example` -- `N_MC` (default 10, range 1–20).
- `lectures/views.py`, `lectures/urls.py`, `config/urls.py`, `config/views.py` -- quiz page `lectures/<id>/quiz/choice/`, POST actions, `/status/quiz/<id>/` (AD-11.1). `config/test_url_access.py` walks new URLs by itself.
- `templates/lectures/quiz.html` and partials; `templates/lectures/_tabs.html` (Summary, Multiple choice; used by `summary.html`); `static/css/recall.css`, `static/js/quiz.js` (enable button, focus result line).
- `lectures/management/commands/show_quiz.py` -- prints a stored quiz with options and key for the nurse check (reads only, no AI).
- `README.md`, `docs/required_readme_headings.txt` -- "Quizzes" section; fix the line "What does not exist yet: quizzes".
- `lectures/test_summary_job.py` -- reuse `no_real_calls`, `FakeProvider`, `answer`, `lecture_with_pages`.

## Tasks & Acceptance

**Execution:**
- [ ] `core/validation.py`, `core/test_validation.py` -- `validate_questions` + shuffle; one test per bad shape -- AC 2
- [ ] `prompts/questions.md`, `core/ai_client.py`, `core/test_ai_client.py` -- prompt v1, builder, `generate_questions`, retry/budget tests -- AC 2, 3
- [ ] `lectures/models.py`, migration, `lectures/progress.py` -- tables and store -- AC 1, 6, 7
- [ ] `lectures/services.py`, `core/jobs.py`, `config/settings.py` -- start, claim, store, retry, stale, answer, skip, finish -- AC 1, 2, 5, 6, 7
- [ ] `lectures/views.py`, urls, templates, CSS, JS -- the screen per wireframe 06 -- AC 4, 5, 7, 8
- [ ] `lectures/test_quiz_*.py` -- the story's nine tests plus: `test_option_order_saved_once_and_stable` (same order after two page loads and after a retake; key still points at the right option), claim test, no text in queue/logs/errors, one `AiCallLog` row per request, escaping, no-real-calls guard, scoring guard -- all ACs
- [ ] `README.md`, headings file, `show_quiz` command -- AC 9

**Acceptance Criteria:**
- Given the story's AC 1–9 and rules 1–7 above, when `.venv/Scripts/python manage.py test` runs, then everything passes with no network.
- Given 10 stored questions, when the nurse check runs, then `show_quiz` prints all ten with options and key.

## Implementation Notes

Implemented directly (no coding subagent; the user asked for subagents on review only). Full suite after the review patches: 333 tests OK. Real run (user-approved, cap 12): lecture 15 of tester4, 1 request, quiz ready, 10 questions stored; migration 0007 applied to `db.sqlite3`. Added beyond the plan: `lectures/quiz_testing.py`, `show_quiz`, `NoRealCallsMixin` in `core/test_validation.py`.

## Plan Change Log

## Review Triage Log

Pass 1, lenses: quick, blind-hunter, edge-case-hunter, verification-gap (four reviewer subagents, same model). 33 findings after merging duplicates: 0 high, 8 medium, 14 low, 4 false, 1 maybe-false, 6 rejected as intended or pre-existing. Patched in one pass; no intent_gap or bad_plan. Full suite after the patches: see Implementation Notes.

| # | Verdict | Route | Finding and evidence |
|---|---|---|---|
| 1 | medium | patch | `isdigit()` guarded `int()` in `quiz_response` (`?q=`) and `_question_id`; `"²"` or 5000 digits gave a 500. Now `_plain_number` (ASCII, at most 9 digits); test added. (4 lenses) |
| 2 | low | patch | "into 10 questions" was fixed text while `N_MC` is 1 to 20. Now `n_questions` from settings; test added. |
| 3 | medium | patch | Two "Start again" clicks: second `Attempt.create` hit the partial unique index and gave a 500. `start_again` now catches `IntegrityError` and reads the open attempt; test added. |
| 4 | low | reject | `start_again` mid-attempt finishes the open attempt: that is AD-18.5. Only the owner's own data; a guard would be new behaviour. |
| 5 | medium | defer | `Attempt.quiz` and `Answer.question` are PROTECT (AD-18.2), so deleting a lecture with attempts raises `ProtectedError`. Intended; no delete exists yet. Entry in deferred-work.md for epic-delete-report. |
| 6 | low | reject | Plan Code Map said `Question.summary_part` PROTECT; code uses CASCADE on purpose: PROTECT would block deleting any lecture with a quiz, even with no attempts. AD-18.2 names only Answer, Attempt and Report. |
| 7 | low | reject (false) | htmx redirect on a non-ready lecture: no allowed change leaves `ready` (`ALLOWED_CHANGES`), so the case cannot happen. |
| 8 | low | reject | An htmx 404 is not swapped, so a stale foreign question id shows nothing. Needs a forged id; the fix is a new handler. |
| 9 | false | reject | `IndexError` on a ready quiz with no questions: `store_questions` writes status and rows in one transaction and the count is validated to `N_MC` (at least 1). |
| 10 | false | reject | Language not `en`/`nb`: it is stored from the validated Summary. |
| 11 | medium | reject (intended) | `hx-trigger="load"` starts generation when the page opens. That is the plan's decision 3 (approved) and AC 1; GET itself writes nothing (test). The budget is checked first and a refusal removes the trigger (test). |
| 12 | low | reject | Plan names `core/test_ai_client.py`; the retry and budget tests live in `lectures/test_quiz_generation.py` because they need the database. Coverage is the same. |
| 13 | low | defer | A job lost after commit (queue down) leaves `making` until the 10 minute reaper. Same as the Summary job (pre-existing pattern). |
| 14 | low | reject | `reap_stale` can fail a very slow job: that is the stale rule of AD-3.7, the same for lectures. |
| 15 | false | reject | `SourceRef(())` crash: the Summary validator guarantees at least one slide per part, and `SourceRef` is a plain dataclass. |
| 16 | low | reject | Skip is two writes (answer, index). A double click shows a message but the state is right; a crash between them leaves an answered question with a Next button. |
| 17 | low | reject | A skipped question hides the key. Decided in the plan; the part is in the Review List. |
| 18 | medium | patch | `quiz.js` checked `event.target.id` after an `outerHTML` swap and skipped focus whenever polling existed, so focus could be lost after Try again. Now focus is skipped only for a poll request that still polls. |
| 19 | maybe-false | defer | Skip button has `hx-post` inside a form with `hx-post`; could send two requests. htmx cancels the form submit for a button with its own `hx-post`, but no JS test exists. Settled by one click test in a real browser (deferred-work.md). |
| 20 | low | patch | Weak assertion on the wrong-answer wording. It now reads the result line only. |
| 21 | low | patch | Guard did not scan templates. `find_template_scoring` added, with a failing example. Comparing through other names stays uncaught (accepted). |
| 22 | low | reject | `show_quiz` is not owner-scoped: it is a command the builder runs locally; no request or user exists there. |
| 23 | medium | patch | `skip_question` wrote `is_correct=False` as a literal. Now `score()` decides it (a skip is wrong). |
| 24 | low | reject | A few writes use plain managers (`get_or_create`, status updates). They run after `get_lecture` proved ownership; no leak found. |
| 25 | low | patch | Rule 7 was guarded only for `lectures/test_quiz_*.py`. The three new core test classes now block the provider through `NoRealCallsMixin`, and the guard checks it. |
| 26 | low | reject | Plan deviations: broken samples written in tests, second `FakeProvider` in `quiz_testing.py`. No effect on behaviour. |
| 27 | low | patch | "Try again" was shown at 3 retries. Now a plain message instead; test added. |
| 28 | medium | patch | Session log missing (CLAUDE.md). Written at the end of the run. |
| 29 | medium | patch | `N_MC` untested as a setting. Test with `N_MC=5` added (prompt says 5, 10-question answer refused). |
| 30 | medium | patch | Heading and key terms of a part were not tested for marker forging. Test added. |
| 31 | low | reject | Validator does not enforce "no all of the above". Prompt-level rule; quality is the nurse check. |
| 32 | low | reject | No test for the `N_MC` range check (needs a settings reload or subprocess). |
| 33 | low | reject | `show_quiz` and README wording nits from the quick lens; no defect. |

## Design Notes

**Wireframe followed:** `06-quiz-multiple-choice.md`: "Question N of 10" text, fieldset+legend, "Check answer" disabled until a choice with "Choose one answer first.", "Not correct yet." / "Correct.", "Your answer" / "Correct answer" with SVG icons and words, source chip ("Slides 12 to 15", name includes part heading, ≥ 44px), "Skip question", Back link (read-only), no timer, no bar, last button "See your results" becomes the finish card. Accessibility: border-control 2px, min-heights, 16px meta, focus to the result line with no live region, one URL and one `<title>` per tab, AI notice.

**Left out:** Fill in the gaps and Essay tabs (cut 25 Nov); Results tab and "Start again" on it (story 4.3; a plain "Start again" button sits on the finish card so retake can be tested); "Report this question"; text-size control, Menu and phone top bar (epic-polish); tab arrow-key pattern (the tabs are page links with `aria-current`, because each tab is its own URL); "Back to your question" link on the Summary; one-sentence reason (no field in AD-17); a read-only Back view of a skipped question shows no key.

**Approved decision (2026-12-06):** the options are shuffled once, when the questions are stored, and that order is saved (`options` JSON and the correct key are written already shuffled). The order never changes between page loads or on a retake; a test proves it.

**Decisions to confirm:** the finish card shows score and Review List as a stand-in until 4.3; the question links to its part and copies the part's Source Reference (the model never writes slide numbers); the first open posts start by itself (htmx load) with a visible button as fallback.

## Verification

**Commands:**
- `.venv/Scripts/python manage.py test` -- expected: all pass, including the earlier 4.1 suite
- `.venv/Scripts/python manage.py makemigrations --check` -- expected: no changes

**Manual checks:** after the user's yes for real calls: one quiz from the user's own test lecture; show all ten with options and key.
