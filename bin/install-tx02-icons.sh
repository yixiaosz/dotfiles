#!/usr/bin/env bash
# Run on the device drawing the terminal. TX-02 is installed separately.
set -euo pipefail

version=v3.5.1
archive_sha=01172f37db8543edb102e5cb5c64101c9f4686630804d49b419aa07b23a69996
font_sha=fe471e538392f51910faab985fa8e192a39dd3426125edd15b71b3680df0e749
name=SymbolsNerdFontMono-Regular.ttf
os=$(uname -s)
case "$os" in
    Linux)
        fonts="${XDG_DATA_HOME:-$HOME/.local/share}/fonts"
        check=(sha256sum)
        command -v fc-cache >/dev/null || { echo "Install fontconfig first." >&2; exit 1; }
        ;;
    Darwin)
        fonts="$HOME/Library/Fonts"
        check=(shasum -a 256)
        ;;
    *) echo "Supported platforms: Linux and macOS." >&2; exit 1 ;;
esac

verify() {
    printf '%s  %s\n' "$1" "$2" | "${check[@]}" -c - >/dev/null
}

if [[ ! -f "$fonts/$name" ]] || ! verify "$font_sha" "$fonts/$name" 2>/dev/null; then
    tmp=$(mktemp -d)
    trap 'rm -rf "$tmp"' EXIT
    url="https://github.com/ryanoasis/nerd-fonts/releases/download/$version/NerdFontsSymbolsOnly.tar.xz"
    curl -fsSL --retry 2 "$url" -o "$tmp/icons.tar.xz"
    verify "$archive_sha" "$tmp/icons.tar.xz"
    tar -xOf "$tmp/icons.tar.xz" "$name" > "$tmp/$name"
    verify "$font_sha" "$tmp/$name"
    mkdir -p "$fonts"
    install -m 644 "$tmp/$name" "$fonts/$name"
fi
echo "Symbols Nerd Font Mono $version: $fonts/$name"

if [[ "$os" == Linux ]]; then
    repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
    rule="$repo/fontconfig/60-tx-02-symbols.conf"
    conf="${XDG_CONFIG_HOME:-$HOME/.config}/fontconfig/conf.d"
    mkdir -p "$conf"
    if [[ ! "$conf/${rule##*/}" -ef "$rule" ]]; then
        # Leave unrelated Fontconfig settings and existing files untouched.
        ln -s "$rule" "$conf/${rule##*/}"
    fi
    fc-cache -f "$fonts"
    for code in f002b eb5b f113d; do
        if [[ $(fc-match -f '%{family}' ":family=TX-02:charset=$code") != "Symbols Nerd Font Mono" ]]; then
            echo "Unexpected fallback for U+$code. Check $conf and run fc-match -s ':family=TX-02'." >&2
            exit 1
        fi
    done
fi
echo 'Restart your terminal, then test: printf "󰀫 variable   class  󱄽 snippet\n"'
