---
title: 'Scoring and Review List as pure code'
type: 'feature'
ticket: '1'
created: '2026-12-06'
status: 'built'
baseline_revision: '1434854e0e7ef758f50dbca3442e31777c3d7f07'
route: 'full'
route_source: 'auto'
risk: 'high'
review: 'thorough'
review_source: 'pinned'
lenses_ran: [blind-hunter, edge-case-hunter, verification-gap, intent-alignment]
review_loop_iteration: 0
context: ['{project-root}/_bmad-output/initiative-recall/architecture-recall/architecture-recall.md']
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** A wrong score must never come from a model, a view or a database row count. Scoring and the Review List do not exist yet.

**Approach:** Two pure modules, `core/scoring.py` and `core/review_list.py`, each with one entry function, working on frozen dataclasses in `core/types.py`. Multiple choice only: epics 7 and 8 were dropped at the 25 November checkpoint.

## Boundaries & Constraints

**Always:** No models, request, network or AI import (AD-2.2). The denominator is the number of questions, never of answers. Skipped and unvisited questions count as wrong. One Review List entry per Summary Part, in stable order (ascending `part_id`), with the part's own Source Reference. Bad input (empty quiz, duplicate question id, answer for an unknown question, duplicate answer) raises `ValueError`; never a silent guess. Tests must prove rules by mutation: a copy of the module with one rule broken must fail the same checks the real module passes.

**Never:** Code, constants or tests for fill-in or essay questions (no `matching.py`, no essay "last submission counts"). No views, templates, models or migrations. No `git add`, `commit` or `push`. Do not run `tickets.py mark/pull`.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Seven of ten | 10 questions, 7 right, 3 wrong | `correct=7, total=10` | none |
| Skipped and unvisited | 3 right, 2 `given=None`, 5 no answer | `3 of 10` | none |
| Review grouping | wrong on parts A, A, B | 2 entries, A then B, each with part source | none |
| All right | every answer correct | empty tuple | none |
| Empty quiz | no questions | none | `ValueError` |
| Duplicates / strays | repeated question id; answer for unknown id; two answers to one question | none | `ValueError` |
| Other kind | `kind != "mc"` | none | `ValueError` |

</frozen-after-approval>

## Code Map

- `core/types.py` -- holds `SourceRef`; add `KIND_MC = "mc"`, frozen `QuestionRecord(id, part_id, part_source, kind, correct)`, `AnswerRecord(question_id, given)` (`given=None` is a skip), `AttemptResult(correct, total, wrong_ids)`, `ReviewEntry(part_id, source, question_ids)`. `kind` stays so later quiz types fit, but only `mc` is accepted.
- `core/validation.py`, `core/text_utils.py` -- pattern: pure, `from .types import ...`, docstring cites AD.
- `core/tests.py` -- `PURE_MODULES` already lists `scoring`, `review_list`, `types`; `find_import_violations(root)` is reusable. Test run by `manage.py test` (core/test_*.py is the pattern).
- `docs/required_readme_headings.txt` + `README.md` -- add the heading "Scoring" (test in `config/tests.py`).
- Real data later: `SummaryPart.source_refs` (lectures/models.py); a service in story 2 builds the records.

## Tasks & Acceptance

**Execution:**
- [ ] `core/types.py` -- add the four dataclasses and `KIND_MC` -- AC 1
- [ ] `core/scoring.py` -- `score(questions, answers) -> AttemptResult`; wrong ids in quiz order -- AC 2, 3
- [ ] `core/review_list.py` -- `build_review_list(questions, result) -> tuple[ReviewEntry]`; uses `result.wrong_ids`, so the right/wrong rule exists once -- AC 4, 5
- [ ] `core/test_scoring.py` -- the story's named tests plus mutation tests (copy source, replace one line, exec as `core.<name>`, run the shared rule check, expect `AssertionError`): denominator `len(answers)`, skip counted right, no duplicate check, review list one entry per question, unsorted order -- proof the rules work
- [ ] `core/test_scoring.py` -- `test_ad2_pure_modules_have_no_forbidden_imports`: real tree clean; temp tree with a `review_list.py` importing `lectures.models` and `requests` is reported; only these two modules define the entry names project-wide -- AC 6
- [ ] `README.md`, `docs/required_readme_headings.txt` -- "Scoring" section -- AC 7

**Acceptance Criteria:**
- Given 10 questions and 7 right, when scored, then 7 of 10 (denominator = questions).
- Given each mutant, when the rule check runs, then it fails; given the real modules, it passes.
- Given `manage.py test`, then all tests pass, including the earlier 201.

## Implementation Notes

Implemented directly (no coding subagent; the user asked for a subagent on review only). Files: `core/types.py`, `core/scoring.py`, `core/review_list.py`, `core/test_scoring.py`, `README.md` (Scoring), `docs/required_readme_headings.txt`. `build_review_list` also checks `result.total == len(questions)`, so a result from another quiz is refused.

## Plan Change Log

## Review Triage Log

Pass 1, lenses: blind-hunter, edge-case-hunter, verification-gap, intent-alignment. Verdicts: 0 high, 6 medium, 5 low, 4 false/rejected. All patched in the same pass (no intent_gap or bad_plan).

| Verdict | Route | Finding and evidence |
|---|---|---|
| medium | patch | `build_review_list` accepted duplicate question ids, repeated wrong ids and a result from another quiz. Now raises `ValueError`; check + 2 mutants added. |
| medium | patch | A part whose questions disagree on `part_source` silently used the first. Now raises; check + mutant added. |
| medium | patch | `correct` of None or "" and a non-text `given` were scored as plain wrong. Now `ValueError`; checks added. |
| medium | patch | Generators were read twice. `score` and `build_review_list` read them once into a list; test added. |
| medium | patch | Mutation harness only caught `AssertionError`; a crashing mutant would escape. Now any exception counts as noticed. |
| medium | patch | Weak mutant asserts (did not say which check failed). Now name the check. |
| low | patch | Error messages lacked the id; README did not list unsupported kind. Messages carry ids; README extended. |
| low | patch | Thin positive tests (frozen only on `AttemptResult`, all-right only `.correct`, no multi-wrong-in-one-part). Extended. |
| low | rejected | "a" vs "A" scored wrong: option keys are exact; normalising is the quiz's job (story 2). Fix is more than a direct correction. |
| low | rejected | Mixed-type `part_id` TypeError; ids are ints from the database. |
| low | rejected | Test-named files skipped in the entry-name scan; they are tests, not app code. |
| false | rejected | README/heading file order differs: `ReadmeTests` checks presence only (config/tests.py:120). |
| false | rejected | `1 == True` equality: `given` is now required to be text, so it cannot occur. |
| note | defer-as-issue | Intent-alignment: nothing calls `score` yet and no test stops a view computing a score inline. Story 2 wires it; the entry-name test is the guard until then. Recorded in issues.md. |

## Design Notes

Judged once: `scoring.py` decides right or wrong (`given is not None and given == correct`); `review_list.py` only groups. `part_source` rides on the question so the module needs no lookup. Deviation from story AC 1: `kind` is checked against `mc` only (user cut, 25 Nov), not `mc/fill/essay`. `ReviewEntry` is added beyond the three listed dataclasses (AD-2.3 lists four).

## Verification

**Commands:**
- `.venv/Scripts/python manage.py test core config` -- expected: all pass
- `.venv/Scripts/python manage.py test` -- expected: full suite passes
