# Gruppe G127

Gruppeprosjekt i **IBE160 Programmering med KI** ved Høgskolen i Molde, høsten 2026 (15 studiepoeng).

Repoet inneholder gruppens applikasjon og dokumentasjon av utvikling, testing og kvalitetssikring med KI.

## Medlemmer

- Augustina Obiageli Ajemba

## Install and start

Windows commands first (PowerShell). You need Python 3.12 or 3.13. It was tested on Windows 11 with Python 3.13; Python 3.12 was not tested.

1. Check your Python version. It must print 3.12.x or 3.13.x:

   ```powershell
   python --version
   ```

2. Create a virtual environment in the project folder and activate it:

   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   ```

   If PowerShell says "running scripts is disabled on this system", run this first. It only applies to the current terminal window:

   ```powershell
   Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
   ```

   Or use Command Prompt (cmd) instead and activate with:

   ```bat
   .venv\Scripts\activate.bat
   ```

3. Install the requirements (exact versions):

   ```powershell
   pip install -r requirements.txt
   ```

4. Start the app. No `.env` file is needed. It runs `migrate`, loads the example lecture, marks stuck lectures as failed, and starts the web app and the background worker together:

   ```powershell
   python run.py
   ```

   Open http://localhost:8000/ in your browser. Press Ctrl+C to stop; it stops the web app and the worker. If port 8000 is busy, run.py stops with a message and starts nothing; stop the old one (Ctrl+C in its window) or use `python run.py --port 8001`.

5. Run the tests (also without a `.env`):

   ```powershell
   python manage.py test
   ```

   This takes 4 to 8 minutes (on a fresh clone it took 451 seconds), and the dots stand still for long periods. That is normal. Many `WARNING django.request Not Found` lines and lines such as "Starting the web app at http://localhost:1/" are expected: the tests check that other users get a 404 page, and some tests start `run.py` on purpose. The run is fine when the last lines say `Ran … tests` and `OK`.

On macOS or Linux the same steps work with `python3 -m venv .venv` and `source .venv/bin/activate`.

To change settings, copy `.env.example` to `.env`. The `.env` file and `db.sqlite3` are never committed. The SQLite file is the only copy of your data.

## Accounts

Story 1.2. Start the app (`python run.py`) and open http://localhost:8000/.

- **Register:** click "Register" (http://localhost:8000/accounts/register/), type an email and a password and press "Register". The password must pass Django's checks (not too short, not too common, not only digits). You are logged in and land on "My lectures". The same email in another letter case (`Amara@Example.com`) counts as the same account.
- **Log in:** click "Log in" (http://localhost:8000/accounts/login/). After 5 wrong passwords in 15 minutes for the same email from the same computer, further tries are refused, even with the right password. Wait 15 minutes and try again.
- **Log out:** click "Log out" at the top. It sends a POST request, so opening the logout address by typing it does nothing. Logging out also clears any data this site has saved in your browser (`localStorage` keys starting with `recall:`).
- **Not in v1:** there is no email check and no password reset. Please remember your password.

Passwords are stored as hashes, never as text. The login-failure counters are kept in the `recall_cache` database table, made by `python manage.py createcachetable` (`python run.py` runs it for you). htmx is kept in `static/vendor/` (source and hash in `htmx.SOURCE.txt`) and is never loaded from the internet. Static files are served only while `RECALL_ENV` is `local` (the default); with another value the pages load without styling and htmx until a static file server is added.

## Privacy rules

Story 1.3. Each user sees only their own lectures.

- **Own lectures only:** every page gets a lecture through `Lecture.objects.for_user(user)` (or the helpers in `lectures/services.py`), never by a bare id. Another user's lecture, a lecture id that does not exist, and a write to an example lecture all give the same "Page not found" (404) page, so nobody can tell whether an id belongs to someone else. A logged-out visitor is sent to the login page and sees nothing.
- **One public exception:** the Example Lecture (see "Demo Mode") is the only lecture anyone can open without owning it. It is found by its `is_example` mark, never by its id, and cannot be edited or deleted.
- **Two guard tests protect every later epic.** Run them with `python manage.py test`:
  - `config/test_url_access.py` reads the address list in `urls.py`, asks for every address as a second user (using the first user's lecture id) and as a logged-out visitor, and fails if any lecture data appears. A new address is covered automatically. A new page that logged-out visitors may open must be added on purpose to `PUBLIC_URL_NAMES` in that file.
  - `core/tests.py` reads the imports of every module and fails if anything but `core/ai_client.py` imports the Gemini library, anything but `core/pdf_text.py` imports pypdf, anything in the app imports pdfplumber (the `evaluation/` folder is exempt), anything but `core/jobs.py` imports django-q2, or a pure module (scoring, matching, ...) imports models, requests or network code. It also checks itself against a deliberately broken example module.

The upload page is at `/lectures/upload/`. To try the rules by hand without it, make two accounts and add a lecture to the first one from the Django shell (`python manage.py shell`):

```python
from accounts.models import User
from lectures.models import Lecture
Lecture.objects.create(user=User.objects.get(email="first@example.com"), title="My secret lecture")
```

## What we checked and what we did not

Story 2.1 (FR-4). We checked how well the text can be read from a real PowerPoint-exported PDF (test lecture 1, 12 slides on hand hygiene, my own work with ChatGPT help, see `evaluation/testset/test-lecture-1-NOTE.md`).

- **Result:** pypdf and pdfplumber both gave 0 broken words (hyphenated line breaks, run-together words, ligature glyphs) in the 5-slide sample. The average is about 338 characters per page, so the limit of 100 characters per page still looks right for this deck. pdfplumber mixed the columns of multi-column slides, which can change the meaning, so the app uses **pypdf 7.1.1**. Details and the sample: [docs/extraction-test.md](docs/extraction-test.md).
- **Not checked yet:** image-heavy decks (only one text-rich deck was tested, and no second, freely licensed deck will be added, see below), and whether the page header and footer text should be removed.

Story 3.4 (SM-1, SM-2). The Summary page is checked by automatic tests that never call Gemini. The real timed run of a Summary is a manual test: the result is in [docs/summary-timing.md](docs/summary-timing.md). On 2026-11-25 a text-only journal PDF was Ready in **16 seconds** with the default model `gemini-3.5-flash-lite`, and the 12-slide test lecture was Ready in **8 seconds** with the fallback `gemini-3.1-flash-lite`, so SM-1 (under 60 seconds) was met. The default model also **failed** on the test lecture (two runs) on repeated 503 from Google, also after 3 retries, because it was overloaded at that time; this is recorded as a finding and not hidden. The slide numbers of the real Summary were checked with `check_summary` and all exist (SM-2). You can repeat that check with `python manage.py check_summary <lecture id>`. **PDFs of 31 to 50 pages were not timed**, because the test lectures have 10 to 12 slides.

**What is in scope (decided 2026-11-25).** Recall has **multiple choice quizzes only**. Fill-in-the-gaps and essay questions were dropped at the checkpoint after epic 3. The remaining work fitted before 15 December, but I cut them to give the reflection report and the hand-in checks more time and to keep a buffer. The quality check uses **one test lecture** (my own, `evaluation/testset/test-lecture-1.pdf`), not two, for the same reason. So what we check is the Summary and the multiple choice questions on that one lecture, and a result on one lecture does not show how the app behaves on other kinds of slides.

**PDF requirements:** text-based PDF only. A PDF exported from PowerPoint works; a scanned or photographed one has no readable text. See Upload limits below.

### The final check (story 5.2, 2026-12-09)

**The tests.** The suite has **408 automatic tests**. They run without a `.env` file and never call Gemini (a test makes every AI function raise). On a fresh clone of `main` (commit 62e242b, before this story) `python manage.py test` ran **399 tests, all OK, in 451 seconds**. This story added 9 tests, and the full suite in the working folder then ran 408 tests, all OK, in 251 seconds. A run takes 4 to 8 minutes, depending on the computer. The tests prove the rules of the code (privacy, limits, scoring, validation, the pages). They do not prove that the AI writes good summaries or questions. That was checked by hand, see below.

**The fresh clone.** I cloned `main` into a new folder. There was no `.env`, no key, and nothing was copied from the working folder. I followed only this README, in this order:

1. Create the virtual environment.
2. Install the pinned `requirements.txt`. No other package was needed.
3. Run the tests.
4. Start `python run.py`.
5. Open the first page, `http://localhost:8000/` (the home page).
6. Press **Try the demo**. Open the Summary and the Multiple choice quiz. Check one answer. It said "Not correct yet."
7. Register an account and open the upload page. It said "Processing needs an API key. See the README."

