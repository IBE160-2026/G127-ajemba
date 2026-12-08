
- source_plan: `_bmad-output/initiative-recall/epic-upload-pdf-checks/story-upload-a-pdf-with-all-checks-plan.md`
  summary: Add the AD-20 memory cap to the PDF extraction subprocess.
  evidence: Only the 20 s limit is enforced; Windows has no portable per-process memory cap in the standard library (a Job Object or `resource` on Linux would be needed). A hostile PDF within 10 MB can use much memory for up to 20 s.

- source_plan: `_bmad-output/initiative-recall/epic-upload-pdf-checks/story-upload-notice-acknowledgement-and-daily-limit-plan.md`
  summary: Changing `LIMIT_TIME_ZONE` on a running app can let one extra upload through, or block one, around the change.
  evidence: `UploadLog.local_day` is stored in the zone active at upload time and is compared with "today" in the new zone, so the same real day can be counted twice or not at all. Operator-only edge case found by the story 2.3 review; a fix (store UTC bounds, or recompute `local_day`) adds complexity. Limit raised or lowered through `UPLOADS_PER_DAY` works correctly.

- source_plan: `_bmad-output/initiative-recall/epic-summary/story-background-jobs-processing-page-and-lecture-list-plan.md`
  summary: Story 3.3 must add a claim step or a generation counter before the real Summary job replaces the stub.
  evidence: Story 3.2 only has `set_status` on the last change. A lecture that waits more than 10 minutes in the queue is reaped as failed, the user retries, and the old queued job then runs on the retried lecture (a second job for one lecture). A worker killed mid-job also gets its task again after `retry` (300 s). The stub is safe, because its only action is `processing -> failed`. A real job that does AI work before its final write is not. Add a claim step (for example a `claimed_by` token or an `attempt` counter on `Lecture`, set together with the status change and checked before the final write), found by the story 3.2 review.

- source_plan: `_bmad-output/initiative-recall/epic-summary/story-background-jobs-processing-page-and-lecture-list-plan.md`
  summary: On macOS and Linux, killing `run.py` with SIGTERM or SIGHUP leaves the web app and the worker running.
  evidence: Only Windows has the job object that kills the children when `run.py` ends, and only SIGBREAK has a handler. This was already true for the web app in story 1.1; the worker adds a second child. The README names Ctrl+C as the supported way to stop it on macOS and Linux. Fix if those systems are ever supported: handle SIGTERM and SIGHUP like Ctrl+C.

- source_plan: `_bmad-output/initiative-recall/epic-summary/story-background-jobs-processing-page-and-lecture-list-plan.md`
  summary: UX gap for the polish epic: a refused "Try again" from My lectures shows the lecture's own page (status 400) instead of the list.
  evidence: The retry button on the list is a plain form post, so a refusal (retry limit, AI budget) replaces the list with the lecture page that shows the message. It works, but the user loses their place. Fix: send the refusal back to the list with the message on the lecture's card, or post the retry with htmx and swap only that card. Found by the story 3.2 review.

- source_plan: `_bmad-output/initiative-recall/epic-summary/story-background-jobs-processing-page-and-lecture-list-plan.md`
  summary: A real Ctrl+C makes django-q2 log CRITICAL "reincarnated worker/monitor/pusher after sudden death" lines before the clean stop.
  evidence: Found by the user's manual test of story 3.2 (real terminal; nothing was left running afterwards). The terminal sends Ctrl+C to every process on the console. django-q2 makes only its sentinel ignore it (`cluster.py` line 175), so the pusher, monitor and worker processes die and the sentinel's guard restarts them. A separate process group alone would not fix it: the only clean stop in django-q2 is its in-process SIGINT/SIGTERM handler, and CTRL_BREAK would kill the whole group at once. Proposed fix, not built: a function in `core/jobs.py` called from `LecturesConfig.ready()` that sets SIGINT to ignore when `multiprocessing.parent_process()` is not None, so the cluster's main process still stops cleanly. It needs a test that sends a real CTRL_C_EVENT to a hidden console (attach with AttachConsole, then GenerateConsoleCtrlEvent). A first try failed to reproduce: `run.py` did not exit after the event in that test, and a probe run on a database without the cache table only showed `no such table: recall_cache` errors, so the setup needs to be fixed first (run `createcachetable` in the test database).


