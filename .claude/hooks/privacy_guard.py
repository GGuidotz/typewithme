#!/usr/bin/env python3
"""Guardia privacy (hook PreToolUse di Claude Code). Il repository è pubblico: controlla il testo nuovo su tre livelli.

1. Blocca ciò che è certamente privato: email, indirizzi di rete privati, MAC, token e chiavi, IBAN, codici fiscali,
   numeri di telefono con prefisso internazionale, le frasi dell'elenco privato.
2. Chiede conferma a Giulio per ciò che è sospetto: valori scritti dopo password, ssid, wifi, pin, token e simili,
   stringhe casuali lunghe, percorsi con un nome utente, numeri di cellulare, coordinate GPS.
3. Chiede conferma anche quando un modello veloce (Haiku, con il comando claude) ha un ragionevole dubbio che il testo
   contenga dati che identificano Giulio o altri: nomi di reti, progetti o clienti presi dagli appunti, luoghi, persone.
   Guarda solo testo leggibile (stringhe e commenti nel codice, tutto il resto negli altri file). Se claude non c'è o
   non risponde, il livello 3 si salta. Si spegne con PRIVACY_LLM=0.

Controlla soltanto ciò che si aggiunge: quello che c'è già nel file (o nel commit precedente) passa. Ciò che il modello ha
giudicato pulito si ricorda in ~/.claude/privacy-seen.txt (solo impronte).

L'elenco privato è facoltativo: impronte SHA-256 in ~/.claude/privacy-hashes.txt e, nel cloud, nella variabile
PRIVACY_HASHES (impronte separate da virgole). Non metterci password: un'impronta semplice si indovina per tentativi.

    python3 -I .claude/hooks/privacy_guard.py --add "Frase"   aggiunge l'impronta di una parola o frase (max 4 parole)
    python3 -I .claude/hooks/privacy_guard.py --export        stampa il valore per PRIVACY_HASHES
    python3 -I .claude/hooks/privacy_guard.py --scan          controlla tutti i file tracciati da git (livelli 1 e 2)
Funziona con Python 3.9 (quello di macOS) e solo con la libreria standard.
"""
import hashlib, json, math, os, re, shutil, subprocess, sys, unicodedata

ROOT = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HASHES = os.environ.get("PRIVACY_HASHES_FILE") or os.path.expanduser("~/.claude/privacy-hashes.txt")
SEEN = os.environ.get("PRIVACY_SEEN_FILE") or os.path.expanduser("~/.claude/privacy-seen.txt")
ALLOW = os.path.join(ROOT, ".claude", "privacy-allow.txt")  # indirizzi già pubblici di proposito (email di supporto)
MAX_WORDS = 4
CODE_EXT = (".swift", ".py", ".sh", ".zsh", ".js", ".ts", ".c", ".h", ".m", ".mm", ".rb")
LLM_MAX_CHARS = 6000

# Esempi inventati e indirizzi tecnici che vanno sempre bene.
ALLOWED_EMAIL = re.compile(r"(@(example|esempio)\.(com|org|net|it)$|@users\.noreply\.github\.com$|^noreply@|^no-reply@"
                           r"|@anthropic\.com$|\.(test|invalid|local)$)", re.I)
