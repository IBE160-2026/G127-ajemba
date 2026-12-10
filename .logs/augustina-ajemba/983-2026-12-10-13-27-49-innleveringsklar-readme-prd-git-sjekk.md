# Innleveringsklar: README-nøkkelseksjon, PRD-omfang og git-sjekk (issue #36)

## 2026-12-10 kl. 13:27 — Augustina Ajemba

### Oppgave
Bygge issue #36 med `bmad-build`: sensor lager sin egen Gemini-nøkkel, kjører appen lokalt og vurderer mot PRD. (A) README skal si nøyaktig hvilken nøkkel, modell, hva som gjøres ved `limit: 0`/429, antall AI-kall per forelesning og dagsgrenser. (B) PRD skal ha en kort «Scope at hand-in (v1)». (C) Skrivebeskyttet innleveringssjekk av git-historikk og filer. Ingen ekte Gemini-kall, `.env` aldri åpnet.

### Plan
- Plan godkjent før arbeid: [plan-gh-36-hand-in-readiness.md](../../_bmad-output/initiative-recall/plan-gh-36-hand-in-readiness.md) (oneshot, risiko lav). Brukeren valgte å la de to ucommittede filene (`docs/refleksjonsrapport.md`, `demo-candidates.md`) ligge urørt.
- Brukeren godkjente også kommentar-endringen i `config/settings.py` (bare kommentar).
- Reviewer-subagent (skrivebeskyttet) kjørt etter endringene; alle seks funn vist før noe ble rettet. Brukeren valgte: rette 1, 2, 3 og skrive om 5 til «two runs».
- Ingen `git add`, `commit` eller `push` (CLAUDE.md).

### Resultat
**README, «Using your own Gemini key»** (sjekket mot `settings.py`, `core/ai_client.py`, `lectures/services.py`, `.env.example`): nøkkeltype (Gemini API-nøkkel fra Google AI Studio, gratisnivå), kopier `.env.example` til `.env` og sett `GEMINI_API_KEY`, standardmodell `gemini-3.5-flash-lite`, reserve `gemini-3.1-flash-lite` (nå «tested 2026-11-25», sto «not tested»), `limit: 0`/429 → sett `GEMINI_MODEL` og start på nytt (`limit: 0` prøves aldri på nytt), 2 AI-kall per forelesning normalt (sammendrag + quiz ved første åpning; verste fall 12 hver), dagsgrenser (5 opplastinger, 30 AI-kall per bruker, 200 totalt, 15/min og 500/dag mot gratisnivået). README linje 102: «two lectures» → «two runs».

**`config/settings.py:230`:** kommentaren «(untested)» → «(tested 2026-11-25)». Kun kommentar.

**PRD (`prd-recall.md`):** ny seksjon «Scope at hand-in (v1)» etter §0 (bygget, kuttet med begrunnelse: fyll-inn/essay 25. nov., automatisk evaluering 9. des., epic 9 og 10 ikke bygget, én testforelesning, peker til README «What we checked and what we did not»). «essay answers» rettet i FR-6 og §6.1. Ny §17 «Changes at hand-in (2026-12-10)»; `updated` satt til 2026-12-10. Én linje under §8.1 som peker til scope-seksjonen; FR-23 presisert (bare flervalg). §16 og eldre endringslogg er urørt.

**Flyttet:** `docs/ai session/2026-10-06-promptlogg.md` → `docs/ai-sessions/` (vanlig `mv`), tom mappe fjernet. Ingen lenker pekte på gammel sti.

**Tester (uten `.env`, med `RECALL_ENV_FILE` til en ikke-eksisterende fil og tom nøkkel):** config 25 tester OK (både før og etter siste rettelser); full suite 408 tester OK på 247 s.

**Innleveringssjekk (skrivebeskyttet):** 18 lokale og 18 eksterne grener, ingen ikke-flettet inn i `main`, `main` = `origin/main`. `.env`, `db.sqlite3`, `-wal`, `-shm` aldri committet. Ingen opplastede filer (PDF lagres ikke). Kun `test-lecture-1.pdf` (33fe73c) og `encrypted.pdf` (6320d8d) er PDF-er i historikken. «AIza» finnes i e652b1b og 2ee471e, men ingen full nøkkelform (AIza + 35 tegn) i historikk eller sporede filer. `.gitignore` dekker `.env`, `.env.*`, databasen og `logs/`. Største sporede fil 324 KB, ingen store blobs.

### Åpne punkter
- Brukeren committer selv: README, PRD, `config/settings.py`, planfila, denne loggen, `issues.md`, og flyttingen av `promptlogg` (vises som slettet + ny fil til begge er staget).
- `docs/refleksjonsrapport.md` (endret) og `_bmad-output/initiative-recall/demo-candidates.md` (ny) er ikke berørt og ikke gjennomgått.
- Ekte test med egen nøkkel i nettleser gjenstår (brukeren gjør det selv); ingen ekte Gemini-kall er gjort i denne økten.
- Planfila står som `done`, men ingen review-triage er skrevet inn i den (funnene står her).
