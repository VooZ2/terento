#!/bin/sh
# Xcode Cloud runs this after cloning. The workflow name selects the macOS suite,
# so app and native tests run side by side in two workflows.
set -eu

cd "$CI_PRIMARY_REPOSITORY_PATH"

if [ "${CI_PULL_REQUEST_SOURCE_REPO:-}" != "${CI_PULL_REQUEST_TARGET_REPO:-}" ]; then
    echo "Fork pull requests are not built. A maintainer pushes the reviewed commit to a branch here." >&2
    exit 1
fi

case "$CI_WORKFLOW" in
    "App tests") suite=app; tools="libmtp ripgrep python@3.12" ;;
    "Native tests") suite=native; tools="libmtp python@3.12" ;;
    *)
        echo "Unknown workflow \"$CI_WORKFLOW\": name it \"App tests\" or \"Native tests\"." >&2
        exit 1
        ;;
esac

export HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_INSTALL_CLEANUP=1
# shellcheck disable=SC2086
brew install $tools

work="$(mktemp -d "${TMPDIR:-/tmp}/terento-xcode-cloud.XXXXXX")"
"$(brew --prefix python@3.12)/bin/python3.12" -m venv "$work/python"
PATH="$work/python/bin:$PATH"
# Xcode Cloud sets an HTTP proxy; local test servers must be reached directly.
NO_PROXY="localhost,127.0.0.1"
no_proxy="$NO_PROXY"
LIBMTP_PREFIX="$(brew --prefix libmtp)"
LIBUSB_PREFIX="$(brew --prefix libusb)"
CLANG_MODULE_CACHE_PATH="$work/clang-module-cache"
export PATH NO_PROXY no_proxy LIBMTP_PREFIX LIBUSB_PREFIX CLANG_MODULE_CACHE_PATH

xcodebuild -version
sysctl -n hw.model hw.ncpu hw.memsize
if [ "$suite" = app ]; then
    python3 -m pip install --quiet --disable-pip-version-check -e "backend/catalog-api[test]"
    swift build --package-path app/TerentoCore
fi

started="$(date +%s)"
"Tests/run-$suite-tests.sh"
echo "$CI_WORKFLOW passed in $(($(date +%s) - started)) s"