ALLOWED_IP = {"192.168.1.20", "192.168.1.1", "192.168.0.1", "10.0.0.1", "192.168.1.255", "192.168.0.255"}
ALLOWED_MAC = {"00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff", "00:11:22:33:44:55", "aa:bb:cc:dd:ee:ff", "12:34:56:78:9a:bc"}
ALLOWED_USERS = {"shared", "runner", "user", "utente", "nome", "name", "username", "example", "esempio", "you", "tu",
                 "me", "admin", "guest", "marta", "luca", "giulio", "$user", "${user}", "$(whoami)", "<utente>", "<user>"}

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
IPV4 = re.compile(r"(?<![\d.])(?:10|172|192)\.\d{1,3}\.\d{1,3}\.\d{1,3}(?![\d.])")
MAC = re.compile(r"(?<![0-9A-Fa-f:])(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}(?![0-9A-Fa-f:])")
IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30}\b")
CODICE_FISCALE = re.compile(r"\b[A-Z]{6}\d{2}[ABCDEHLMPRST]\d{2}[A-Z]\d{3}[A-Z]\b", re.I)
PHONE_INTL = re.compile(r"(?<![\w.+])(?:\+|00)(?:39|41|33|44|49|34|1)[\s.-]?\d{2,4}(?:[\s.-]?\d{2,4}){2,3}(?![\w.])")
PHONE_MOBILE = re.compile(r"(?<![\w.+-])3\d{2}[\s.-]?\d{3}[\s.-]?\d{3,4}(?![\w.-])")
SECRETS = [
    ("token GitHub", re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})")),
    ("chiave API", re.compile(r"\b(sk-(ant-|proj-)?[A-Za-z0-9_-]{24,}|AIza[0-9A-Za-z_-]{35}|xox[abprs]-[A-Za-z0-9-]{10,})")),
    ("chiave AWS", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("chiave privata", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]

# Livello 2: sospetti.
SECRET_KEYS = (r"password|passwd|pwd|passcode|passphrase|psk|ssid|wi-?fi|wlan|rete|network|pin|secret|segreto|token"
               r"|api[_ -]?key|chiave|credenziali|credentials|login|username|utente")
# Nel codice la parola chiave può stare dentro un nome (wifiPassword, API_TOKEN); nel testo possono esserci fino a tre
# parole prima del valore («la password del router è ...»).
SECRET_QUOTED = re.compile(r"(?i)(?<![A-Za-z])[\w-]*?(%s)[\w-]*[\"']?\s*(?::|=|\bè\b|\bis\b)\s*(?:\"([^\"\n]{3,})\"|'([^'\n]{3,})')"
                           % SECRET_KEYS)
SECRET_PROSE = re.compile(r"(?i)\b(%s)\b(?:\s+[^\s:=]+){0,3}?\s*(?::|=|\bè\b|\bis\b)\s*`?([^\s`\"',;)]{3,})" % SECRET_KEYS)
UI_TEXT = (".strings", ".xcstrings", ".stringsdict", "privacy_guard.py")  # testi dell'interfaccia, non valori
IDENTIFIER = re.compile(r"[a-z]+(?:[._-][a-z]+)*|[a-z]+(?:[A-Z][a-z]+)+")  # chiavi di UserDefaults, nomi di campi
PLACEHOLDER = re.compile(r"(?i)^(x+|\*+|•+|\.+|-+|_+|<.*|\[.*|\$.*|\{.*|\(.*|%@|%s|%d|\\\(.*\)|example.*|esempio.*|your.*"
                         r"|tua.*|tuo.*|my.*|mia.*|changeme|password|passwd|secret|segreto|token|ssid|pin|wi-?fi|rete"
                         r"|test.*|dummy|demo|placeholder|null|nil|none|true|false|nessun[oa]?|vuot[oa]|empty"
                         r"|utente|user(name)?|nome|name|chiave|key|\.\.\.|…)$")
HOME_PATH = re.compile(r"(?:/Users/|/home/|C:\\\\?Users\\\\?)([^/\\\s\"'`)]+)")
GPS = re.compile(r"(?<![\d.])(-?\d{1,2}\.\d{4,})\s*,\s*(-?\d{1,3}\.\d{4,})(?![\d.])")
RANDOM_TOKEN = re.compile(r"(?<![A-Za-z0-9+/_=-])[A-Za-z0-9+/_=-]{24,}(?![A-Za-z0-9+/_=-])")


def private_ip(ip):
    a, b = (int(x) for x in ip.split(".")[:2])
    return a == 10 or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168)


