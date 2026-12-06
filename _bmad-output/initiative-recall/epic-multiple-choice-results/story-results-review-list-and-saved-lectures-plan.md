---
title: 'Results, Review List and saved lectures'
type: 'feature'
ticket: '3'
created: '2026-12-06'
status: done
baseline_revision: 'b91ba4854e6378e445c99cf2fa162c43412d012e'
route: 'full'
route_source: 'auto'
risk: 'medium'
review: 'quick'
review_source: 'pinned'
lenses_ran: [quick]
review_loop_iteration: 0
context: ['{project-root}/_bmad-output/initiative-recall/architecture-recall/architecture-recall.md', '{project-root}/_bmad-output/initiative-recall/ux-recall/DESIGN.md', '{project-root}/_bmad-output/initiative-recall/ux-recall/EXPERIENCE.md']
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** After the last question the student only sees a small finish card. There is no results page with each answer, My lectures shows only a status, and the direct quiz link planned for it in 4.2 is missing.

**Approach:** A Results page (`/lectures/<id>/results/`, a Results tab) shows the score from `score()`, one row per question, the Review List from `build_review_list()` and past attempts. "Start again" there uses the stored questions. Each Ready row in My lectures shows the latest result and a link to the quiz. No AI call, no change to scoring code.

## Boundaries & Constraints

**Always:**
1. Right/wrong and totals only from `core.scoring.score`; the Review List only from `core.review_list.build_review_list`. The existing scoring guard test must still pass and also scan the new template and service code.
2. Owner only, through `for_user` managers after `get_lecture`; wrong owner and missing id give the same bare 404. POST only for Start again (owner check before method check, as in `_post_only`).
3. AI text (question, options, heading, lecture title) printed with default escaping only; no `|safe`.
4. Keyboard use: all links and buttons reachable, visible focus, results heading takes focus on load; 320 px width, no sideways scroll; icons come with words; button names are unique and start with the visible text.
5. Every new test class blocks `_genai_transport` and the no-real-call guard covers the new files. A test makes `ai_client` raise on any call and opens My lectures, Summary, quiz and Results.
6. A GET writes nothing. Start again is two steps that already exist (`start_again`): finish the open attempt, open a new one at question 1.

**Never:** Edit `core/scoring.py`, `core/review_list.py`, `core/types.py`, answers or Summary rows. Fill-in or essay results, delete, text-size control, "Report this question", per-attempt detail pages, any real Gemini call. No `git add`, `commit` or `push`. No `.env` reading.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Finished attempt | 7 right of 10 | "7 of 10"; per question: right/wrong/skipped, your answer, correct answer, slides; Review List | none |
| Several wrong in one part | 3 wrong, same part | one Review List entry linked to `#part-N` | none |
| All right | 10 of 10 | message "You answered everything correctly. There is nothing to review." | none |
| Skipped / unvisited | skipped or not reached | counted wrong; shown "Skipped" / "Not answered"; in Review List | none |
| No finished attempt | quiz ready or not made | "You have not taken a quiz yet." with link to the quiz | none |
| Start again | results page, POST | open attempt finished if any, new attempt, redirect to quiz question 1; same questions, no job, no AI | double click: second click reads the open attempt (existing) |
| Last question | Next on question 10 | attempt finished, redirect to Results | none |
| Other user, missing id, logged out | any results URL | shared 404 / login redirect | none |
| My lectures row | Ready + finished attempt | "Latest quiz: Multiple choice, 7 of 10" and "Open quiz, {title}" link | none |
| My lectures row | Ready, no attempt / not Ready | Ready: "No quiz taken yet" + quiz link; others: no link | none |

</frozen-after-approval>

## Code Map

