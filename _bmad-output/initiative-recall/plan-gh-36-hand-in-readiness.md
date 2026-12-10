---
title: 'GH-36 Hand-in readiness: README key section, PRD scope at hand-in, hand-in git check'
type: 'chore'
ticket: ''
created: '2026-12-10'
status: 'done'
baseline_revision: 'a9926963352fa3a04e44643f01fed53a54160982'
route: 'oneshot'
route_source: 'auto'
risk: 'low'
review: ''
review_source: ''
lenses_ran: []
review_loop_iteration: 0
context: []
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The examiner makes their own Gemini key, runs Recall locally and grades it against the PRD. The README does not say in one place which key, which model, what to do on `limit: 0` or 429, or how many AI calls one lecture costs. The PRD still describes three quiz types and has no short statement of what was built at hand-in. Nobody has checked that the repository is clean to hand in.

**Approach:** (A) Fix the README key section, every claim checked against `config/settings.py`, `core/ai_client.py`, `.env.example`. (B) Add a "Scope at hand-in (v1)" section near the top of the PRD and fix the two privacy sentences that say "essay answers". (C) Run a read-only hand-in check of git history and files and report it. No real Gemini call. `.env` is never opened.

## Boundaries & Constraints

**Always:** No `git add`, `commit` or `push`. `.venv/Scripts/python` for Python. The Edit tool for file changes. PRD history stays: mark cuts, keep the change log. Reviewer subagent runs, and all findings are shown before anything is fixed.

**Never:** Open `.env`. Print file contents or patches in the history check (commit IDs only). Rewrite FR-14 to FR-17, FR-29 or §16. Touch the two uncommitted files (`docs/refleksjonsrapport.md`, `demo-candidates.md`).

</frozen-after-approval>

## Tasks & Acceptance

**Execution:**
- [ ] `README.md` "Using your own Gemini key" -- name the key (Gemini API key from Google AI Studio, free tier); steps copy `.env.example` to `.env`, set `GEMINI_API_KEY`; default `gemini-3.5-flash-lite`; fallback `gemini-3.1-flash-lite` and say it is tested (2026-11-25, 8 s), replacing "(not tested)"; `limit: 0` or 429: set `GEMINI_MODEL=gemini-3.1-flash-lite` and restart; limit: 0 is never retried; calls per lecture: 1 summary + 1 quiz (quiz made on first open of the Multiple choice tab), up to 12 requests each in the worst case; daily limits: 30 per user, 200 global (`AI_CALLS_*`), 5 uploads per user, and the free-tier counters `AI_REQUESTS_PER_MINUTE=15`/`PER_DAY=500`.
- [ ] `config/settings.py:230` -- change the comment "(untested)" to tested, comment only, so it matches `docs/ai-model-choice.md`.
- [ ] `_bmad-output/initiative-recall/prd-recall/prd-recall.md` -- new "Scope at hand-in (v1)" after §0: built, cut and why (fill-in-the-gaps and essay 25 Nov; automatic evaluation 9 Dec; epics 9 and 10 not built), one test lecture instead of two, pointing to README "What we checked and what we did not". Mark FR-14 to FR-17, FR-20 to FR-22, FR-27 to FR-31 where needed with one line, not delete. Fix "essay answers" at §4.2 FR-6 (line 138) and §6.1 (line 446). Add a "§17 Changes at hand-in (2026-12-10)" entry and set `updated`.
- [ ] Hand-in check (read-only, no file changes): branches and merge state; `git log --all --oneline -- .env db.sqlite3 <upload paths>`; `git log --all --oneline -S "AIza"`; `.gitignore` coverage of `.env`, database, uploads; stray or large tracked files. Report to the user.

**Acceptance Criteria:**
- Given the README, when an examiner follows the key section, then every number and name in it equals `settings.py`, `ai_client.py` or `.env.example`.
- Given the PRD, when read from the top, then the scope at hand-in is stated before §1, with the three cuts, the reasons and the pointer to the README section.
- Given the PRD, when searched for "essay answers", then only the dropped-feature text (FR-17, FR-29, Test Set glossary) remains, each covered by the scope section.
- Given the history check, when it is reported, then it shows only commit IDs and file names, never contents.

## Implementation Notes

Oneshot: about 60 changed lines in three files, plus read-only checks.

## Plan Change Log

## Review Triage Log

## Verification

**Commands:**
- `.venv/Scripts/python manage.py check` -- expected: no issues (settings comment only)
- `git diff --stat` -- expected: only README.md, settings.py (comment), the PRD, this plan file

**Manual checks (if no CLI):**
- Re-read the README key section against `.env.example` names and defaults.