def iban_ok(s):
    s = s.replace(" ", "")
    n = "".join(str(int(c, 36)) for c in s[4:] + s[:4])
    return n.isdigit() and int(n) % 97 == 1


def entropy(s):
    return -sum(s.count(c) / len(s) * math.log2(s.count(c) / len(s)) for c in set(s))


def secretish(value):
    """Un valore scritto in un testo sembra una password o un nome di rete, non una parola qualunque."""
    return bool(re.search(r"\d|[^\w\s.,;:!?'’-]|[a-z][A-Z]", value))


def looks_random(s):
    if "/" in s:  # percorsi o URL: si guarda ogni pezzo
        return any(len(p) >= 24 and looks_random(p) for p in s.split("/"))
    if re.fullmatch(r"[A-Z0-9_]+", s):  # costanti e variabili d'ambiente
        return False
    if max(len(p) for p in re.split(r"[-_.=]", s)) < 16:  # nomi composti (VAR-bin-macos-arm64), non chiavi
        return False
    if not (re.search(r"[a-z]", s) and re.search(r"[A-Z]", s) and re.search(r"\d", s)):
        return False
    if re.fullmatch(r"[A-Za-z]+(?:[A-Z][a-z]+)*\d*", s):  # identificatori camelCase
        return False
    return entropy(s) >= 4.0


def words(text):
    norm = unicodedata.normalize("NFKD", text.lower())
    norm = "".join(c for c in norm if not unicodedata.combining(c))
    return re.findall(r"[a-z0-9]+", norm)


def digest(phrase):
    return hashlib.sha256(" ".join(words(phrase)).encode()).hexdigest()


def sha(s):
    return hashlib.sha256(s.strip().encode()).hexdigest()


def load_lines(path):
    try:
        with open(path, encoding="utf-8") as f:
            return {l.split()[0] for l in f if l.strip() and not l.startswith("#")}
    except FileNotFoundError:
        return set()


def load_hashes():
    return {h.strip() for h in os.environ.get("PRIVACY_HASHES", "").split(",") if h.strip()} | load_lines(HASHES)


def remember(items):
    items = [sha(i) for i in items if i.strip()]
    if not items:
        return
    try:
        os.makedirs(os.path.dirname(SEEN), exist_ok=True)
        with open(SEEN, "a", encoding="utf-8") as f:
            f.write("".join(h + "\n" for h in items))
        os.chmod(SEEN, 0o600)
    except OSError:
        pass


def load_allow():
    try:
        with open(ALLOW, encoding="utf-8") as f:
            return {l.strip().lower() for l in f if l.strip() and not l.startswith("#")}
    except FileNotFoundError:
        return set()


def findings(text):
    """Livello 1: ciò che è certamente privato. Restituisce le etichette."""
    out = set()
    allow = load_allow()
    for m in EMAIL.finditer(text):
        if not ALLOWED_EMAIL.search(m.group(0)) and m.group(0).lower() not in allow:
            out.add("email " + m.group(0))
    for m in IPV4.finditer(text):
        ip = m.group(0)
        if all(int(x) <= 255 for x in ip.split(".")) and private_ip(ip) and ip not in ALLOWED_IP:
            out.add("indirizzo di rete " + ip)
    for m in MAC.finditer(text):
        if m.group(0).lower() not in ALLOWED_MAC:
            out.add("indirizzo MAC " + m.group(0))
    for label, rx in SECRETS:
        if rx.search(text):
            out.add(label)
    for m in IBAN.finditer(text):
        if iban_ok(m.group(0)):
            out.add("un IBAN")
    for m in CODICE_FISCALE.finditer(text):
        out.add("un codice fiscale")
    for m in PHONE_INTL.finditer(text):
        if len(re.sub(r"\D", "", m.group(0))) >= 10:
            out.add("un numero di telefono")
    hashes = load_hashes()
    if hashes:
        w = words(text)
        for n in range(1, MAX_WORDS + 1):
            for i in range(len(w) - n + 1):
                if hashlib.sha256(" ".join(w[i:i + n]).encode()).hexdigest() in hashes:
                    out.add("una frase dell'elenco privato (parola %d di %d)" % (i + 1, len(w)))
                    break
    return out


