---
name: prepara-rilascio
description: Prepara una nuova versione di questa app macOS per il rilascio (VERSION, CHANGELOG italiano e inglese, controlli, revisione) e dà a Giulio i comandi da lanciare sul Mac. Da usare solo quando Giulio la chiama con /prepara-rilascio.
disable-model-invocation: true
argument-hint: "[versione, per esempio 0.8.1; vuoto = patch successiva]"
---

Prepara il rilascio. Il rilascio vero (firma, DMG, release GitHub, cask nel tap) lo fa `./release.sh` sul Mac di Giulio:
qui prepari tutto il resto e scrivi i comandi.

1. Versione: leggi `VERSION`. Se `$ARGUMENTS` c'è, usala; altrimenti la patch successiva (0.8.0 diventa 0.8.1), o la
   minore se dall'ultima release ci sono funzioni nuove. Trova l'ultima release con `git tag --sort=-v:refname | head -1`
   o, se non ci sono tag, dalla prima sezione di `CHANGELOG.md`.
2. Note: leggi i commit da quella versione (`git log <tag>..HEAD --oneline`) e scrivi in cima a `CHANGELOG.md` la
   sezione `## <versione> · <AAAA-MM-GG>` con i gruppi e il formato già usati nel file (leggi l'intestazione e
   l'ultima sezione e imita quelle). Stessa sezione, tradotta, in `CHANGELOG.en.md` se esiste. Frasi brevi, dal punto
   di vista di chi usa l'app, niente nomi di file o di funzioni, niente emoji.
3. Aggiorna `VERSION`.
4. Controlli: `python3 -I .claude/hooks/swift_checks.py --all`, `python3 -I tools/check-strings.py`,
   `python3 -I .claude/hooks/privacy_guard.py --scan`, e `tools/check-syntax.py` se c'è. Correggi quello che trovano.
5. Lancia il subagent `revisore-swift` sulle modifiche dall'ultima release e correggi i problemi bloccanti.
6. Commit sul ramo di lavoro, push e PR in bozza, come per ogni modifica.
7. Rispondi a Giulio con l'elenco delle novità in breve e i comandi da incollare nel Terminale del Mac, nella cartella
   del repository, dopo il merge della PR:

   ```
   git checkout main && git pull
   ./build.sh --install        # prova l'app installata
   ./release.sh                # DMG firmato, release GitHub, cask qui e nel tap
   ```

   Leggi l'intestazione di `release.sh` e aggiungi le variabili che servono a questa app (per esempio
   What's Going On usa `WGO_ICON=classic ./release.sh`). Se il cask del repository va copiato a mano nel tap,
   dillo.
