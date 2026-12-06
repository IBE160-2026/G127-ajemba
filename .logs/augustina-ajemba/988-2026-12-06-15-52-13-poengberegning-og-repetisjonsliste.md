# Poengberegning og repetisjonsliste

## 2026-12-06 kl. 15:52 — Augustina Ajemba

### Oppgave
Kjør bmad-build for story 4.1 «Scoring and Review List as pure code» (issue #25), kun flervalg (epic 7 og 8 er droppet), ren kode uten database, modeller, AI eller nett. Skipped teller som feil. Bevis at reglene virker ved å bryte dem med vilje. Kjør review med reviewer-subagenter.

### Plan
- Plan (full rute, implementert direkte uten kode-subagent): `_bmad-output/initiative-recall/epic-multiple-choice-results/story-scoring-and-review-list-as-pure-code-plan.md`. Risiko høy; godkjent av brukeren etter sjekkpunkt 1.
- Review: fire linser (blind, edge-case, verification-gap, intent-alignment) som subagenter; funn triagert i plan-fila (Review Triage Log).

### Resultat
- `core/types.py`: `KIND_MC`, `QuestionRecord`, `AnswerRecord`, `AttemptResult`, `ReviewEntry` (frosne dataklasser).
- `core/scoring.py`: `score(questions, answers)`. Nevneren er antall spørsmål; skipped (`given=None`) og ubesøkte er feil; `ValueError` for tom quiz, duplikat-id, ukjent spørsmål, duplikatsvar, annet enn `mc`, manglende fasit og svar som ikke er tekst.
- `core/review_list.py`: `build_review_list(questions, result)` — én oppføring per Summary Part, sortert på `part_id`, med delens Source Reference; tom liste når alt er riktig; `ValueError` ved resultat som ikke passer quizen.
- `core/test_scoring.py`: de navngitte testene fra storyen, pluss mutasjonstester (kopierer modulkilden, bryter én regel, regelsjekkene må feile; en mutasjon som ikke treffer gir feil). Pluss importgrense-test og test for at bare de to modulene definerer inngangsfunksjonene.
- `README.md` (ny «Scoring»-seksjon) og `docs/required_readme_headings.txt`.
- Review: 0 høye, 6 middels, 5 lave; alle middels og relevante lave rettet i samme runde, resten avvist med begrunnelse (se plan-fila). Tester: full `manage.py test` OK (se sluttoppsummering for antall).
- Avvik fra storyteksten: `kind` godtar kun `mc` (ikke `mc/fill/essay`), på grunn av kuttet 25. nov.; `ReviewEntry` er en fjerde dataklasse; `part_source` ligger på hvert spørsmål.
- Ingenting er lagt til, committet eller pushet (CLAUDE.md).

### Åpne punkter
- Ingen kode kaller `score` eller `build_review_list` ennå, og ingen test hindrer at en view regner score selv; vakten er navnetesten og story 2 (kobling).
- Story 2 må bygge `QuestionRecord`/`AnswerRecord` fra databasen: `part_source` fra `SummaryPart.source_refs`, `correct` som eksakt valgnøkkel, `given=None` for hoppet over.
- `tickets.toml`: story 4.1 er ikke markert ferdig (kjør ikke `mark`; brukeren gjør det).
