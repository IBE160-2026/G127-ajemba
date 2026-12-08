# Demo-modus og eksempelforelesning (story 5.1, issue #32)

## 2026-12-08 kl. 20:28 — Augustina Ajemba

### Oppgave
Bygge story 5.1 med `bmad-build`: en gjennomgått eksempelforelesning (egen håndhygiene-forelesning) som kan prøves uten konto, API-nøkkel eller `.env`, uten noen AI-kall. Arbeidet gikk over 2026-12-07 og 2026-12-08.

### Plan
- Plan og beslutninger: [story-example-lecture-and-demo-mode-plan.md](../../_bmad-output/initiative-recall/epic-demo-readme/story-example-lecture-and-demo-mode-plan.md)
- Plan godkjent før koding; `example_lecture.json` vist og godkjent før lagring.
- Gjennomgang med to linser (quick og edge-case-hunter med vekt på anonym tilgang); alle funn vist før noe ble rettet.

### Resultat
- `/demo/` åpner eksempelforelesningen med de vanlige sidene (sammendrag, flervalg, resultater); quizfremdriften ligger i sesjonen. Lest av alle, kan ikke endres eller få AI-jobber; bare `load_example` skriver den (`run.py` kjører den).
- Opplasting uten nøkkel avvises med en egen melding. Banner på demosidene, «Try the demo» på innloggingssiden.
- `example_lecture.json`: forelesning 15 med brukerens rettelser dokumentert under `edits`.
- `core/validation.py`: nøkkelbegrep-sjekken mot lysbildetekst kan slås av for den gjennomgåtte fila (godkjent). AI-svar sjekkes som før.
- Eldre feil rettet i testene: 41 quiz- og resultattester feilet uten nøkkel.
- Gjennomgang: 12 ulike funn. Rettet 1–5 (fastlåst demoquiz etter ny innlasting; toppmenyen på 320 px; `load_example` kunne slette en feilmerket brukerforelesning; feil setning i README; `author` manglet). Utsatt 6, 8, 10 (`deferred-work.md`). Avvist 7, 9, 11, 12 (begrunnelser i planfilas review-logg). Gjennomgangen fant ingen vei til andres forelesninger og ingen web-vei til å endre eksempelet.
- Verifisert 2026-12-08 uten `.env` og nøkkel: 396 tester kjørt, alle bestod, ingen hoppet over. `manage.py check` ren, ingen migrasjon.
- Ikke committet.

**Funn fra brukerens egen nettlesertest (lagt til 2026-12-08 kl. 20:56), begge rettet:**
1. *Quizsiden etter feil svar:* feil valg så ut som riktig svar, fordi det hadde samme blå ramme og fyll (spørsmål 8 i demoen; gjaldt også egne forelesninger, fra story 4.2). Undersøkt først: alle 10 spørsmål har samme riktige tekst i fil og database. Rettet: bare riktig svar fylles blått; feil valg har nøytral stiplet ramme og teksten «Your answer, not correct»; haken står bare på riktig svar. To nye tester for tekstene. `DESIGN.md` sier fortsatt bare «Your answer».
2. *Forsiden (`/`) manglet «Try the demo»:* lenken sto bare på innloggingssiden. Lagt til på forsiden som vanlig lenke (nås med Tab), med test; README oppdatert.
- Verifisert etter rettelsene, uten `.env` og nøkkel: 399 tester kjørt, alle bestod, ingen hoppet over. `manage.py check` ren.

**2026-12-08 kl. 21:11 — brukerens nettlesertest bestod** (kjørt uten `.env`):
- «Try the demo» på `/` og innloggingssiden med Tab og Enter; banner på alle demosider.
- Sammendragsrettelsene A, B og C vises; spørsmål 8 og 10 er brukerens versjoner.
- Quiz med tastatur (piltaster mellom svarene); feil valg har stiplet ramme og «Your answer, not correct».
- Utlogget bruker får innloggingssiden for forelesning 15 og quizen dens; opplasting uten nøkkel viser meldingen om API-nøkkel.
- 320 px innlogget og utlogget, og 200 % zoom.

Etter testen: `DESIGN.md` (svaralternativ) oppdatert så den stemmer med koden. Story 5.1 markert `done` med `tickets.py mark 5.1 done`; statusen står i planfila, `tickets.toml` har ikke statusfelt. Ikke committet.

### Åpne punkter
- Utsatt i `deferred-work.md`: sesjonsrader fra demoen ryddes aldri; utlogget demoside kjører `reap_stale()`; innloggingssiden kan havne i quizfeltet etter ny innlasting.
- Wireframe `06-quiz-multiple-choice.md` viser fortsatt «Your answer» ved feil svar.
