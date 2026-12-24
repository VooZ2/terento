#!/bin/sh
# Xcode Cloud runs this after building Terento.app: checks the built product and
# the App Store sandbox configuration, as the GitHub app job does.
set -eu

[ "$CI_WORKFLOW" = "App tests" ] || exit 0
[ "${CI_XCODEBUILD_EXIT_CODE:-1}" = 0 ] || exit 0

cd "$CI_PRIMARY_REPOSITORY_PATH"
app="$CI_DERIVED_DATA_PATH/Build/Products/Debug/Terento.app"
test -x "$app/Contents/MacOS/Terento"
test -f "$app/Contents/Frameworks/libusb-1.0.0.dylib"
test -f "$app/Contents/Frameworks/libmtp.9.dylib"
test -f "$app/Contents/Resources/catalog.json"
app/TerentoCore/Tests/run-app-typography-tests.sh "$app"

work="$(mktemp -d "${TMPDIR:-/tmp}/terento-xcode-cloud.XXXXXX")"
Packaging/AppStore/verify-app-store-build.sh "$work/appstore" "$app"
