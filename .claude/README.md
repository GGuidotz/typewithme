# Claude Code in questo repository

Configurazione comune alle app (identica in whats-going-on, nod, smartmemo, knock, typewithme, tivu: se la cambi,
copiala negli altri repository).

| File | Cosa fa |
|---|---|
| `settings.json` | Attiva gli hook e il server MCP della documentazione Apple. |
| `hooks/privacy_guard.py` | Prima di ogni modifica, commit o testo su GitHub: blocca email, indirizzi di rete privati, MAC, token, chiavi e nomi dell'elenco privato. Controlla solo il testo nuovo. |
| `privacy-allow.txt` | Indirizzi pubblici di proposito (l'email di supporto) che la guardia lascia passare. |
| `hooks/swift_checks.py` | Dopo ogni modifica a un file Swift: sintassi (tree-sitter), Core senza AppKit/SwiftUI, traduzioni del file. A fine lavoro: anche VERSION e CHANGELOG. |
| `agents/revisore-swift.md` | Subagent che rilegge il diff come il compilatore che nel cloud manca, più le regole delle app. |
| `skills/prepara-rilascio/` | `/prepara-rilascio [versione]`: VERSION, CHANGELOG, controlli, revisione e i comandi da lanciare sul Mac. |
| `../.mcp.json` | Server `sosumi` (sosumi.ai): documentazione Apple aggiornata per Claude. |

## Elenco privato dei nomi

I nomi veri (clienti, progetti, persone) non stanno nel repository, nemmeno come impronta. Sul Mac:

```
python3 -I .claude/hooks/privacy_guard.py --add "Nome da proteggere"   # una volta per nome, in qualunque repo
python3 -I .claude/hooks/privacy_guard.py --export                     # valore per le sessioni nel cloud
```

Le impronte finiscono in `~/.claude/privacy-hashes.txt` (vale per tutte le app). Per le sessioni nel cloud copia il
valore di `--export` nella variabile `PRIVACY_HASHES` dell'ambiente di Claude Code (claude.ai/code, impostazioni
dell'ambiente). Controllo di tutto il repository: `python3 -I .claude/hooks/privacy_guard.py --scan`.

## tree-sitter

Il controllo della sintassi Swift usa tree-sitter se c'è: `pip3 install --user tree-sitter tree-sitter-swift`.
Sul Mac conta di più `./build.sh`; nel cloud conviene metterlo nello script di avvio dell'ambiente.
