#!/bin/sh

set -eu

LIBUSB_VERSION="1.0.30"
LIBUSB_BUILD_POLICY="macos-portable-pipe-v1"
LIBUSB_ARCHIVE="libusb-${LIBUSB_VERSION}.tar.bz2"
LIBUSB_URL="https://github.com/libusb/libusb/releases/download/v${LIBUSB_VERSION}/${LIBUSB_ARCHIVE}"
LIBUSB_SHA256="fea36f34f9156400209595e300840767ab1a385ede1dc7ee893015aea9c6dbaf"

LIBMTP_VERSION="1.1.23"
LIBMTP_ARCHIVE="libmtp-${LIBMTP_VERSION}.tar.gz"
LIBMTP_URL="https://downloads.sourceforge.net/project/libmtp/libmtp/${LIBMTP_VERSION}/${LIBMTP_ARCHIVE}"
LIBMTP_SHA256="74a2b6e8cb4a0304e95b995496ea3ac644c29371649b892b856e22f12a0bdeed"
LIBMTP_LOCAL_PATCH="partial-read-diagnostics-v1-usb-session-v1-recovery-v1-references-v1-validated-partial-v1-read-timeout-v2"
script_dir="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"

deployment_target="${MACOSX_DEPLOYMENT_TARGET:-13.0}"
architecture="${CURRENT_ARCH:-arm64}"
output_dir=""
bundle_contents=""

while [ "$#" -gt 0 ]; do
    case "$1" in
        --output)
            output_dir="$2"
            shift 2
            ;;
        --deployment-target)
            deployment_target="$2"
            shift 2
            ;;
        --arch)
            architecture="$2"
            shift 2
            ;;
        --bundle)
            bundle_contents="$2"
            shift 2
            ;;
        *)
            echo "Unknown argument: $1" >&2
            exit 2
            ;;
    esac
done

if [ -z "$output_dir" ]; then
    echo "Usage: $0 --output DIR [--deployment-target VERSION] [--arch ARCH] [--bundle APP_CONTENTS]" >&2
    exit 2
fi

case "$architecture" in
    arm64)
        ;;
    *)
        echo "Terento production native dependencies currently support arm64 only; got: $architecture" >&2
        exit 1
        ;;
esac

case "$deployment_target" in
    13.*|14.*|15.*|16.*|17.*|18.*|19.*|20.*|21.*|22.*|23.*|24.*|25.*|26.*)
        ;;
    *)
        echo "Unexpected macOS deployment target: $deployment_target" >&2
        exit 1
        ;;
esac

if [ "$(uname -s)" != "Darwin" ]; then
    echo "Terento native dependency build requires macOS" >&2
    exit 1
fi

src_dir="$output_dir/source"
download_dir="$output_dir/downloads"
prefix_dir="$output_dir/prefix"
libusb_prefix="$prefix_dir/libusb-$LIBUSB_BUILD_POLICY"
libmtp_prefix="$prefix_dir/libmtp-$LIBMTP_LOCAL_PATCH"
bundle_lib_dir="$output_dir/lib"
bundle_include_dir="$output_dir/include"
build_marker="$output_dir/.terento-native-dependencies-${LIBUSB_VERSION}-${LIBUSB_BUILD_POLICY}-${LIBMTP_VERSION}-${LIBMTP_LOCAL_PATCH}-${architecture}-macos-${deployment_target}"

mkdir -p "$src_dir" "$download_dir" "$prefix_dir" "$bundle_lib_dir" "$bundle_include_dir"

download_and_verify() {
    archive_path="$1"
    url="$2"
    expected_sha256="$3"

    if [ ! -f "$archive_path" ]; then
        curl --fail --location --silent --show-error "$url" --output "$archive_path"
    fi

    actual_sha256="$(shasum -a 256 "$archive_path" | awk '{print $1}')"
    if [ "$actual_sha256" != "$expected_sha256" ]; then
        echo "Checksum mismatch for $(basename "$archive_path")" >&2
        echo "Expected: $expected_sha256" >&2
        echo "Actual:   $actual_sha256" >&2
        exit 1
    fi
}

extract_once() {
    archive_path="$1"
    expected_directory="$2"
    extract_format="$3"

    if [ ! -d "$src_dir/$expected_directory" ]; then
        case "$extract_format" in
            bz2)
                tar -xjf "$archive_path" -C "$src_dir"
                ;;
            gz)
                tar -xzf "$archive_path" -C "$src_dir"
                ;;
            *)
                echo "Unknown archive format: $extract_format" >&2
                exit 2
                ;;
        esac
    fi
}

assert_source_contains() {
    source_path="$1"
    required_text="$2"
    behavior="$3"

    if ! grep -F "$required_text" "$source_path" >/dev/null; then
        echo "Bundled libmtp source is missing required MTP behavior: $behavior" >&2
        echo "Expected text in $source_path: $required_text" >&2
        exit 1
    fi
}