def doubts(text, prose=True, ui=False):
    """Livello 2: ciò che è sospetto. Restituisce {etichetta: testo trovato}."""
    out = {}
    for m in ([] if ui else SECRET_QUOTED.finditer(text)):
        value = (m.group(2) or m.group(3)).strip()
        if (not PLACEHOLDER.match(value) and not IDENTIFIER.fullmatch(value)
                and m.group(1).lower() not in value.lower() and (secretish(value) or " " not in value)):
            out["un valore dopo «%s»: %s" % (m.group(1), value)] = m.group(0)
    if prose and not ui:
        for m in SECRET_PROSE.finditer(text):
            value = m.group(2).rstrip(".,;:!?")
            if not PLACEHOLDER.match(value) and not IDENTIFIER.fullmatch(value) and secretish(value):
                out["un valore dopo «%s»: %s" % (m.group(1), value)] = m.group(0)
    for m in HOME_PATH.finditer(text):
        if m.group(1).lower() not in ALLOWED_USERS and not m.group(1).startswith(("$", "~", "%")):
            out["un percorso con il nome utente %s" % m.group(1)] = m.group(0)
    for m in PHONE_MOBILE.finditer(text):
        out["un possibile numero di cellulare: %s" % m.group(0)] = m.group(0)
    for m in GPS.finditer(text):
        lat, lon = abs(float(m.group(1))), abs(float(m.group(2)))
        if lat <= 90 and lon <= 180 and max(lat, lon) > 1:  # non colori o proporzioni tra 0 e 1
            out["possibili coordinate GPS: %s" % m.group(0)] = m.group(0)
    for m in RANDOM_TOKEN.finditer(text):
        if looks_random(m.group(0)):
            out["una stringa casuale (chiave o password?): %s…" % m.group(0)[:8]] = m.group(0)
    return out


def new_findings(new, old):
    return findings(new) - findings(old or "")


def new_doubts(new, old, path=""):
    prose, ui = not path.endswith(CODE_EXT), path.endswith(UI_TEXT)
    seen, before = load_lines(SEEN), doubts(old or "", prose, ui)
    return {k: v for k, v in doubts(new, prose, ui).items() if k not in before and sha(v) not in seen}


# Livello 3: il modello.
COMMENT_OR_STRING = re.compile(r'//[^\n]*|/\*.*?\*/|#\s[^\n]*$|"""(?:.|\n)*?"""|"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)*\'',
                               re.S | re.M)


def readable(path, text):
    """Pezzi di testo leggibile: stringhe e commenti nel codice, righe non vuote negli altri file."""
    if path.endswith(CODE_EXT):
        parts = [m.group(0) for m in COMMENT_OR_STRING.finditer(text)]
    else:
        parts = text.splitlines()
    return [p.strip() for p in parts if len(re.findall(r"[A-Za-zÀ-ÿ]", p)) >= 4]


def new_readable(path, new, old):
    before, seen = set(readable(path, old or "")), load_lines(SEEN)
    out = []
    for p in readable(path, new):
        if p not in before and sha(p) not in seen and p not in out:
            out.append(p)
    return out