- `lectures/services.py` -- add `attempt_results(user, lecture_id)` (latest finished attempt: `score()`, per-question rows, `build_review_list()`, reusing `_record`, `_slides_for`, `format_slides`) and `lecture_latest_results(user, lectures)` (one pass for all rows; same `score()` per finished attempt). `quiz_results` stays for the quiz page. `start_again`, `_ready_quiz`, `DatabaseProgressStore` are reused as they are.
- `lectures/progress.py` -- only if a finished-attempts read is missing; reads go through `Attempt.objects.for_user`.
- `lectures/views.py`, `lectures/urls.py` -- `quiz_results` GET and a results POST (`results_again`) at `<id>/results/` and `<id>/results/again/`; `quiz_response` redirects a finished attempt to Results (`HX-Redirect` for htmx).
- `config/views.py`, `templates/lectures.html`, `templates/lectures/_status_row.html` -- the row gets the latest result and quiz link; `lecture_status?row=1` passes the same context so polling keeps them.
- `templates/lectures/results.html` (new), `templates/lectures/_tabs.html` (Results tab), `templates/lectures/_quiz_panel.html` (finish card removed; "See your results" ends at Results), `static/css/recall.css`.
- `lectures/test_results.py` (new), `lectures/test_quiz_screen.py` (finish-card tests updated), `config/test_url_access.py` (walks new URLs by itself), `lectures/quiz_testing.py`, `lectures/test_summary_job.py` (reuse helpers).
- `README.md`, `docs/required_readme_headings.txt`, `config/tests.py` (readme headings test) -- "Results and saved lectures".

## Tasks & Acceptance

**Execution:**
- [ ] `lectures/services.py` -- results and row-summary services -- AC 1, 2, 3, 5
- [ ] `lectures/views.py`, urls, `config/views.py` -- Results page, Start again, redirect at finish, row context -- AC 1, 4, 6
- [ ] templates, CSS -- Results page, tab, row, finish-card removal -- AC 1-3, 5
- [ ] `lectures/test_results.py` + updates -- the story's seven tests plus: start again keeps the same questions and makes no job or AI call, other-user 404 on results and again, escaping of AI text, skipped and unvisited rows, row shows only own lectures and a quiz link only when Ready, `|safe` and scoring guards cover new files -- all ACs
- [ ] README, headings file -- AC 7

**Acceptance Criteria:**
- Given the story's AC 1–7 and rules 1–6, when `.venv/Scripts/python manage.py test` runs, then everything passes with no network.
- Given `makemigrations --check`, then no changes (no model change planned).

## Implementation Notes

Implemented directly (no coding subagent; the user asked for a subagent on review only). User additions at approval: record the finish-card change as deliberate; remove the old `quiz_again` route (done, `reverse("quiz_again")` now fails and the old address gives 404); "No results yet" plus a quiz link when nothing is finished (so the matrix wording "You have not taken a quiz yet." is superseded); Start again twice must keep one open attempt (test added); "See your results" by keyboard (tests). Added beyond the plan: `DatabaseProgressStore.start_again` keeps an open attempt that has no answers, so a double click leaves no empty finished attempt; `static/js/results.js` (focus on the heading). Full suite after review patches: 362 tests OK; `makemigrations --check`: no changes.

## Plan Change Log

## Review Triage Log

Pass 1, lens: quick (one reviewer subagent). 5 findings groups; user decided each.

| # | Verdict | Route | Finding and evidence |
|---|---|---|---|
| 1 | medium | patch | No-real-call guard scanned only `test_quiz_*.py`; now also `test_results.py`, and `ResultsBase` is accepted as a blocking base. |
| 2 | low | patch | Accessible names did not start with the visible text (Start again, Review List link, slide chip). Fixed in `results.html`; test text updated. |
| 3 | low | reject | "No results yet" differs from the frozen matrix wording: the code follows the user's later instruction; the matrix is not edited. |
| 4 | low | patch | AI text could overflow at 320 px; `overflow-wrap: anywhere` on answers, review list, past attempts. |
| 5 | low | defer | Start again on a stale Results tab can finish a partial newer attempt (AC 4, AD-18.5). Entry in deferred-work.md. |

## Design Notes

**Decisions to confirm:** (1) the 4.2 finish card is replaced by the Results page, so the score has one place; its tests move to Results. (2) Past attempts are a list (date, quiz, score) as in wireframe 09, not clickable. (3) "Start again" sits on Results only. (4) The Results tab shows for Ready lectures only. The story file text is kept as the source for AC numbering.

## Verification

**Commands:**
- `.venv/Scripts/python manage.py test` -- expected: all pass
- `.venv/Scripts/python manage.py makemigrations --check` -- expected: no changes

**Manual checks:** open Results and My lectures at 320 px and with the keyboard only, on a fake finished attempt in a test database (no AI).