- source_plan: `_bmad-output/initiative-recall/epic-summary/story-gemini-key-model-choice-and-ai-client-with-replay-mode-plan.md`
  summary: Story 3.3 must pass one shared `JobBudget` to every `ai_client.call` in a job, or AI_JOB_BUDGET_S is not enforced.
  evidence: `call()` makes a new 220 s budget when none is passed; no caller exists yet, so 3.3 is where the bound is won or lost.
- source_plan: `_bmad-output/initiative-recall/epic-summary/story-gemini-key-model-choice-and-ai-client-with-replay-mode-plan.md`
  summary: Add deliberately broken stored replay samples (bad JSON shape, wrong slide numbers) with the validators.
  evidence: AD-14 asks for broken samples; only one valid sample exists and validators are story 3.3.

- source_plan: `_bmad-output/initiative-recall/epic-summary/story-summary-generation-with-validation-and-retries-plan.md`
  summary: A lecture refused for too much text (MAX_PROMPT_CHARS) shows only the generic Failed text, and Try again cannot help.
  evidence: `Lecture` has no field for a failure message; `run_summary` logs `reason=too_long` only. Fix: store a short reason code on the lecture and show the "too much text" message on the Processing page and the list, and hide Try again for it. Found by the story 3.3 review. The 50-page limit makes it rare.

- source_plan: `_bmad-output/initiative-recall/epic-summary/story-summary-page-and-a-real-timed-run-plan.md`
  summary: For the polish epic: when the retry limit (3) and the daily upload limit are both reached, the message says "Please upload the file again", but the user cannot upload.
  evidence: `MSG_RETRY_LIMIT` in `lectures/services.py` tells the student to upload again, while `create_lecture_from_upload` refuses a new upload once `UPLOADS_PER_DAY` is used up. Found by the builder's manual test on 2026-11-25. The message should say when the student can try again.

- source_plan: `_bmad-output/initiative-recall/epic-multiple-choice-results/story-multiple-choice-generation-and-quiz-screen-plan.md`
  summary: Deleting a lecture must remove quiz attempts and answers first, because `Attempt.quiz` and `Answer.question` are PROTECT.
  evidence: AD-18.2 chose PROTECT; a lecture with any attempt raises `ProtectedError` on delete (review finding 5). epic-delete-report must delete answers, attempts, then the lecture, in one transaction, and add a test.
- source_plan: `_bmad-output/initiative-recall/epic-multiple-choice-results/story-multiple-choice-generation-and-quiz-screen-plan.md`
  summary: A quiz job that never reaches the queue after the status commit stays in `making` for 10 minutes.
  evidence: Same pattern as the Summary job (review finding 13): `on_commit` enqueue; `reap_stale` is the only recovery.
- source_plan: `_bmad-output/initiative-recall/epic-multiple-choice-results/story-multiple-choice-generation-and-quiz-screen-plan.md`
  summary: Checked in a real browser on 2026-12-06 (18:42): the "Skip question" button sends one request, not two (own `hx-post` inside a form with `hx-post`). Closed.
  evidence: Review finding 19, maybe-false (low to medium). A click test in a real browser settles it: one click must give one Answer row and one step forward. Result: the builder's manual browser test passed; Skip moved exactly one question.
