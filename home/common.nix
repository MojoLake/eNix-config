# Home Manager config shared by the NixOS laptop and the work MacBook.
# Platform-specific parts live in ./linux.nix and ./darwin.nix.
{ config, lib, pkgs, unstablePkgs, ... }:

let
  kindlePython = pkgs.python3.withPackages (ps:
    lib.optionals pkgs.stdenv.isDarwin [ ps.keyring ]);

  kindleMail = pkgs.writeShellApplication {
    name = "kindle-mail";
    runtimeInputs = lib.optionals pkgs.stdenv.isLinux [ pkgs.libsecret ];
    text = ''
      exec ${kindlePython}/bin/python3 ${../scripts/kindle-mail.py} "$@"
    '';
  };

  # Stable Anki needs a QtWebEngine that isn't cached and fails to build on macOS,
  # so the Mac uses unstable. There, anki-mac-helper declares version 26.08 but its
  # metadata says 0.1.1, which fails nixpkgs' metadata check; skip that check.
  ankiPkgs =
    if pkgs.stdenv.isDarwin then
      unstablePkgs.extend (final: prev: {
        pythonPackagesExtensions = prev.pythonPackagesExtensions ++ [
          (pyFinal: pyPrev: {
            anki-mac-helper = pyPrev.anki-mac-helper.overridePythonAttrs {
              dontCheckPythonMetadata = true;
            };
          })
        ];
      })
    else
      pkgs;

  ankiWithConnect = ankiPkgs.anki.withAddons [
    ankiPkgs.ankiAddons.anki-connect
  ];

  # nixpkgs' Anki has no .app on macOS; add a small bundle so it shows up in
  # Spotlight via ~/Applications/Home Manager Apps.
  ankiDesktop =
    if pkgs.stdenv.isDarwin then ankiApp else ankiWithConnect;

  ankiApp = pkgs.runCommand "anki-app" { nativeBuildInputs = [ pkgs.libicns ]; } ''
    mkdir -p $out
    ln -s ${ankiWithConnect}/bin $out/bin
    app=$out/Applications/Anki.app/Contents
    mkdir -p $app/MacOS $app/Resources
    png2icns $app/Resources/anki.icns \
      ${ankiWithConnect}/share/icons/hicolor/128x128/apps/anki.png
    cat > $app/MacOS/Anki <<EOF
    #!/bin/sh
    exec ${ankiWithConnect}/bin/anki "\$@"
    EOF
    chmod +x $app/MacOS/Anki
    cat > $app/Info.plist <<EOF
    <?xml version="1.0" encoding="UTF-8"?>
    <!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
    <plist version="1.0">
    <dict>
      <key>CFBundleName</key><string>Anki</string>
      <key>CFBundleDisplayName</key><string>Anki</string>
      <key>CFBundleIdentifier</key><string>net.ankiweb.dtop.nix</string>
      <key>CFBundleExecutable</key><string>Anki</string>
      <key>CFBundleIconFile</key><string>anki</string>
      <key>CFBundlePackageType</key><string>APPL</string>
      <key>CFBundleShortVersionString</key><string>${ankiWithConnect.version or "0"}</string>
      <key>NSHighResolutionCapable</key><true/>
    </dict>
    </plist>
    EOF
  '';

  ankiCard = ankiPkgs.writeShellApplication {
    name = "anki-card";
    text = ''
      export PYTHONPATH="${ankiPkgs.anki.lib}/${ankiPkgs.python3.sitePackages}"
      exec ${ankiPkgs.python3}/bin/python3 ${../scripts/anki-card.py} "$@"
    '';
  };
