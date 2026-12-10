#!/usr/bin/env python3
"""Guardia privacy (hook PreToolUse di Claude Code). Il repository è pubblico: blocca il testo nuovo che contiene
email, indirizzi di rete privati, MAC, token o chiavi, oppure nomi veri di clienti, progetti e persone.
I nomi non stanno mai nel repository (un elenco di impronte pubblico si potrebbe indovinare con un dizionario): le loro
impronte SHA-256 stanno sul Mac in ~/.claude/privacy-hashes.txt e, per le sessioni nel cloud, nella variabile
d'ambiente PRIVACY_HASHES (impronte separate da virgole) dell'ambiente di Claude Code.

Controlla soltanto ciò che si aggiunge: quello che c'è già nel file (o nel commit precedente) passa.

    python3 -I .claude/hooks/privacy_guard.py --add "Nome Cognome"   aggiunge l'impronta di una parola o frase
    python3 -I .claude/hooks/privacy_guard.py --export                stampa il valore per PRIVACY_HASHES
    python3 -I .claude/hooks/privacy_guard.py --scan                  controlla tutti i file tracciati da git
Funziona con Python 3.9 (quello di macOS) e solo con la libreria standard.
"""
import hashlib, json, os, re, subprocess, sys, unicodedata

ROOT = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HASHES = os.environ.get("PRIVACY_HASHES_FILE") or os.path.expanduser("~/.claude/privacy-hashes.txt")
ALLOW = os.path.join(ROOT, ".claude", "privacy-allow.txt")  # indirizzi già pubblici di proposito (email di supporto)
MAX_WORDS = 4

# Esempi inventati e indirizzi tecnici che vanno sempre bene.
ALLOWED_EMAIL = re.compile(r"(@(example|esempio)\.(com|org|net|it)$|@users\.noreply\.github\.com$|^noreply@|^no-reply@"
                           r"|@anthropic\.com$|\.(test|invalid|local)$)", re.I)
ALLOWED_IP = {"192.168.1.20", "192.168.1.1", "192.168.0.1", "10.0.0.1", "192.168.1.255", "192.168.0.255"}
ALLOWED_MAC = {"00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff", "00:11:22:33:44:55", "aa:bb:cc:dd:ee:ff", "12:34:56:78:9a:bc"}

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
IPV4 = re.compile(r"(?<![\d.])(?:10|172|192)\.\d{1,3}\.\d{1,3}\.\d{1,3}(?![\d.])")
MAC = re.compile(r"(?<![0-9A-Fa-f:])(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}(?![0-9A-Fa-f:])")
SECRETS = [
    ("token GitHub", re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})")),
    ("chiave API", re.compile(r"\b(sk-(ant-|proj-)?[A-Za-z0-9_-]{24,}|AIza[0-9A-Za-z_-]{35}|xox[abprs]-[A-Za-z0-9-]{10,})")),
    ("chiave AWS", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("chiave privata", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
]


def private_ip(ip):
    a, b = (int(x) for x in ip.split(".")[:2])
    return a == 10 or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168)


def words(text):
    norm = unicodedata.normalize("NFKD", text.lower())
    norm = "".join(c for c in norm if not unicodedata.combining(c))
    return re.findall(r"[a-z0-9]+", norm)


def digest(phrase):
    return hashlib.sha256(" ".join(words(phrase)).encode()).hexdigest()


def load_hashes():
    found = {h.strip() for h in os.environ.get("PRIVACY_HASHES", "").split(",") if h.strip()}
    try:
        with open(HASHES, encoding="utf-8") as f:
            found |= {l.split()[0] for l in f if l.strip() and not l.startswith("#")}
    except FileNotFoundError:
        pass
    return found


def load_allow():
    try:
        with open(ALLOW, encoding="utf-8") as f:
            return {l.strip().lower() for l in f if l.strip() and not l.startswith("#")}
    except FileNotFoundError:
        return set()


def findings(text):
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
    hashes = load_hashes()
    if hashes:
        w = words(text)
        for n in range(1, MAX_WORDS + 1):
            for i in range(len(w) - n + 1):
                if hashlib.sha256(" ".join(w[i:i + n]).encode()).hexdigest() in hashes:
                    out.add("un nome dell'elenco privato (parola %d di %d)" % (i + 1, len(w)))
                    break
    return out


def new_findings(new, old):
    return findings(new) - findings(old or "")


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


def commit_text(command, cwd):
    """Righe aggiunte che il commit porterebbe nel repository."""
    diff = git("diff", "--cached", "-U0", cwd=cwd)
    if re.search(r"\s(-a|--all|-[a-zA-Z]*a[a-zA-Z]*)\b", command):
        diff += git("diff", "-U0", cwd=cwd)
    added = [l[1:] for l in diff.splitlines() if l.startswith("+") and not l.startswith("+++")]
    removed = [l[1:] for l in diff.splitlines() if l.startswith("-") and not l.startswith("---")]
    msg = re.findall(r"""-m\s+(?:"((?:[^"\\]|\\.)*)"|'([^']*)')""", command)
    added += [a or b for a, b in msg]
    return "\n".join(added), "\n".join(removed)


def check_event(event):
    tool = event.get("tool_name", "")
    data = event.get("tool_input", {}) or {}
    path = data.get("file_path", "")
    if path.endswith("privacy-allow.txt"):
        return set()
    if tool == "Write":
        return new_findings(data.get("content", ""), read(path))
    if tool == "Edit":
        return new_findings(data.get("new_string", ""), read(path))
    if tool == "MultiEdit":
        new = "\n".join(e.get("new_string", "") for e in data.get("edits", []))
        return new_findings(new, read(path))
    if tool == "Bash":
        cmd = data.get("command", "")
        if re.search(r"\bgit\b[^;&|]*\bcommit\b", cmd):
            added, removed = commit_text(cmd, event.get("cwd") or ROOT)
            return new_findings(added, removed)
        if re.search(r"\bgh\b.*\b(pulls|issues|comments|releases)\b", cmd):
            return findings(cmd)
    return set()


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
                f.write("# Impronte SHA-256 di nomi privati (minuscolo, senza accenti, parole separate da uno spazio).\n"
                        "# Si aggiungono con: python3 -I .claude/hooks/privacy_guard.py --add \"Nome\"\n")
            f.write(h + "\n")
        os.chmod(HASHES, 0o600)
        print("Aggiunta l'impronta in %s (il nome non è salvato). Per il cloud: --export." % HASHES)
        return
    if "--export" in sys.argv:
        print(",".join(sorted(load_hashes())))
        return
    if "--scan" in sys.argv:
        bad = 0
        for rel in git("ls-files").splitlines():
            if rel.startswith("Vendor/"):
                continue
            for f in sorted(findings(read(os.path.join(ROOT, rel)))):
                print("%s: %s" % (rel, f)); bad += 1
        print("%d segnalazioni" % bad)
        sys.exit(1 if bad else 0)
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return
    found = check_event(event)
    if found:
        sys.stderr.write(
            "Guardia privacy: il repository è pubblico e il testo nuovo contiene " + "; ".join(sorted(found)) + ".\n"
            "Usa esempi inventati (Marta, Luca, Nexa, Studio Rossi, 192.168.1.20, nome@example.com). "
            "Se è davvero un falso allarme, chiedi a Giulio e aggiorna gli esempi ammessi in .claude/hooks/privacy_guard.py.\n")
        sys.exit(2)


if __name__ == "__main__":
    main()