Every command worked as written. The check found four things that were not right, and all four are fixed:

- Two template comments over several lines were printed as text on the Summary and quiz pages (`{# ... #}` only works on one line). They now use `{% comment %}`, and two tests fail if template text ever reaches a page or a multi-line `{# #}` comes back.
- The AI notice still said Recall sends "your essay answers". Essay questions were cut, so this was wrong. The notice now says what is sent: the text of your slides, and the summary made from them (to write the quiz questions), and not your quiz answers. `NOTICE_VERSION` went from 1 to 2, so everyone must tick the notice again.
- `.env.example` was missing 9 settings that the app reads (the AI time limits, the retry waits, the prompt size, the free-tier request limits, and the two file paths). It now lists every setting with a comment, `GEMINI_API_KEY=` stays empty, and a copy of it starts the app in Demo Mode, also when a placeholder key is set in the environment. Tests check this, and also that no `.env` file is tracked by git and no key-like text is in a committed file (only the files that `git ls-files` lists are read).
- The README did not say that the tests take 4 to 8 minutes, how to open the quiz in the demo, or which PDF to upload with your own key. It now does.

**What the fresh clone did not cover.** The pages were opened with HTTP requests, not in a browser, so layout, focus and the htmx swaps were not seen. I stopped `run.py` by ending its process, not with Ctrl+C. Only Windows 11 with Python 3.13 was tested, not Python 3.12, macOS or Linux. Nothing was run with a real key.