assert_required_mtp_transport_behaviors() {
    libmtp_source="$1"
    glue_source="$libmtp_source/src/libusb1-glue.c"
    ptp_header="$libmtp_source/src/ptp.h"

    if [ ! -f "$glue_source" ] || [ ! -f "$ptp_header" ]; then
        echo "Bundled libmtp transport sources are incomplete" >&2
        exit 1
    fi

    # Garmin MTP devices may return the 12-byte container header separately
    # from its payload. Keep both the state field, automatic detection, and
    # matching split-send path when updating the pinned libmtp dependency.
    assert_source_contains "$ptp_header" "split_header_data;" "split header state"
    assert_source_contains "$glue_source" "if (dtoh32(usbdata.length) > 12 && (rlen==12))" "12-byte split header detection"
    assert_source_contains "$glue_source" "if (params->split_header_data)" "split header send path"

    # Packet-aligned SendObject transfers need an explicit zero-length USB
    # packet. Without it, some devices wait for more data and eventually time
    # out even though every payload byte was written.
    assert_source_contains "$glue_source" "if ((towrite % ptp_usb->outep_maxpacket) == 0)" "packet-aligned transfer detection"
    assert_source_contains "$glue_source" 'LIBMTP_USB_DEBUG("Zero Write\n")' "zero-length terminating write"
    assert_source_contains "$glue_source" "(unsigned char *) \"x\"," "zero-length USB write buffer"

    echo "Required Garmin MTP transport source behaviors: PASS"
}

assert_arm64_and_minimum_target() {
    dylib_path="$1"
    expected_install_name="$2"

    if ! lipo -archs "$dylib_path" | tr ' ' '\n' | grep -qx "$architecture"; then
        echo "Unexpected architecture in $dylib_path" >&2
        exit 1
    fi

    install_name="$(otool -D "$dylib_path" | sed -n '2p')"
    if [ "$install_name" != "$expected_install_name" ]; then
        echo "Unexpected install name for $dylib_path: $install_name" >&2
        exit 1
    fi

    minimum_target="$(otool -l "$dylib_path" | awk '/LC_BUILD_VERSION/{seen=1; next} seen && /minos/{print $2; exit}')"
    if [ "$minimum_target" != "$deployment_target" ]; then
        echo "Unexpected minimum macOS target in $dylib_path: $minimum_target" >&2
        echo "Expected: $deployment_target" >&2
        exit 1
    fi

    # The first `otool -L` line is the inspected file's own path. Xcode keeps
    # DerivedData under /Users on CI, so inspect dependency rows only.
    if otool -L "$dylib_path" | sed '1d' | grep -E '/opt/homebrew|/usr/local|/Users/' >/dev/null; then
        echo "Developer-machine dependency found in $dylib_path" >&2
        otool -L "$dylib_path" >&2
        exit 1
    fi
}