- source_plan: `_bmad-output/initiative-recall/epic-multiple-choice-results/story-multiple-choice-generation-and-quiz-screen-plan.md`
  summary: Input for epic-evaluation: nurse check of the 10 questions from lecture 15 (prompt v1, gemini-3.1-flash-lite, checked 2026-12-06) found the content correct but five wording problems; prompt v1 is accepted for now and nothing was changed.
  evidence: Builder's check as a nurse. Q4 and Q8: ambiguous, option B can also be defended. Q6: mixes hand rub and handwashing ("until they are fully dry" is right only for hand rub). Q2 and Q3: overlap (both ask when to clean the hands). Q10: very general. Possible prompt v2 rules to test in the evaluation: one clear right option and distractors that cannot be defended; ask about one method per question; do not repeat a topic across questions; ask for specific facts, not general ones. Count these as SM-C1 (duplicate or unclear questions) in the evaluation report.
- source_plan: `_bmad-output/initiative-recall/epic-multiple-choice-results/story-multiple-choice-generation-and-quiz-screen-plan.md`
  summary: A `run.py` started on 25 Nov 2026 at 14:54 was still running 11 days later and kept answering on port 8000 with old code; why the terminal or VS Code closing did not stop it is not known.
  evidence: Found in the builder's manual test on 2026-12-06 (the quiz URLs gave a 404). Facts from the process list: the launcher `run.py` (PID 47972) and its venv twin (55524) were alive, with `runserver --noreload 8000` and `qcluster` (two PIDs each, the venv launcher and the real process); the launcher's parent shell (PID 56180) no longer existed. Stopping only the launcher (47972) ended all five others, so the Windows job object of `bind_children_to_this_process` works: children die when `run.py` ends. The fault is that `run.py` itself never ended: closing the terminal (probably VS Code) ended the shell but not `run.py`. Three servers then listened on 8000 at once, because Windows allows this, so nothing failed. Not known: which terminal it was and how it was closed; no log exists. Not fixed: handling the console-close event (SetConsoleCtrlHandler, CTRL_CLOSE_EVENT) in `run.py` cannot be proven without reproducing the VS Code close, so it needs a manual test. Mitigation done in story 4.2: `run.py` now refuses to start when the port is in use (connect test), so a leftover server is noticed at the next start.
- source_plan: `_bmad-output/initiative-recall/epic-multiple-choice-results/story-results-review-list-and-saved-lectures-plan.md`
  summary: Start again pressed on a stale Results tab, while a newer open attempt already has answers, finishes that partial attempt, and it then shows as the latest result.
  evidence: Review finding 5 (low, user decided: defer). `start_again` keeps only an open attempt with no answers; story AC 4 and AD-18.5 say the open attempt is finished. The Results page shows "You have a quiz in progress" with a link, so it is unlikely. Decide in a later story whether Start again should ask first when answers exist.
- source_plan: `_bmad-output/initiative-recall/epic-demo-readme/story-example-lecture-and-demo-mode-plan.md`
  summary: Demo requests without a session cookie each add a row to `django_session`, and expired rows are never removed.
  evidence: Review finding 6 (low, user decided: defer). Recall runs locally in v1, so nobody can flood it from outside. Before any deployment: run `manage.py clearsessions` regularly (for example in `run.py`) and consider a shorter lifetime for demo sessions.
- source_plan: `_bmad-output/initiative-recall/epic-demo-readme/story-example-lecture-and-demo-mode-plan.md`
  summary: A logged-out visitor on an example page runs `reap_stale()`, which updates stuck lectures and quizzes of all users.
  evidence: Review finding 8 (low, user decided: defer). It only changes rows that are already stale and any logged-in request does the same, so no data is exposed or wrongly changed. Before any deployment: skip it for the example.
- source_plan: `_bmad-output/initiative-recall/epic-demo-readme/story-example-lecture-and-demo-mode-plan.md`
  summary: If the example is reloaded while a logged-out visitor's quiz tab is open, the next htmx action can put the login page inside the quiz panel.
  evidence: Review finding 10 (low, user decided: defer). It needs a change of the data file and a restart while the tab is open, and reloading the page clears it. Fix if wanted: answer htmx requests that need a login with `HX-Redirect`.
