# Flervalg: generering og quizside

## 2026-12-06 kl. 17:42 — Augustina Ajemba

### Oppgave
Kjør bmad-build for story 4.2 «Multiple choice generation and quiz screen» (issue #27): 10 spørsmål lages én gang i en bakgrunnsjobb, lagres, og vises ett om gangen med umiddelbar tilbakemelding, hopp over og lagret fremdrift. Følg skisse 06, DESIGN.md og EXPERIENCE.md med tilgjengelighetsrettingene. Bare flervalg. Sju regler fra milepæl 3 (score() og build_review_list(), versjonert prompt, data ikke instruksjoner og validering før lagring, claim-steget, ingen tekst i kø/logg/feil, eierkontroll med lik 404 og escaping, alle tester blokkerer ekte Gemini-kall). Review med reviewer-subagenter. Ekte kall bare etter brukerens ja, kun på egen testforelesning.

### Plan
- Plan (full rute, implementert direkte uten kode-subagent): `_bmad-output/initiative-recall/epic-multiple-choice-results/story-multiple-choice-generation-and-quiz-screen-plan.md`. Risiko høy; godkjent etter sjekkpunkt 1 uten å dele opp.
- Brukerens regel lagt til i planen: alternativene stokkes én gang når spørsmålene lagres, rekkefølgen lagres og endres aldri (sidelasting, ny runde); egen test.
- Review: fire linser (quick, blind-hunter, edge-case-hunter, verification-gap) som subagenter; 33 funn triagert i plan-fila (Review Triage Log).

### Resultat
- Modeller og migrering `0007_quiz` (`Quiz`, `Question`, `Attempt`, `Answer`, alle med `for_user`); `lectures/progress.py` (`ProgressStore` + databaseversjon).
- `prompts/questions.md` v1; `core/ai_client.py` (`generate_questions`, felles prøv-igjen-løkke med summary); `core/validation.py` (`validate_questions`, `shuffle_options`); `core/jobs.py` (`quiz`-jobb); `N_MC` i settings.
- `lectures/services.py`: start, retry (maks 3), claim, lagring (stokking én gang), `run_quiz`, svar/hopp over/neste/start igjen, `get_quiz_page`, `quiz_results`. Rett/galt og score kommer bare fra `score()` og `build_review_list()`.
- Skjerm: `quiz.html`, `_quiz_panel.html`, `_tabs.html`, `quiz.js`, CSS; adresser `lectures/<id>/quiz/choice/…` og `/status/quiz/<id>/`; `show_quiz`-kommando for sjekk av spørsmål.
- Tester: 333 totalt, alle OK (`manage.py test`). Nye: generering, claim, retry, stale, ingen tekst i kø/logg/feil, replay, rekkefølge på alternativer, skjerm, eierkontroll, vakt mot egen scoring, vakt mot ekte kall, escaping.
- Review: 0 høye, 8 middels, 14 lave, 4 falske, 1 kanskje-falsk, 6 avvist; rettet 13, utsatt 3 (se `deferred-work.md`), resten avvist med begrunnelse.
- Ekte Gemini-kall (godkjent av brukeren, tak 12): forelesning 15 (tester4), 1 forespørsel, quiz `ready`, 10 spørsmål lagret; 1 rad i AiCallLog. Migreringen ble kjørt på `db.sqlite3`.
- README: ny «Quizzes»-seksjon; overskrift lagt i `docs/required_readme_headings.txt`.
- Avvik: sluttkortet (score og Review List) står i stedet for Results-fanen (story 4.3); `Question.summary_part` er CASCADE, ikke PROTECT som planen skrev.
- Ingenting er lagt til, committet eller pushet (CLAUDE.md).

### Sykepleiersjekk av spørsmålene (2026-12-06 kl. 17:45)
Brukeren (sykepleier) sjekket de 10 spørsmålene fra forelesning 15 (prompt v1, gemini-3.1-flash-lite). Innholdet er faglig riktig. Funn, som innspill til evalueringen (ingen kodeendring):
- Spørsmål 4 og 8: tvetydige, fordi alternativ B også kan forsvares.
- Spørsmål 6: blander håndsprit og håndvask; «til de er helt tørre» stemmer bare for håndsprit.
- Spørsmål 2 og 3: overlapper (begge spør om når man skal rense hendene).
- Spørsmål 10: veldig generelt.
- Beslutning: prompt v1 godtas inntil videre; ingen endring i prompt eller kode nå.

### Manuell test: gammel server på port 8000 (2026-12-06 kl. 18:24)
- Funn fra brukerens manuelle test: `/lectures/12/quiz/choice/` ga 404, og 404-siden viste bare adressene fra før story 4.2. Koden var i orden (`reverse` fant adressene; 333 tester bruker testklienten, ikke den kjørende serveren).
- Årsak: en `run.py` med `runserver --noreload` og `qcluster` fra 25. nov. kl. 14:54 kjørte fortsatt (11 dager) og svarte på port 8000 med gammel kode. Windows tillater flere lyttere på samme port (tre stk.), så ingenting feilet. Den gamle workeren kjente heller ikke `quiz`-jobben.
- Gjort (etter brukerens ja): de seks prosessene (PID 47972, 55524, 55076, 49888, 40076, 17452, kun dette prosjektets `run.py`/`runserver`/`qcluster`) er stoppet; `netstat` viser at port 8000 er ledig.
- `run.py`: `port_in_use` (tilkoblingstest, IPv4 og IPv6) og klar melding; `serve` avslutter med kode 1 før migrate og barneprosesser. Tester i `config/tests.py` (`RunPyPortCheckTests`); README oppdatert.
- Ikke løst: hvorfor `run.py` overlevde at terminalen ble lukket (trolig VS Code) er ukjent. Å stoppe selve `run.py` stoppet alle barna, så jobbobjektet virker. Utsatt i `deferred-work.md`.

### Åpne punkter
- Sykepleiersjekken er gjort (se over); funnene ligger i `deferred-work.md` som innspill til epic-evaluation (prompt v2 vurderes der).
- Manuell nettlesertest: Skip-knappen (ett klikk = ett svar), fokus etter «Check answer», tastatur, 320 px og stor tekst.
- epic-delete-report må slette svar og forsøk før forelesningen (PROTECT, AD-18.2).
- `tickets.toml`: story 4.2 er ikke markert ferdig (kjør ikke `mark`; brukeren gjør det).
- Prompt v1 er ikke evaluert (fingeravtrykk og rapport kommer i epic-evaluation).