LLM_PROMPT = """Sei la guardia privacy di un repository GitHub PUBBLICO: le app macOS open source di Giulio Guidotti
(tivu, nod, knock, smartmemo, typewithme, whats-going-on, magictouch). Ti do il testo che sta per entrare nel repository.
Devi dire se c'è un RAGIONEVOLE DUBBIO che contenga informazioni che identificano Giulio o altre persone reali e che non
dovrebbero essere pubbliche. Esempi da segnalare: nomi di reti Wi-Fi, password o codici, nomi di progetti, clienti,
aziende o persone che non c'entrano con l'app (presi da appunti o documenti), indirizzi, luoghi frequentati, nomi di
dispositivi personali, cartelle personali, dettagli di salute, lavoro, conti o vita privata.
Vanno bene e NON si segnalano: il nome Giulio Guidotti e GGuidotz come autore, giulioguidotz@yahoo.com, i nomi delle app,
nomi di API e framework Apple, testi dell'interfaccia, documentazione tecnica, gli esempi inventati (Marta, Luca, Nexa,
Studio Rossi, 192.168.1.20, nome@example.com), marchi noti citati in modo generico.
Rispondi SOLO con JSON su una riga: {"dubbio": true|false, "motivo": "frase breve in italiano che cita il pezzo sospetto"}."""


def llm_check(parts):
    """Restituisce il motivo del dubbio, oppure None (anche se il modello non è disponibile)."""
    if not parts or os.environ.get("PRIVACY_LLM") == "0" or os.environ.get("PRIVACY_GUARD_INNER"):
        return None
    claude = shutil.which("claude") or next((p for p in (os.path.expanduser("~/.local/bin/claude"),
                                                         "/opt/homebrew/bin/claude", "/usr/local/bin/claude")
                                             if os.path.exists(p)), None)
    if not claude:
        return None
    text = "\n".join(parts)[:LLM_MAX_CHARS]
    env = dict(os.environ, PRIVACY_GUARD_INNER="1")
    try:
        r = subprocess.run([claude, "-p", "--model", "haiku", "--tools", "", "--setting-sources", "user",
                            "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence",
                            "--system-prompt", LLM_PROMPT, "Testo:\n<<<\n%s\n>>>" % text],
                           capture_output=True, text=True, timeout=45, env=env, stdin=subprocess.DEVNULL)
        m = re.search(r"\{.*\}", r.stdout, re.S)
        verdict = json.loads(m.group(0)) if m else None
    except Exception:
        return None
    if not isinstance(verdict, dict):
        return None
    if verdict.get("dubbio") is True:
        return str(verdict.get("motivo") or "il modello ha un dubbio sul testo nuovo")
    remember(parts)  # giudicato pulito: non si richiede più
    return None


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except (FileNotFoundError, IsADirectoryError):
        return ""


def git(*args, cwd=ROOT):
    try:
        return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=20).stdout
    except Exception:
        return ""


def commit_files(command, cwd):
    """[(percorso, righe aggiunte, righe tolte)] che il commit porterebbe nel repository, più il messaggio."""
    diff = git("diff", "--cached", "-U0", cwd=cwd)
    if re.search(r"\s(-a|--all|-[a-zA-Z]*a[a-zA-Z]*)\b", command):
        diff += git("diff", "-U0", cwd=cwd)
    files, path = {}, ""
    for l in diff.splitlines():
        if l.startswith("+++ "):
            path = l[6:] if l.startswith("+++ b/") else l[4:]
            files.setdefault(path, ([], []))
        elif l.startswith("+") and path:
            files[path][0].append(l[1:])
        elif l.startswith("-") and not l.startswith("---") and path:
            files[path][1].append(l[1:])
    out = [(p, "\n".join(a), "\n".join(r)) for p, (a, r) in files.items()]
    msg = re.findall(r"""-m\s+(?:"((?:[^"\\]|\\.)*)"|'([^']*)')""", command)
    if msg:
        out.append(("COMMIT_MSG", "\n".join(a or b for a, b in msg), ""))
    return out


