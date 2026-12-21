#!/bin/sh
# Installs the `coldcase` command on Linux and macOS, plus git and Python if
# they are missing. Run it again to update.
#
#   COLDCASE_BIN  folder to install into (default ~/.local/bin, or
#                /usr/local/bin when run as root)
#   COLDCASE_URL  where to download from (for testing)
set -eu

if [ -t 1 ] && [ -z "${NO_COLOR:-}" ] && [ "${TERM:-dumb}" != dumb ]; then
    esc="$(printf '\033')"
    bold="$esc[1m" red="$esc[1;31m" green="$esc[1;32m" cyan="$esc[1;36m" off="$esc[0m"
else
    bold="" red="" green="" cyan="" off=""
fi

step() { printf '%s>%s %s\n' "$cyan" "$off" "$1"; }
done_() { printf '%s+%s %s\n' "$green" "$off" "$1"; }

fail() {
    printf '%sx coldcase:%s %s\n' "$red" "$off" "$1" >&2
    exit 1
}

add_to_path() {
    case ":$PATH:" in *":$1:"*) return ;; esac
    case "${SHELL:-}" in
        */zsh) rc="${ZDOTDIR:-$HOME}/.zshrc" ;;
        */bash) if [ "$(uname)" = Darwin ]; then rc="$HOME/.bash_profile"; else rc="$HOME/.bashrc"; fi ;;
        */fish) rc="${XDG_CONFIG_HOME:-$HOME/.config}/fish/conf.d/coldcase.fish" ;;
        *) rc="$HOME/.profile" ;;
    esac
    case "$rc" in
        *.fish) line="set -gx PATH \"$1\" \$PATH" ;;
        *) line="export PATH=\"$1:\$PATH\"" ;;
    esac
    if ! grep -qsF "$line" "$rc"; then
        mkdir -p "$(dirname "$rc")"
        printf '\n# Added by the coldcase installer\n%s\n' "$line" >> "$rc"
        done_ "Added $1 to your PATH in $rc"
    fi
    step "Open a new terminal before you use it."
}

has() {
    found="$(command -v "$1" 2>/dev/null)" || return 1
    # macOS ships stand-ins that only offer to install the real tools.
    case "$(uname):$found" in Darwin:/usr/bin/*) xcode-select -p >/dev/null 2>&1 ;; esac
}

has_python() {
    has python3 && python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null
}

as_root() {
    if [ "$(id -u)" = 0 ]; then
        "$@" </dev/null
    elif command -v sudo >/dev/null 2>&1; then
        step "Running: sudo $*"
        sudo "$@" </dev/null
    else
        fail "administrator rights are needed. Run this as root, then try again: $*"
    fi
}

install_missing() {
    need=""
    has git || need="$need git"
    has_python || need="$need python3"
    has curl || has wget || need="$need curl"
    [ -n "$need" ] || return 0
    step "Missing:$need. Installing..."

    # $need is a list of words, so it is left unquoted on purpose.
    # shellcheck disable=SC2086
    if [ "$(uname)" = Darwin ]; then
        if has brew; then
            brew install $need </dev/null
        else
            xcode-select --install 2>/dev/null || true
            fail "finish installing Apple's developer tools in the window that opened, then run this again."
        fi
    elif has apt-get; then
        as_root apt-get update -q
        as_root env DEBIAN_FRONTEND=noninteractive apt-get install -yq $need
    elif has dnf; then as_root dnf install -y $need
    elif has yum; then as_root yum install -y $need
    elif has pacman; then
        # Arch calls it "python".
        as_root pacman -S --needed --noconfirm $(echo "$need" | sed 's/python3/python/')
    elif has zypper; then as_root zypper --non-interactive install $need
    elif has apk; then as_root apk add $need
    else fail "no known package manager. Install these yourself, then run this again:$need"
    fi

    has git || fail "git did not install. Install it yourself, then run this again."
    has_python || fail "Python 3.9 or newer is required, and your system's package is missing or older."
}

# Everything runs from main, so a half-downloaded script does nothing.
main() {
    url="${COLDCASE_URL:-https://github.com/BeatsByTrobi/coldcase/releases/latest/download}"
    if [ "$(id -u)" = 0 ]; then bin=/usr/local/bin; else bin="$HOME/.local/bin"; fi
    bin="${COLDCASE_BIN:-$bin}"

    printf '\n%sCOLDCASE%s  %sSolve your codebase'"'"'s old bugs%s\n\n' "$cyan" "$off" "$bold" "$off"
    install_missing
    done_ "git and Python are ready"
    step "Downloading Coldcase..."

    mkdir -p "$bin"
    # Same folder as the target, so the final mv is atomic.
    tmp="$(mktemp "$bin/.coldcase.XXXXXX")"
    trap 'rm -f "$tmp"' EXIT
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL "$url/coldcase.pyz" -o "$tmp" || fail "download failed"
    else
        wget -qO "$tmp" "$url/coldcase.pyz" || fail "download failed"
    fi
    version="$(python3 "$tmp" --version)" || fail "the download is damaged; nothing was installed"
    chmod 755 "$tmp"
    mv -f "$tmp" "$bin/coldcase"

    done_ "Installed $version to $bin/coldcase"
    "$bin/coldcase" dashboard --restart-if-installed 2>/dev/null || true
    add_to_path "$bin"
    printf '\nTry it inside one of your projects: %scoldcase scan%s\n\n' "$cyan" "$off"
}

main