in
{
  # home.username and home.homeDirectory are set per machine in flake.nix.

  # This value determines the Home Manager release that your configuration is
  # compatible with. This helps avoid breakage when a new Home Manager release
  # introduces backwards incompatible changes.
  #
  # You should not change this value, even if you update Home Manager. If you do
  # want to update the value, then make sure to first check the Home Manager
  # release notes.
  home.stateVersion = "26.05"; # Please read the comment before changing.

  # The home.packages option allows you to install Nix packages into your
  # environment.
  home.packages = with pkgs; [
    # # Adds the 'hello' command to your environment. It prints a friendly
    # # "Hello, world!" when run.
    hello

    zip
    unzip

    typst

    gnumake
    meson
    clang-tools
    verilator

    zig
    zls

    rustup

    python3
    basedpyright
    uv

    scala_2_12

    nerd-fonts.symbols-only

    jq

    tree
    bat

    kubectl
    k9s
    k3d
    kubernetes-helm

    ankiDesktop
    ankiCard
    kindleMail

    unstablePkgs.spotify-player

    # Pi coding agent (pi.dev); stable lags well behind upstream.
    unstablePkgs.pi-coding-agent

    nodejs_24
    yarn
  ];

  # Codex reads ~/.agents/skills and Claude Code reads ~/.claude/skills;
  # both get the same skills from the repo.
  home.file = {
    # Keep one models.json definition: multiple .text values concatenate, not merge.
    # Credentials live in Pi's private ~/.pi/agent/auth.json, outside the store.
    ".pi/agent/models.json".text = builtins.toJSON {
      providers.verda = {
        name = "Verda";
        baseUrl = "https://inference.verda.com/v1";
        apiKey = "$VERDA_INFERENCE_DEEPSEEK_4_1_FLASH_API_KEY";
        api = "openai-completions";
        authHeader = true;
        models = [ {
          id = "deepseek-4-1-flash-1017";
          name = "DeepSeek V4.1 Flash (Verda)";
          reasoning = true;
          input = [ "text" "image" ];
          contextWindow = 1048576;
          # Reasoning and the final answer share this output budget.
          maxTokens = 32768;
          thinkingLevelMap = {
            off = "none";
            minimal = null;
            low = "low";
            medium = null;
            high = "high";
            xhigh = "max";
          };
          compat = {
            supportsDeveloperRole = false;
            supportsReasoningEffort = true;
            thinkingFormat = "openai";
            maxTokensField = "max_tokens";
          };
        } ];
      };
    };
    ".agents/skills/anki-cards".source = ../skills/anki-cards;
    ".agents/skills/paper-to-kindle".source = ../skills/paper-to-kindle;
    ".claude/skills/anki-cards".source = ../skills/anki-cards;
    ".claude/skills/paper-to-kindle".source = ../skills/paper-to-kindle;
  };

  home.sessionPath = [
    "$HOME/.local/bin"
  ];

  home.sessionVariables = {
    EDITOR = "nvim";
    VISUAL = "nvim";
  };

  # Let Home Manager install and manage itself.
  programs.home-manager.enable = true;

  programs.codex = {
    enable = true;
    # Trust the launch directory without writing to the Home Manager-owned config.
    package = pkgs.writeShellScriptBin "codex" ''
      trusted_path=$(${pkgs.jq}/bin/jq -rn --arg path "$PWD" '$path | tojson')
      exec ${unstablePkgs.codex}/bin/codex \
        -c "projects={$trusted_path={trust_level=\"trusted\"}}" \
        "$@"
    '';

    settings = {
      projects.${config.home.homeDirectory}.trust_level = "trusted";
      model_providers.verda = {
        name = "Verda";
        base_url = "https://inference.verda.com/v1";
        env_key = "VERDA_INFERENCE_DEEPSEEK_4_1_FLASH_API_KEY";
        wire_api = "responses";
      };
      mcp_servers.kindle_mail = {
        command = "${kindleMail}/bin/kindle-mail";
        args = [ "mcp" ];
        enabled = true;
        required = false;
        enabled_tools = [
          "check_kindle_mail_setup"
          "preview_kindle_delivery"
          "send_to_kindle"
        ];
        default_tools_approval_mode = "writes";
        tools.send_to_kindle.approval_mode = "prompt";
      };
    };
  };

  # Both Codex and ChatGPT reach the same ecore worker and batch history.
  programs.codex.settings.mcp_servers.eos = {
    command = "${pkgs.openssh}/bin/ssh";
    args = [ "-T" "-o" "BatchMode=yes" "-o" "ConnectTimeout=6" "elias@ecore" "eos-mcp" "--stdio" ];
    enabled = true;
    required = false;
    tool_timeout_sec = 105;
    default_tools_approval_mode = "writes";
    tools.undo_anki_batch.approval_mode = "prompt";
  };

  # The wrapper has no package version, so HM otherwise emits legacy YAML.
  # Merge into writable TOML to preserve settings saved by the Codex UI.
  home.file.".codex/config.toml".enable = false;
  home.file.".codex/config.yaml".enable = false;
  home.activation.codexSettings = lib.hm.dag.entryAfter [ "linkGeneration" ] (
    let
      python = pkgs.python3.withPackages (ps: [ ps.tomlkit ]);
      settings = pkgs.writeText "codex-settings.json" (builtins.toJSON config.programs.codex.settings);
    in ''
      run ${python}/bin/python3 - ${lib.escapeShellArg config.home.homeDirectory} ${settings} <<'PY'
      import json
      import sys
      from pathlib import Path
      import tomlkit
      sys.path.insert(0, "${../scripts/agent-notify}")
      from configure import merge, write
      path = Path(sys.argv[1]) / ".codex/config.toml"
      document = tomlkit.parse(path.read_text()) if path.exists() else tomlkit.document()
      merge(document, json.loads(Path(sys.argv[2]).read_text()))
      write(path, tomlkit.dumps(document))
      PY
    ''
  );

  programs.ssh = {
    enable = true;
    enableDefaultConfig = false;
    settings = {
      "*" = {
        addKeysToAgent = "no";
        serverAliveInterval = 0;
        serverAliveCountMax = 3;
        hashKnownHosts = false;
        userKnownHostsFile = "~/.ssh/known_hosts";
      };

      elab = {
        hostname = "100.95.222.1"; # tailscale ip
        user = "elias";
        identityFile = "~/.ssh/id_ed25519";
      };

      ecore = {
        hostname = "86.38.182.95";
        user = "root";
        identityFile = "~/.ssh/id_ed25519";
      };
    };
  };

  # <3 hashimoto
  programs.ghostty = {
    enable = true;

    settings = {
      working-directory = "home";
      window-inherit-working-directory = true;
    };
  };

  # to flex on other people
  programs.fastfetch.enable = true;

  programs.git = {
    enable = true;

    settings = {
      user = {
        name = "Elias Simojoki";
        email = "simo.simojoki@gmail.com";
      };

      init.defaultBranch = "main";

      alias = {
        st = "status";
        br = "branch";
        c = "commit";
      };
    };
  };

  programs.gh = {
    enable = true;
    settings.git_protocol = "ssh";
  };

  programs.neovim = {
    enable = true;
    defaultEditor = true;
    sideloadInitLua = true;
    viAlias = true;
    vimAlias = true;
  };

  # configure neovim through the lua config
  xdg.configFile."nvim".source =
    config.lib.file.mkOutOfStoreSymlink
      "${config.home.homeDirectory}/eNix-config/dotfiles/nvim";

  programs.ripgrep.enable = true;
  programs.fd.enable = true;

  programs.fzf = {
    enable = true;
    enableZshIntegration = true;
  };

  programs.zsh = {
    enable = true;
    enableCompletion = true;
    autosuggestion.enable = true;
    syntaxHighlighting.enable = true;
    defaultKeymap = "viins";

    plugins = [
      {
        name = "fzf-tab";
        src = pkgs.zsh-fzf-tab;
        file = "share/fzf-tab/fzf-tab.plugin.zsh";
      }
    ];

    shellAliases = {
      k = "kubectl";
      copy = if pkgs.stdenv.isDarwin then "/usr/bin/pbcopy" else "${pkgs.wl-clipboard}/bin/wl-copy";
      com = "g++ -Wall -fsanitize=address";
      vi = "nvim";
      codex-d = "codex --dangerously-bypass-approvals-and-sandbox";
      codex-verda = "codex -c model_provider='\"verda\"' -c web_search='\"disabled\"' -m deepseek-4-1-flash-1017";
      pi-verda = "pi --provider verda --model deepseek-4-1-flash-1017";
      nd = "nix develop --command zsh -i";
    };

    initContent = ''
      # Keep API keys outside the repository and the Nix store.
      if [[ -r "$HOME/.config/verda/env" ]]; then
        source "$HOME/.config/verda/env"
      fi
      bindkey -M viins '^L' autosuggest-accept
    '';
  };

  # allow unfree packages
  nixpkgs.config.allowUnfree = true;
  programs.obsidian.enable = true;
}
