#!/usr/bin/env sh
# Install, upgrade, or uninstall the Polymind Rust TUI.
set -eu

REPO="${POLYMIND_REPO:-AnkithMall/polymind}"
REF="${POLYMIND_REF:-main}"
PREFIX="${POLYMIND_TUI_PREFIX:-$HOME/.local}"
BIN_DIR="$PREFIX/bin"
ACTION="${1:-install}"

usage() {
    cat <<EOF
Usage: install.sh [install|upgrade|uninstall]

Environment:
  POLYMIND_TUI_PREFIX  Install prefix (default: \$HOME/.local)
  POLYMIND_REPO        GitHub repository (default: AnkithMall/polymind)
  POLYMIND_REF         Source branch for fallback builds (default: main)
EOF
}

detect_asset() {
    os=$(uname -s | tr '[:upper:]' '[:lower:]')
    arch=$(uname -m | tr '[:upper:]' '[:lower:]')
    case "$os/$arch" in
        linux/x86_64 | linux/amd64) echo "polymind-tui-linux-x86_64" ;;
        darwin/x86_64 | darwin/amd64) echo "polymind-tui-macos-x86_64" ;;
        darwin/arm64 | darwin/aarch64) echo "polymind-tui-macos-aarch64" ;;
        mingw*/x86_64 | msys*/x86_64 | cygwin*/x86_64) echo "polymind-tui-windows-x86_64.exe" ;;
        *) echo "" ;;
    esac
}

target_suffix() {
    case "$(uname -s)" in
        MINGW* | MSYS* | CYGWIN*) echo ".exe" ;;
        *) echo "" ;;
    esac
}

install_binary() {
    source_bin="$1"
    mkdir -p "$BIN_DIR"
    cp "$source_bin" "$BIN_DIR/polymind-tui$(target_suffix)"
    chmod +x "$BIN_DIR/polymind-tui$(target_suffix)"
    echo "✓ Installed polymind-tui to $BIN_DIR/polymind-tui$(target_suffix)"
    case ":$PATH:" in
        *":$BIN_DIR:"*) ;;
        *)
            echo "  Add $BIN_DIR to PATH, for example:"
            echo "    export PATH=\"$BIN_DIR:\$PATH\""
            ;;
    esac
}

download_release() {
    asset="$1"
    [ -n "$asset" ] || return 1
    command -v curl >/dev/null 2>&1 || return 1
    tmp="$BIN_DIR/.polymind-tui-download.$$"
    url="https://github.com/$REPO/releases/latest/download/$asset"
    if curl -fsSL "$url" -o "$tmp"; then
        chmod +x "$tmp"
        mv "$tmp" "$BIN_DIR/polymind-tui$(target_suffix)"
        echo "✓ Installed polymind-tui from $url"
        return 0
    fi
    rm -f "$tmp"
    return 1
}

build_from_source() {
    if ! command -v cargo >/dev/null 2>&1; then
        echo "No prebuilt polymind-tui binary is available for this platform." >&2
        echo "Install Rust from https://rustup.rs and rerun this installer." >&2
        exit 1
    fi
    command -v curl >/dev/null 2>&1 || {
        echo "curl is required to download the source tree." >&2
        exit 1
    }

    tmp_dir=$(mktemp -d "${TMPDIR:-/tmp}/polymind-tui.XXXXXX")
    trap 'rm -rf "$tmp_dir"' EXIT HUP INT TERM

    script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" 2>/dev/null && pwd || pwd)
    crate=""
    if [ -f "$script_dir/Cargo.toml" ] && [ -f "$script_dir/src/main.rs" ]; then
        crate="$script_dir"
    else
        echo "Downloading Polymind source ($REF)…"
        curl -fsSL "https://github.com/$REPO/archive/refs/heads/$REF.tar.gz" |
            tar -xz -C "$tmp_dir"
        crate=$(find "$tmp_dir" -maxdepth 2 -type d -name tui-rs | head -n 1)
    fi

    if [ -z "$crate" ] || [ ! -f "$crate/Cargo.toml" ]; then
        echo "Could not locate the tui-rs crate in the downloaded source." >&2
        exit 1
    fi

    echo "Building polymind-tui…"
    cargo build --release --locked --manifest-path "$crate/Cargo.toml"
    install_binary "$crate/target/release/polymind-tui$(target_suffix)"
}

case "$ACTION" in
    install | upgrade)
        mkdir -p "$BIN_DIR"
        if ! download_release "$(detect_asset)"; then
            build_from_source
        fi
        ;;
    uninstall)
        rm -f "$BIN_DIR/polymind-tui" "$BIN_DIR/polymind-tui.exe"
        rmdir "$BIN_DIR" 2>/dev/null || true
        echo "✓ Removed polymind-tui"
        ;;
    -h | --help | help)
        usage
        ;;
    *)
        usage >&2
        exit 2
        ;;
esac