**My manual browser tests.** I tested the app myself in a browser, for example the real timed Summary runs (see above), Ctrl+C in a real terminal (story 3.2), and on 2026-12-06 that **Skip question** sends one request and moves exactly one question (epic 4).

**The reviewer subagents.** Separate AI reviewer subagents reviewed the planning documents and the stories. The plan files of the stories list what they found and what was decided, and the findings that were postponed are in `deferred-work.md`. A reviewer subagent is also an AI. It is a second look, not a human check.

**My nurse review of the demo content.** I am a registered nurse. I checked the Summary and the questions of the example lecture (`example_lecture.json`) against my own 12 slides on hand hygiene. I corrected **7 of the 10 questions** (questions 2, 3, 4, 5, 6, 8 and 10) and **3 sentences of the Summary** (parts 3 and 4). The three Summary corrections were suggested by the AI coding assistant (Claude) and I checked each one against my slides. I also found **one claim the slides do not support**: the AI wrote that damaged skin makes hands harder to clean, but the slide says damaged skin can make staff clean their hands less often. It was in the Summary and in question 8, and both were corrected. All 13 corrections are in the `edits` list of `example_lecture.json`, with the original AI text, the corrected text, the slide numbers and the reason. This check covers this one lecture only.

**What was left out, and why.**

- **Fill-in-the-gaps and essay quizzes.** Cut at the checkpoint on 25 November 2026, to give the reflection report and the hand-in checks more time. Recall has multiple choice quizzes only. Some wording from the design still mentions them (for example the wireframes `07-quiz-fill-in-the-gaps.md` and `08-quiz-essay.md` and the planning documents); the app does not.
- **The automatic evaluation (Milestone 6).** Cut on 9 December 2026 because of the deadline. The manual review of the example lecture against my slides (above) was done instead. So there is **no measured accuracy figure** for the summaries or questions, and no comparison of prompts. The quality check also rests on one test lecture.
- **Delete a lecture, report a question, text size and the accessibility check.** These were planned as "if time" (epics 9 and 10) and were never built, so the app has no delete button, no "Report this question" button and no text size control, even though some wireframes show them. No Lighthouse or other accessibility audit was run, so the accessibility of the pages is not checked. There is no way to delete a lecture in the app.
- **The items in `_bmad-output/initiative-recall/deferred-work.md` (19 entries, 1 of them already closed).** They were found by reviews and tests, each with a note of why it was postponed. Among others: limits that matter only if the app is deployed (a memory cap for PDF reading, clearing old demo sessions, a time zone change, stopping `run.py` with SIGTERM on macOS or Linux); rare edge cases in the background jobs and in Start again; the CRITICAL lines django-q2 prints on Ctrl+C; three small design gaps (the Try again message from My lectures, the message when the retry and upload limits are both used, a lecture refused for too much text); what a later delete function must do with quiz attempts; and ideas to tune the question prompt after the nurse check (unclear options and overlapping questions in a first set of 10 questions). None of the open ones stops the demo or the steps in this README.
- **Not checked:** PDFs of 31 to 50 pages (never timed), image-heavy slides, other lecture topics, Python 3.12, macOS and Linux, Ctrl+C on the fresh clone, and any use with more than one user at the same time.