def check_event(event):
    """Restituisce (certi, sospetti, testo per il modello)."""
    tool = event.get("tool_name", "")
    data = event.get("tool_input", {}) or {}
    path = data.get("file_path", "")
    if path.endswith(("privacy-allow.txt", "privacy_guard.py")):
        return set(), {}, []
    if tool in ("Write", "Edit", "MultiEdit"):
        if tool == "Write":
            new = data.get("content", "")
        elif tool == "Edit":
            new = data.get("new_string", "")
        else:
            new = "\n".join(e.get("new_string", "") for e in data.get("edits", []))
        old = read(path)
        return new_findings(new, old), new_doubts(new, old, path), new_readable(path, new, old)
    if tool == "Bash":
        cmd = data.get("command", "")
        if re.search(r"\bgit\b[^;&|]*\bcommit\b", cmd):
            found, sus, parts = set(), {}, []
            for p, added, removed in commit_files(cmd, event.get("cwd") or ROOT):
                if p.startswith("Vendor/") or p.endswith(("privacy-allow.txt", "privacy_guard.py")):
                    continue
                found |= new_findings(added, removed)
                sus.update(new_doubts(added, removed, p))
                parts += new_readable(p, added, removed)
            return found, sus, parts
        if re.search(r"\bgh\b.*\b(pr|issue|release)\b.*\b(create|edit|comment)\b|\bgh\b.*\b(pulls|issues|comments|releases)\b",
                     cmd):
            return findings(cmd), new_doubts(cmd, ""), new_readable("", cmd, "")
    return set(), {}, []


def ask(reason):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "ask",
        "permissionDecisionReason": "Guardia privacy, il repository è pubblico: " + reason
                                    + ". Approva solo se è un esempio inventato o un dato già pubblico.",
    }}, ensure_ascii=False))


def main():
    if "--add" in sys.argv:
        phrase = " ".join(sys.argv[sys.argv.index("--add") + 1:])
        if not words(phrase):
            sys.exit("Scrivi la parola o la frase dopo --add")
        if len(words(phrase)) > MAX_WORDS:
            sys.exit("Al massimo %d parole" % MAX_WORDS)
        h = digest(phrase)
        if h in load_hashes():
            print("Già nell'elenco.")
            return
        new = not os.path.exists(HASHES)
        os.makedirs(os.path.dirname(HASHES), exist_ok=True)
        with open(HASHES, "a", encoding="utf-8") as f:
            if new:
                f.write("# Impronte SHA-256 di frasi private (minuscolo, senza accenti, parole separate da uno spazio).\n"
                        "# Si aggiungono con: python3 -I .claude/hooks/privacy_guard.py --add \"Frase\"\n")
            f.write(h + "\n")
        os.chmod(HASHES, 0o600)
        print("Aggiunta l'impronta in %s (la frase non è salvata). Per il cloud: --export." % HASHES)
        return
    if "--export" in sys.argv:
        print(",".join(sorted(load_hashes())))
        return
    if "--scan" in sys.argv:
        bad = 0
        for rel in git("ls-files").splitlines():
            if rel.startswith("Vendor/") or rel.endswith("privacy_guard.py"):
                continue
            text = read(os.path.join(ROOT, rel))
            for f in sorted(findings(text)):
                print("%s: BLOCCO %s" % (rel, f)); bad += 1
            for f in sorted(new_doubts(text, "", rel)):
                print("%s: dubbio, %s" % (rel, f)); bad += 1
        print("%d segnalazioni" % bad)
        sys.exit(1 if bad else 0)
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return
    found, sus, parts = check_event(event)
    if found:
        sys.stderr.write(
            "Guardia privacy: il repository è pubblico e il testo nuovo contiene " + "; ".join(sorted(found)) + ".\n"
            "Usa esempi inventati (Marta, Luca, Nexa, Studio Rossi, 192.168.1.20, nome@example.com). "
            "Se è davvero un falso allarme, chiedi a Giulio e aggiorna gli esempi ammessi in .claude/hooks/privacy_guard.py.\n")
        sys.exit(2)
    if sus:
        ask("il testo nuovo contiene " + "; ".join(sorted(sus)))
        return
    reason = llm_check(parts)
    if reason:
        ask(reason)


if __name__ == "__main__":
    main()
