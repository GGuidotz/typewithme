# Claude Code in questo repository

Configurazione comune alle app (identica in whats-going-on, nod, smartmemo, knock, typewithme, tivu: se la cambi,
copiala negli altri repository).

| File | Cosa fa |
|---|---|
| `settings.json` | Attiva gli hook e il server MCP della documentazione Apple. |
| `hooks/privacy_guard.py` | Prima di ogni modifica, commit o testo su GitHub: blocca i dati certamente privati e chiede conferma su quelli sospetti (regole più un modello). Controlla solo il testo nuovo. |
| `privacy-allow.txt` | Indirizzi pubblici di proposito (l'email di supporto) che la guardia lascia passare. |
| `hooks/swift_checks.py` | Dopo ogni modifica a un file Swift: sintassi (tree-sitter), Core senza AppKit/SwiftUI, traduzioni del file. A fine lavoro: anche VERSION e CHANGELOG. |
| `agents/revisore-swift.md` | Subagent che rilegge il diff come il compilatore che nel cloud manca, più le regole delle app. |
| `skills/prepara-rilascio/` | `/prepara-rilascio [versione]`: VERSION, CHANGELOG, controlli, revisione e i comandi da lanciare sul Mac. |
| `../.mcp.json` | Server `sosumi` (sosumi.ai): documentazione Apple aggiornata per Claude. |

## Guardia privacy

Funziona da sola, senza elenchi da compilare. Sul testo nuovo:

| Livello | Cosa trova | Cosa fa |
| --- | --- | --- |
| 1, certo | email, IP privati, MAC, token e chiavi, IBAN, codici fiscali, telefoni con prefisso | blocca |
| 2, sospetto | valori dopo password, ssid, wifi, pin, token…; stringhe casuali; percorsi con un nome utente; cellulari; coordinate GPS | chiede conferma |
| 3, ragionevole dubbio | un modello veloce (Haiku, con il comando `claude`) legge stringhe, commenti e documenti e segnala reti, progetti, clienti, persone, luoghi presi dagli appunti | chiede conferma |

Il livello 3 aggiunge qualche secondo solo quando entra testo leggibile nuovo; ciò che giudica pulito non lo rilegge
(impronte in `~/.claude/privacy-seen.txt`). Se `claude` manca o non risponde si salta; si spegne con `PRIVACY_LLM=0`.
Controllo di tutto il repository (livelli 1 e 2): `python3 -I .claude/hooks/privacy_guard.py --scan`.

Facoltativo: frasi da bloccare sempre (fino a 4 parole), salvate solo come impronta in `~/.claude/privacy-hashes.txt`;
per il cloud il valore di `--export` va nella variabile `PRIVACY_HASHES` dell'ambiente di Claude Code. Non metterci
password: un'impronta semplice si indovina per tentativi.

```
python3 -I .claude/hooks/privacy_guard.py --add "Frase da bloccare"
python3 -I .claude/hooks/privacy_guard.py --export
```

## tree-sitter

Il controllo della sintassi Swift usa tree-sitter se c'è: `pip3 install --user tree-sitter tree-sitter-swift`.
Sul Mac conta di più `./build.sh`; nel cloud conviene metterlo nello script di avvio dell'ambiente.
