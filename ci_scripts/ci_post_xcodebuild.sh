#!/bin/sh
# Xcode Cloud runs this after building Terento.app: checks the built product and
# the App Store sandbox configuration.
set -eu

[ "$CI_WORKFLOW" = "App tests" ] || exit 0
[ "${CI_XCODEBUILD_EXIT_CODE:-1}" = 0 ] || exit 0

cd "$CI_PRIMARY_REPOSITORY_PATH"
app="$CI_DERIVED_DATA_PATH/Build/Products/Debug/Terento.app"
test -x "$app/Contents/MacOS/Terento"
test -f "$app/Contents/Frameworks/libusb-1.0.0.dylib"
test -f "$app/Contents/Frameworks/libmtp.9.dylib"
test -f "$app/Contents/Resources/catalog.json"
# The bundled brand fonts register from the built app as at launch.
app/TerentoCore/Tests/run-app-typography-tests.sh "$app"
cmp LICENSE "$app/Contents/Resources/LICENSE"
cmp THIRD_PARTY_NOTICES.md "$app/Contents/Resources/THIRD_PARTY_NOTICES.md"
test "$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$app/Contents/Info.plist")" = "app.terento.mac"
test "$(/usr/libexec/PlistBuddy -c 'Print :LSMinimumSystemVersion' "$app/Contents/Info.plist")" = "13.0"

# Ad-hoc signed AppStore build: exact app and helper entitlements, signed nested
# code, and no update, donation or upload strings. The Debug app above is the
# control that still contains those strings.
work="$(mktemp -d "${TMPDIR:-/tmp}/terento-xcode-cloud.XXXXXX")"
Packaging/AppStore/verify-app-store-build.sh "$work/appstore" "$app"
