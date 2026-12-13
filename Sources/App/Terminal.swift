// Eseguire un comando nel Terminale, quando lo chiedi tu: per aggiornare Type_w/Me (Updater) e per installare
// llama.cpp (guida e Impostazioni › Motori). La prima volta macOS chiede il permesso Automazione.
// Più dove si trovano Homebrew e i suoi programmi, e la build di llama.cpp per i Mac Intel.

import AppKit
import Foundation

@MainActor
enum Terminal {
    /// Apre il Terminale ed esegue `command`. nil se è andata, altrimenti un messaggio per chi usa l'app.
    @discardableResult
    static func run(command: String) -> String? {
        let escaped = command.replacingOccurrences(of: "\\", with: "\\\\").replacingOccurrences(of: "\"", with: "\\\"")
        let source = "tell application \"Terminal\"\nactivate\ndo script \"\(escaped)\"\nend tell"
        var error: NSDictionary?
        NSAppleScript(source: source)?.executeAndReturnError(&error)
        if let error {
            diag(.app, "run in Terminal failed: \(error[NSAppleScript.errorNumber] ?? "?")")
            return L("Il Terminale non ha eseguito il comando: copialo e incollalo tu. (%@)",
                     (error[NSAppleScript.errorMessage] as? String) ?? "?")
        }
        return nil
    }

    static func copy(_ command: String) {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(command, forType: .string)
    }
}

/// Homebrew e i programmi che installa: Apple Silicon in /opt/homebrew, Intel in /usr/local.
enum Homebrew {
    static let binDirectories = ["/opt/homebrew/bin", "/usr/local/bin"]

    static var isInstalled: Bool {
        binDirectories.contains { FileManager.default.isExecutableFile(atPath: $0 + "/brew") }
    }

    static let website = URL(string: "https://brew.sh")!
    static let installLlamaCommand = "brew install llama.cpp"
}

/// llama.cpp sui Mac Intel. llama-server incluso nell'app è solo arm64 e Homebrew non si installa più sui Mac Intel:
/// si usa la build ufficiale macos-x64 delle release di ggml-org/llama.cpp, scompattata in ~/.local/llama.cpp, dove
/// `LlamaServer.findExecutable` la cerca da solo.
enum LlamaCppIntel {
    static let directory = "~/.local/llama.cpp"
    static let releases = URL(string: "https://github.com/ggml-org/llama.cpp/releases")!

    /// La stessa build inclusa nell'app (packaging/llama.cpp-version, scritta da build.sh nell'Info.plist), se c'è;
    /// altrimenti l'ultima, chiesta a GitHub quando il comando gira.
    static var tag: String? {
        guard let tag = Bundle.main.infoDictionary?["SGRLlamaTag"] as? String,
              tag.first == "b", tag.count > 1, tag.dropFirst().allSatisfy(\.isNumber) else { return nil }
        return tag
    }

    /// Scarica l'archivio llama-<build>-bin-macos-x64.tar.gz e lo scompatta in ~/.local/llama.cpp (l'archivio ha una
    /// cartella llama-<build>/ in cima: --strip-components 1).
    static var installCommand: String {
        let setTag = tag.map { "T=\($0)" }
            ?? "T=$(curl -fsSL https://github.com/ggml-org/llama.cpp/releases/latest/download/nightly-tag.txt)"
        return setTag + " && mkdir -p \(directory) && curl -fL "
            + "\"https://github.com/ggml-org/llama.cpp/releases/download/$T/llama-$T-bin-macos-x64.tar.gz\""
            + " | tar -xz -C \(directory) --strip-components 1"
    }
}
