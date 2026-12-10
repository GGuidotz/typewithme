#!/usr/bin/env python3
"""Controlli automatici per Claude Code (Swift non compila nel cloud, quindi si controlla quello che si può).

Hook PostToolUse (Edit, Write, MultiEdit), senza argomenti, sul file appena modificato:
  - sintassi Swift con tree-sitter (solo gli errori nuovi rispetto al commit, così i falsi positivi noti non disturbano);
  - Sources/Core senza AppKit, SwiftUI, Cocoa o UIKit;
  - chiavi L("…") del file senza traduzione (tools/check-strings.py).
Hook Stop, con --stop, se il repository ha modifiche: VERSION e la sezione "## <versione> · <data>" nei CHANGELOG
(build.sh la richiede), Core, traduzioni e sintassi di tutti i file Swift cambiati.
Con --all fa i controlli di fine lavoro anche a mano: python3 -I .claude/hooks/swift_checks.py --all

Exit 2 rimanda i problemi a Claude. Python 3.9 e libreria standard; tree-sitter è facoltativo
(pip3 install --user tree-sitter tree-sitter-swift): senza, la sintassi non si controlla.
"""
import json, os, re, subprocess, sys

ROOT = os.environ.get("CLAUDE_PROJECT_DIR") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UI_IMPORT = re.compile(r"^\s*(@preconcurrency\s+)?import\s+(AppKit|SwiftUI|Cocoa|UIKit)\b", re.M)


def git(*args):
    try:
        r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=20)
        return r.stdout if r.returncode == 0 else ""
    except Exception:
        return ""


def base_ref():
    for ref in ("origin/main", "origin/master", "HEAD"):
        if git("rev-parse", "--verify", "-q", ref).strip():
            return ref
    return ""


def parser():
    try:
        import site   # python3 -I salta i pacchetti installati con "pip3 install --user": li si aggiunge qui
        if site.getusersitepackages() not in sys.path:
            sys.path.append(site.getusersitepackages())
    except Exception:
        pass
    try:
        import tree_sitter_swift
        from tree_sitter import Language, Parser
        return Parser(Language(tree_sitter_swift.language()))
    except Exception:
        return None


def syntax_errors(p, source):
    out = []
    def walk(node):
        if node.type == "ERROR" or node.is_missing:
            text = source[node.start_byte:min(node.end_byte, node.start_byte + 60)].decode("utf-8", "replace")
            if "@_silgen_name" not in text:   # falso positivo noto di tree-sitter
                out.append((node.start_point[0] + 1, "MISSING" if node.is_missing else "ERROR", text.replace("\n", " ")))
        for c in node.children:
            walk(c)
    walk(p.parse(source).root_node)
    return out


def check_syntax(p, rel, ref):
    if p is None or not rel.endswith(".swift"):
        return []
    try:
        with open(os.path.join(ROOT, rel), "rb") as f:
            now = syntax_errors(p, f.read())
    except FileNotFoundError:
        return []
    before = len(syntax_errors(p, git("show", "%s:%s" % (ref, rel)).encode())) if ref else 0
    if len(now) <= before:
        return []
    return ["%s:%d: %s di sintassi vicino a %r" % (rel, line, kind, text) for line, kind, text in now[:8]]


def check_core(rel):
    if not (rel.startswith("Sources/Core/") and rel.endswith(".swift")):
        return []
    try:
        text = open(os.path.join(ROOT, rel), encoding="utf-8").read()
    except FileNotFoundError:
        return []
    m = UI_IMPORT.search(text)
    return ["%s: Sources/Core importa %s, ma deve restare solo Foundation (lo riusano altre app)" % (rel, m.group(2))] if m else []


def check_strings(only_file=None):
    tool = os.path.join(ROOT, "tools", "check-strings.py")
    if not os.path.exists(tool):
        return []
    try:
        out = subprocess.run([sys.executable, "-I", tool], cwd=ROOT, capture_output=True, text=True, timeout=60).stdout
    except Exception:
        return []
    lines = [l for l in out.splitlines() if ("manca" in l or "segnaposto" in l) and "non usata" not in l]
    if only_file:
        lines = [l for l in lines if "(%s)" % os.path.basename(only_file) in l]
    return ["traduzioni: " + l for l in lines[:12]]


def check_version():
    path = os.path.join(ROOT, "VERSION")
    if not os.path.exists(path):
        return []
    version = open(path).read().strip()
    out = []
    for name in ("CHANGELOG.md", "CHANGELOG.en.md"):
        p = os.path.join(ROOT, name)
        if os.path.exists(p) and not re.search(r"^## %s " % re.escape(version), open(p, encoding="utf-8").read(), re.M):
            out.append("%s: manca la sezione '## %s · <data>' (build.sh la richiede)" % (name, version))
    return out


def changed_files(ref):
    names = set(git("diff", "--name-only", ref).splitlines()) if ref else set()
    names |= set(git("ls-files", "--others", "--exclude-standard").splitlines())
    return sorted(n for n in names if os.path.exists(os.path.join(ROOT, n)) and not n.startswith("Vendor/"))


def report(problems):
    if problems:
        sys.stderr.write("Controlli automatici (Swift non compila qui, quindi correggi prima di consegnare):\n- "
                         + "\n- ".join(problems) + "\n")
        sys.exit(2)


def final_checks():
    ref = base_ref()
    files = changed_files(ref)
    if not files and ref != "HEAD" and not git("log", "--oneline", "%s..HEAD" % ref).strip():
        return []
    p = parser()
    problems = check_version() + check_strings()
    for rel in files:
        problems += check_core(rel) + check_syntax(p, rel, ref)
    return problems


def main():
    if "--all" in sys.argv:
        problems = final_checks()
        print("\n".join(problems) or "Nessun problema.")
        sys.exit(1 if problems else 0)
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return
    if "--stop" in sys.argv:
        if event.get("stop_hook_active"):
            return
        report(final_checks())
        return
    path = (event.get("tool_input") or {}).get("file_path", "")
    if not path:
        return
    rel = os.path.relpath(os.path.abspath(path), ROOT)
    if rel.startswith("..") or rel.startswith("Vendor/"):
        return
    problems = []
    if rel.endswith(".swift"):
        problems += check_syntax(parser(), rel, "HEAD") + check_core(rel) + check_strings(only_file=rel)
    elif rel.endswith("Localizable.strings"):
        problems += check_strings()
    report(problems)


if __name__ == "__main__":
    main()