if [ ! -f "$build_marker" ]; then
    libusb_source="$src_dir/libusb-${LIBUSB_VERSION}"
    libmtp_source="$src_dir/libmtp-${LIBMTP_VERSION}"

    download_and_verify "$download_dir/$LIBUSB_ARCHIVE" "$LIBUSB_URL" "$LIBUSB_SHA256"
    download_and_verify "$download_dir/$LIBMTP_ARCHIVE" "$LIBMTP_URL" "$LIBMTP_SHA256"
    extract_once "$download_dir/$LIBUSB_ARCHIVE" "libusb-${LIBUSB_VERSION}" bz2
    extract_once "$download_dir/$LIBMTP_ARCHIVE" "libmtp-${LIBMTP_VERSION}" gz
    # Reapply the patch chain to pristine, checksum-verified upstream files.
    # A failed/restarted build must not feed a later extension to an earlier patch.
    for patch_source in libmtp.c libusb1-glue.c libmtp.sym; do
        tar -xOf "$download_dir/$LIBMTP_ARCHIVE" "libmtp-${LIBMTP_VERSION}/src/$patch_source" > "$libmtp_source/src/$patch_source"
    done
    assert_required_mtp_transport_behaviors "$libmtp_source"
    /usr/bin/python3 "$script_dir/verify-send-failure-texts.py" "$libmtp_source/src/libmtp.c"
    /usr/bin/perl "$script_dir/patch-partial-read-diagnostics.pl" "$libmtp_source/src/libmtp.c"
    /usr/bin/perl "$script_dir/patch-usb-session-lifecycle.pl" "$libmtp_source/src/libusb1-glue.c"
    /usr/bin/python3 "$script_dir/patch-usb-recovery.py" "$libmtp_source/src/libusb1-glue.c" "$libmtp_source/src/libmtp.sym"
    /usr/bin/python3 "$script_dir/patch-usb-device-references.py" "$libmtp_source/src/libusb1-glue.c"
    /usr/bin/python3 "$script_dir/patch-validated-partial-read.py" "$libmtp_source/src/libmtp.c" "$libmtp_source/src/libmtp.sym"
    /usr/bin/python3 "$script_dir/patch-read-transfer-timeout.py" "$libmtp_source/src/libusb1-glue.c" "$libmtp_source/src/libmtp.sym" "$libmtp_source/src/libmtp.c"

    common_cflags="-arch $architecture -mmacosx-version-min=$deployment_target"

    # New SDKs can weak-link pipe2 even when the deployment OS lacks it.
    # Use upstream's pipe + fcntl fallback for every supported macOS target.
    if [ ! -f "$libusb_prefix/lib/libusb-1.0.0.dylib" ]; then
        (
            cd "$libusb_source"
            lt_cv_sys_max_cmd_len=1048576 \
            ac_cv_func_pipe2=no \
            CFLAGS="$common_cflags" \
            LDFLAGS="$common_cflags -Wl,-install_name,@rpath/libusb-1.0.0.dylib" \
            ./configure \
                --prefix="$libusb_prefix" \
                --disable-static \
                --enable-shared \
                --disable-udev \
                --disable-examples-build \
                --disable-tests-build
            # A policy change must not reuse objects from the previous configure.
            make clean
            make
            make install
        )
    fi

    if [ ! -f "$libmtp_prefix/lib/libmtp.9.dylib" ]; then
        pkg_config_path="$(command -v pkg-config 2>/dev/null || true)"
        if [ -z "$pkg_config_path" ]; then
            pkg_config_path="/usr/bin/true"
        fi

        (
            cd "$libmtp_source"
            lt_cv_sys_max_cmd_len=1048576 \
            PKG_CONFIG="$pkg_config_path" \
            CFLAGS="$common_cflags" \
            CPPFLAGS="-I$libusb_prefix/include/libusb-1.0" \
            LDFLAGS="$common_cflags -L$libusb_prefix/lib -Wl,-install_name,@rpath/libmtp.9.dylib" \
            LIBUSB_CFLAGS="-I$libusb_prefix/include/libusb-1.0" \
            LIBUSB_LIBS="-L$libusb_prefix/lib -lusb-1.0" \
            PKG_CONFIG_PATH="$libusb_prefix/lib/pkgconfig" \
            ./configure \
                --prefix="$libmtp_prefix" \
                --disable-static \
                --enable-shared \
                --disable-rpath \
                --disable-doxygen
            make
            make install
        )
    fi

    cp "$libusb_prefix/lib/libusb-1.0.0.dylib" "$bundle_lib_dir/libusb-1.0.0.dylib"
    cp "$libmtp_prefix/lib/libmtp.9.dylib" "$bundle_lib_dir/libmtp.9.dylib"
    for libusb_dependency in \
        "$libusb_prefix/lib/libusb-1.0.0.dylib" \
        "$libusb_prefix/lib/libusb-1.0.dylib"
    do
        if otool -L "$bundle_lib_dir/libmtp.9.dylib" | grep -F "$libusb_dependency" >/dev/null; then
            install_name_tool \
                -change "$libusb_dependency" \
                "@rpath/libusb-1.0.0.dylib" \
                "$bundle_lib_dir/libmtp.9.dylib"
        fi
    done
    cp "$libusb_prefix/include/libusb-1.0/libusb.h" "$bundle_include_dir/libusb.h"
    cp "$libmtp_prefix/include/libmtp.h" "$bundle_include_dir/libmtp.h"
    : > "$build_marker"
fi

# The compiler resolves `-lmtp` through the unversioned development name. The
# app bundle itself receives only the versioned dylib below. Keep the matching
# libusb development name in the build directory as well: Xcode links with
# `-lusb-1.0`, while the shipped binary remains the versioned dylib.
ln -sf "libmtp.9.dylib" "$bundle_lib_dir/libmtp.dylib"
ln -sf "libusb-1.0.0.dylib" "$bundle_lib_dir/libusb-1.0.dylib"

assert_arm64_and_minimum_target "$bundle_lib_dir/libusb-1.0.0.dylib" "@rpath/libusb-1.0.0.dylib"
assert_arm64_and_minimum_target "$bundle_lib_dir/libmtp.9.dylib" "@rpath/libmtp.9.dylib"

# Check cached outputs as well as fresh builds; minos alone cannot catch a
# weak import of an API absent from the deployment OS.
if nm -u "$bundle_lib_dir/libusb-1.0.0.dylib" | grep -E '[[:space:]]_pipe2$' >/dev/null; then
    echo "Unsupported pipe2 import in bundled libusb" >&2
    exit 1
fi
xcrun clang -arch "$architecture" -mmacosx-version-min="$deployment_target" \
    "$script_dir/usb-runtime-smoke.c" -o "$output_dir/usb-runtime-smoke"
"$output_dir/usb-runtime-smoke" "$bundle_lib_dir/libusb-1.0.0.dylib"

if [ -n "$bundle_contents" ]; then
    bundle_frameworks="$bundle_contents/Frameworks"
    mkdir -p "$bundle_frameworks"
    cp "$bundle_lib_dir/libmtp.9.dylib" "$bundle_frameworks/libmtp.9.dylib"
    cp "$bundle_lib_dir/libusb-1.0.0.dylib" "$bundle_frameworks/libusb-1.0.0.dylib"
fi
