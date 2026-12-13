# frozen_string_literal: true

# Cask di Type_w/Me per il tap GGuidotz/homebrew-tap. Version e sha256 li aggiorna release.sh.
cask "typewithme" do
  version "0.5.7"
  sha256 "9b48a6fc0e4be79bbe1c3808c4248d601c7147d9ba947382a74f1d09381e6f2b"

  url "https://github.com/GGuidotz/typewithme/releases/download/v#{version}/TypeWithMe-#{version}.dmg"
  name "Type_w/Me"
  desc "Menu bar autocomplete for every Mac app, powered by on-device models"
  homepage "https://github.com/GGuidotz/typewithme"

  livecheck do
    url :url
    strategy :github_latest
  end

  depends_on macos: :tahoe

  app "TypeWithMe.app"

  postflight_steps do
    # Niente account Apple Developer, quindi l'app non è notarizzata: togliere la quarantena evita "Apri comunque".
    run "/usr/bin/xattr",
        args:           ["-dr", "com.apple.quarantine", "{{appdir}}/TypeWithMe.app"],
        writable_paths: ["{{appdir}}/TypeWithMe.app"],
        must_succeed:   false
  end

  uninstall quit: "com.gguidotz.typewithme"

  zap trash: [
    "~/Library/Preferences/com.gguidotz.typewithme.plist",
    "~/Library/Application Support/TypeWithMe",
  ]

  caveats <<~EOS
    Type_w/Me lives in the menu bar. llama.cpp is included in the app (Apple silicon), so Gemma
    needs nothing else. On Intel Macs, download llama-<build>-bin-macos-x64.tar.gz from
    https://github.com/ggml-org/llama.cpp/releases and unpack it into ~/.local/llama.cpp, where the
    app finds it (Settings > Engines has the command, and a llama-server path field for other places).

    Permissions, asked at first launch: Accessibility (to read the field you type in and show the
    suggestion) and Input Monitoring (to see Tab and Esc). Screen Recording is needed only if you
    turn on screen context in Settings. Nothing leaves your Mac.
  EOS
end