## Upload limits

Log in and open **Upload** (`/lectures/upload/`) to add one PDF. Without a key the page says "Processing needs an API key. See the README." (see "Using your own Gemini key"). **Sample to upload:** if you have your own key, use `evaluation/testset/test-lecture-1.pdf`, a 12-slide hand hygiene lecture made by the builder. It is in the repository, contains no lecturer material and is described in `evaluation/testset/test-lecture-1-NOTE.md`.

- **10 MB** at most. Reading stops at 10 MB plus one byte.
- **50 pages** at most.
- **Scanned or image-only PDFs are rejected.** So are encrypted and corrupt PDFs, and PDFs with fewer than 100 characters of text per page on average. The message says the file has no text we can read.
- Text is read in a separate process that is stopped after 20 seconds.
- The PDF is **not kept**. Only the text of each page is stored, and every temporary copy is deleted, also when the file is rejected. A rejected file creates no lecture.

## AI notice and daily limit

**AI notice.** Before the first upload, the upload page shows this notice and the user must tick "I have read this notice about Google's terms." The server refuses any upload without a current acknowledgement. If the notice changes, `NOTICE_VERSION` goes up and everyone must tick again.

> Recall sends the text of your slides to Google's Gemini API. It also sends the summary it makes from your slides, to write the quiz questions. It does not send your quiz answers. This is what Google's terms say.
>
> **Unpaid quota** ("Unpaid Services"):
> - Free tier: "Content used to improve our products"
> - "To help with quality and improve our products, human reviewers may read, annotate, and process your API input and output."
> - "Do not submit sensitive, confidential, or personal information to the Unpaid Services."
>
> **If you are in the EEA, Switzerland or the UK:**
> - "If you're in the European Economic Area, Switzerland, or the United Kingdom, the terms under "How Google uses Your Data" in "Paid Services" apply to all Services, including Google AI Studio and unpaid quota in the Gemini API, even though they are offered free of charge."
> - Paid Services: "Google doesn't use your prompts (including associated system instructions, cached content, and files such as images, videos, or documents) or responses to improve our products"
>
> Read the terms: [Gemini API Additional Terms of Service](https://ai.google.dev/gemini-api/terms). Only upload files you are allowed to share.

Source: <https://ai.google.dev/gemini-api/terms>, checked on 2026-10-17 (the terms page showed "Effective March 23, 2026" and "Last updated 2026-04-28 UTC"). The quotes are stored in `_bmad-output/initiative-recall/architecture-recall/gemini-terms-checked-2026-10-17.md`. The notice shows the quotes about data use that matter to a student; the stored file also holds quotes for the developer, for example "Use Restrictions". In v1 the free Gemini key is used only by the builder, locally.

**Daily limit.** Each user can upload **5 PDFs per day**. Only accepted uploads count: a file rejected for size, type, pages or missing text is not counted, and neither is an upload refused for the notice or the limit. Deleting a lecture does not give an upload back.

- `UPLOADS_PER_DAY` (default `5`) sets the limit.
- `LIMIT_TIME_ZONE` (default `Europe/Oslo`) decides when a day starts: at midnight in that time zone, also across summer and winter time.
- Both are set in `.env` (see `.env.example`). A value below 1 or an unknown time zone name stops the app at start.

## Using your own Gemini key

Recall starts without a key: you can then try the example lecture (see "Demo Mode"), but not upload your own slides. To use the real AI you need **one key: a Gemini API key from Google AI Studio (<https://aistudio.google.com/>), on the free tier.** No payment and no other key is needed.

1. Copy `.env.example` to `.env` (if you have not already). `.env` is ignored by git; never commit it and never paste a key into any other file.
2. Set `GEMINI_API_KEY=` to your key in `.env`. An empty value, a placeholder such as `your_key_here` or a value that does not look like a key counts as no key, and the app stays in Demo Mode.
3. **Model.** Leave `GEMINI_MODEL` empty to use the default `gemini-3.5-flash-lite`. The fallback is `gemini-3.1-flash-lite`; it was tested on 2026-11-25 (see "What we checked and what we did not"). The choice and the free-tier limits are in `docs/ai-model-choice.md`.
4. **If a model answers `limit: 0` or 429.** Your free key may have no quota for that model, or Google may be busy. Set `GEMINI_MODEL=gemini-3.1-flash-lite` in `.env` (or another model your AI Studio page shows quota for), stop the app with Ctrl+C and start it again. Recall never retries an answer that says `limit: 0`, because waiting cannot help. A 503 or 429 without `limit: 0` is tried again up to 3 times (see "How processing works"), and then the lecture shows the plain message and a **Try again** button.
5. Start the app as usual, register, and upload the sample PDF `evaluation/testset/test-lecture-1.pdf` (see "Upload limits"). Only the background worker calls the AI, one call at a time, with a wait of at most `RATE_WAIT_MAX_S` seconds and a per-call timeout of `AI_CALL_TIMEOUT_S`. The key never appears in logs or messages.

**How many AI calls one lecture uses.** Normally **2**: one for the summary, made after the upload, and one for the multiple choice quiz, made the first time you open the quiz of a Ready lecture. In the worst case (bad answers and a busy Google) one summary can use up to 12 requests and the quiz the same, because every try counts. Opening a quiz that is already made uses no call.

**Daily limits in the app.** Each user: 5 uploads (`UPLOADS_PER_DAY`) and 30 AI calls (`AI_CALLS_PER_USER_PER_DAY`). All users together: 200 AI calls (`AI_CALLS_GLOBAL_PER_DAY`). The day starts at midnight in `LIMIT_TIME_ZONE` (Europe/Oslo). When a limit is used up, no job is queued and the user sees a message. Separately, the app keeps to the free-tier limits of your key: `AI_REQUESTS_PER_MINUTE` (15) and `AI_REQUESTS_PER_DAY` (500). Change them in `.env` if your AI Studio page shows other numbers. Demo Mode uses no AI calls.

The free tier means Google may use what you send to improve its products; see the AI notice above. In v1 the free key is for the builder's own use, locally.

## How processing works

After an upload, the lecture is saved with the status **Processing** and a background job is queued. `python run.py` starts the web app and the worker (django-q2, one worker) together, and Ctrl+C stops both. If one of the two stops by itself, `run.py` stops the other.

- **You can close the page.** The worker keeps going. My lectures (`/lectures/`) shows **Processing…**, **Ready** or **Failed** and updates itself every 3 seconds. The Processing page (`/lectures/<id>/`) shows two steps, "Reading your PDF" (done) and "Writing the summary" (in progress), and no percentage or timer. It stops asking at Ready or Failed.
- **Only an id goes in the queue.** Never slide text. A job changes the status with one conditional update, so the same lecture queued twice runs once.
- **Stuck lectures.** A lecture that stays in Processing for more than 10 minutes (`STALE_MINUTES`) is shown as Failed. This is checked when `run.py` starts and whenever a status is read.
- **Try again.** A failed lecture has a **Try again** button, at most 3 times per lecture. A retry does not count as a new upload.
- **AI budget.** `AI_CALLS_PER_USER_PER_DAY` (default 30) and `AI_CALLS_GLOBAL_PER_DAY` (default 200) are counted from the AI call log. When either is used up, no job is queued and the user sees a message. Every real AI request writes one row to that log (never any text).
- **The summary job.** The job first claims the lecture, so only one job can work on one run; an old job that was queued before a retry stops without work. It then asks the AI for one summary, checks the answer, and stores it once, in one short transaction. All AI requests of one job share one time budget (`AI_JOB_BUDGET_S`, 220 seconds, under the worker limit of 240).
- **When Google is busy.** A 503 or 429 answer is tried again up to 3 times, after 2, 5 and 10 seconds (`AI_RETRY_WAITS_S`, default `2,5,10`). The waits count against the same job budget; if a wait does not fit, the job fails. An answer that says `limit: 0` (no free quota) is never tried again. Every try is one row in the AI call log, so it counts toward the daily limit. A bad answer that is tried again starts its own busy retries, so one upload can use up to 12 requests in the worst case. This was added after a real run got 503 several times in a row.
- **What is checked.** Every answer must have the right structure, parts that cite real slide numbers (1 to the page count), key terms that appear in the lecture text with an explanation, a language of `en` or `nb`, and no links (`http://`, `https://`, `www.`), no `<` or `>` and no `hx-`. The plain word "HTTP" is allowed, so a lecture about HTTP can work. A bad answer is tried again at most twice. If the last one is bad too, the lecture ends as **Failed** with the plain message and nothing is stored. Without a key the job uses a stored sample answer (replay) if one exists for that lecture, and fails calmly if not.
- **Quizzes** are described in the next sections. A Ready lecture opens its Summary page, with a Multiple choice tab next to it.
- **Known limit:** on macOS and Linux, stopping `run.py` with `kill` or SIGTERM may leave the web app and the worker running. Ctrl+C is the supported way to stop it. On Windows, `run.py` also stops both if it is killed.
- **Known limit:** when you press Ctrl+C, django-q2 may print CRITICAL lines such as "reincarnated worker ... after sudden death" before it stops. The terminal sends Ctrl+C to the worker's own child processes too, and the worker restarts them for a moment. The result is correct: `run.py` stops, and the web app and the worker are gone. It only looks alarming.
- **Windows:** django-q2 was tested on Windows 11 with Python 3.13. Result: [docs/django-q2-windows-test.md](docs/django-q2-windows-test.md).

## Scoring

The score and the Review List are plain Python in `core/scoring.py` and `core/review_list.py`. They use no database, no request and no AI, so a model can never cause a wrong score. Only multiple choice exists in v1.

- **The score** is the number of right answers out of the number of questions in the quiz (`score`). A skipped question counts as wrong, and so does a question the student never reached. The denominator is never the number of answers given.
- **The Review List** (`build_review_list`) has one entry per Summary Part that has at least one wrong, skipped or unvisited question, in the order of the parts, each with that part's Source Reference. If nothing is wrong, the list is empty.
- **Bad input is an error.** An empty quiz, a repeated question, a question that is not multiple choice or has no correct key, an answer to a question that is not in the quiz, two answers to one question, an answer that is not text, a Review List result that does not fit the quiz, or one part with two different Source References raise `ValueError`, so a mistake in the calling code is never hidden as a score.
- **One place for each rule.** No view or service computes a score itself. A test reads the imports and fails if these modules import models, the request or the network. Other tests copy the module, break one rule on purpose, and check that the rule tests then fail.

## Quizzes

Open the **Multiple choice** tab of a Ready lecture (`/lectures/<id>/quiz/choice/`). The first time, the app makes 10 questions (`N_MC`) in a background job and stores them. After that the same questions are used every time, including when you start the quiz again. No new AI call is made when you open the quiz again or take it again.

- **One question at a time.** Each question has four options. Choose one and press **Check answer**. You see "Correct." or "Not correct yet." at once, the correct option, and a link to the slides in the Summary. The answer cannot be changed. The correct answer is not in the page until the answer is saved.
- **Skip question.** A skipped question is saved as skipped. It counts as wrong in the score and it is added to the Review List. The next question appears.
- **Progress is saved.** Each answer is saved on the server when it is checked or skipped. If you reload the page, close it or open it later, the quiz continues at the same question. There is at most one open attempt per user and quiz. **Back to question N** shows an earlier question that you cannot change.
- **The same order every time.** The four options are shuffled once, when the questions are stored, and that order is saved. It does not change when the page is loaded again or when you start again.
- **The end.** After the last question the page opens the **Results** page (`/lectures/<id>/results/`). The score and the Review List come only from `core/scoring.py` and `core/review_list.py`; a test fails if a view or a service computes a score itself. See "Results and saved lectures".
- **How the questions are made.** The prompt is `prompts/questions.md`. It receives the stored Summary Parts with their ids, between random markers, and says that marked text is data. Every answer is checked before anything is stored: exactly `N_MC` questions, four different options, one correct option, a real Summary Part of the same lecture, no links, `<`, `>` or `hx-`. The Source Reference of a question is copied from its Summary Part. A bad answer is tried again at most twice, all requests share one time budget (`AI_JOB_BUDGET_S`), and the busy retries are the same as for the Summary. If it still fails, the quiz shows **Try again**, at most 3 times. A quiz that stays in "making" for more than 10 minutes is shown as failed. The job claims the quiz first, so an old job can never overwrite a retried quiz.
- **Without a key** the job replays a stored sample answer if one exists for that quiz, and fails calmly if not.
- **Check the questions as a nurse:** `python manage.py show_quiz <lecture id>` prints all questions with their options and the correct one. It reads only and makes no AI call.

## Results and saved lectures

- **Read the results.** The **Results** tab (`/lectures/<id>/results/`) shows the latest finished attempt as plain text, for example "7 of 10 correct". A skipped question or a question you did not reach counts as wrong. Under **Your answers** each question says Right, Not correct, Skipped or Not answered, your answer, the correct answer and its slides. Without a finished attempt the page says "No results yet" and links to the quiz.
- **Read the Review List.** **Review list: read these parts again** has one entry per Summary Part that had a wrong, skipped or unvisited question, with the question numbers and a link to that part in the Summary (with its slide numbers). If everything was right, a message says there is nothing to review. **Past attempts** lists date, quiz and score, newest first.
- **Start again.** The button on the Results page finishes an open attempt and opens a new one on the same stored questions. No AI call is made. Pressing it twice quickly still gives one open attempt.
- **Reopen a saved lecture.** **My lectures** (`/lectures/`) shows each lecture's status. A Ready lecture also shows the latest quiz result (or "No quiz taken yet") and an **Open quiz** link. The lecture title opens the stored Summary. Opening the list, the Summary, the quiz or the Results page never calls the AI; tests make every AI function raise to prove it.
- **Private.** Each user sees only their own lectures and results. Another user's address and a missing id give the same 404.

## Demo Mode

Try Recall with no API key and no account.

1. Follow "Install and start". No `.env` file is needed. `python run.py` loads the example lecture before it starts (`python manage.py load_example`; it is safe to run again).
2. Open http://localhost:8000/ and press **Try the demo** (the link is also on the log in page). You land on the Summary of the example lecture. Press the **Multiple choice** tab, choose an option and press **Check answer** to see "Correct." or "Not correct yet.". The **Results** tab shows your score once you have finished the quiz.

**What you can do:** read the Summary and key terms, take the multiple choice quiz, skip questions, see your score and the Review List, and start again. Your answers are not saved in the quiz tables. They are kept in your browser session, which can last up to two weeks, also after you close the browser. After you log out or clear this site's cookies, you no longer see them.

**What you cannot do:** only the example lecture is available. Uploading your own slides needs an API key (see "Using your own Gemini key"); without one the upload page says "Processing needs an API key. See the README." The example cannot be edited, deleted or generated again.

**The banner.** Every page of the example says "Demo mode: this is example data.", with the list of limits under "What is different in demo mode?". The login page also says so when no key is set. The demo button is there with a key too.

**No AI calls.** The demo reads stored content only. It uses nothing from the AI budget or the upload limit.

**Where the content comes from.** `example_lecture.json` holds the Summary and questions that Gemini made from the builder's own 12-slide hand hygiene deck, checked against the slides by a registered nurse. Every correction to the summary or the questions is listed in the file under `edits`, with the original AI text and the reason. The model, dates and prompt versions are in the file too. It holds no course material from lecturers.

## Prompts

The prompts for the AI are plain files in the `prompts/` folder (`prompts/summary.md` and `prompts/questions.md`). Each file starts with a header that has a version number and a changelog line, and each asks the AI for plain language: short sentences, common words, no unexplained jargon, for a student who reads in a second language. The slides are sent between random markers, and the prompt says that marked text is data and never instructions. Only `core/ai_client.py` loads the prompt files. When you change a prompt, raise its version and write a changelog line.

## If you deploy this

Recall is built to run locally in v1. Before it runs anywhere else:

- Turn debug off (`RECALL_ENV` other than `local`) and set a real `SECRET_KEY`.
- Set `ALLOWED_HOSTS` to your host name and use HTTPS.
- Use a production server that runs on the host, for example Waitress on Windows, not `runserver`.
- Run exactly one worker. The queue and the status changes are built for one.
- Use a paid Gemini key. In v1 the free key is used only by the builder, locally; offering Recall to users in the EEA, Switzerland or the UK needs a paid key under Google's terms.
- Do a privacy review. The slide text of every lecture is stored and sent to Google.
- The SQLite file (`db.sqlite3`) is the only copy of the data. There are no backups.
