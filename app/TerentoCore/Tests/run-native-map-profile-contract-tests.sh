#!/bin/zsh
set -euo pipefail

project_root="$(cd "$(dirname "$0")/.." && pwd)"
bridge="$project_root/Sources/LibMTPBridge/MTPBridge.c"
header="$project_root/Sources/LibMTPBridge/include/MTPBridge.h"

for function_name in \
    terento_mtp_read_existing_file_to_local \
    terento_mtp_install_map_file_authorized \
    terento_mtp_verify_managed_map_samples \
    terento_mtp_delete_managed_map_authorized \
    terento_mtp_delete_external_map_authorized; do
    if ! grep -A3 "^int ${function_name}(" "$header" | grep -q 'TerentoMTPMapOperationProfile'; then
        print -u2 "FAIL: $function_name does not require the native operation profile"
        exit 1
    fi
done

first_lab_write_line="$(grep -n '^int terento_mtp_write_test_file(' "$bridge" | cut -d: -f1)"
while IFS=: read -r line _; do
    if (( line < first_lab_write_line )); then
        print -u2 "FAIL: production map code still calls validate_write_test_device"
        exit 1
    fi
done < <(grep -n 'validate_write_test_device(' "$bridge" | tail -n +2)

live_match_calls="$(grep -c 'validate_live_map_operation_device(' "$bridge")"
if (( live_match_calls < 5 )); then
    print -u2 "FAIL: production map operations are not all bound to live device facts"
    exit 1
fi

if ! grep -q 'TERENTO_WRITE_TEST_PRODUCT_ID 0x51b8' "$bridge"; then
    print -u2 "FAIL: lab Write Test is no longer locked to PID 0x51b8"
    exit 1
fi

if ! grep -q 'find_existing_file_by_stable_identity(' "$bridge" \
    || grep -A70 '^static int find_existing_file_by_stable_identity(' "$bridge" \
        | grep -q 'file->item_id != expected_item_id'; then
    print -u2 "FAIL: native read-back still carries an MTP handle across sessions"
    exit 1
fi

# Static integration checks complement the executable native authorization tests.
# Inspect complete function bodies: line-window greps hid checks as code grew.
python3 - "$bridge" "$header" <<'PYPROFILE'
from pathlib import Path
import re, sys
source, header = [Path(p).read_text() for p in sys.argv[1:]]
def body(name):
    match = re.search(r"(?:static )?int " + re.escape(name) + r"\s*\([^;{}]*\)\s*\{", source)
    assert match, name
    start = source.index('{', match.start())
    depth = 1
    end = start + 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end]
for base in ['terento_mtp_install_map_file', 'terento_mtp_delete_managed_map', 'terento_mtp_delete_external_map']:
    legacy = body(base)
    assert 'return TERENTO_MTP_MUTATION_REFUSED;' in legacy, base
    assert not re.search(r'LIBMTP_|open_single_garmin_device|terento_dispatch_mutation', legacy), base
    live = body(base + '_authorized')
    assert 'validate_live_map_operation_device(' in live, base
    assert '!authorization || !record' in live, base
    assert re.search(re.escape(base + '_authorized') + r'\s*\([^;]*TerentoMTPMutationAuthorization[^;]*TerentoMTPMutationRecord', header, re.S), base
# Managed deletes check the recorded sampled proof or the full hash; external
# deletes always check the full hash and refuse any sampled proof.
content_checks = {'terento_mtp_delete_managed_map': 'verify_managed_deletion_content(',
                  'terento_mtp_delete_external_map': 'verify_deletion_content('}
for base, content_check in content_checks.items():
    live = body(base + '_authorized')
    for check in ['remote_size != expected_size_bytes', 'expected_size_bytes == 0',
                  'storage_id != profile->expected_storage_id', 'match_count != 1',
                  content_check, 'deletion_target_still_matches(',
                  'terento_dispatch_mutation(']:
        assert check in live, (base, check)
    assert live.index(content_check) < live.index('deletion_target_still_matches(') < live.index('terento_dispatch_mutation('), base
managed_content = body('verify_managed_deletion_content')
assert 'removal_proof_requested(authorization)' in managed_content
assert 'verify_deletion_samples(' in managed_content and 'verify_deletion_content(' in managed_content
external = body('terento_mtp_delete_external_map_authorized')
assert 'if (removal_proof_requested(authorization)) return TERENTO_MTP_MUTATION_REFUSED;' in external
assert external.index('removal_proof_requested(') < external.index('open_single_garmin_device(')
samples = body('verify_recorded_samples')
for check in ['validate_removal_plan(', 'valid_content_hash(expected_sha256)', 'valid_content_hash(sample_sha256)',
              '"DSKIMG"', '"GARMIN"', 'CC_SHA256_Final', 'strcasecmp(actual, sample_sha256)']:
    assert check in samples, check
    assert 'actual_item_id != expected_item_id' not in live, base
deletion_samples = body('verify_deletion_samples')
for check in ['verify_recorded_samples(', 'authorization->removal_sample_offsets',
              'authorization->removal_sample_sha256', '== TERENTO_RECORDED_SAMPLES_MATCH']:
    assert check in deletion_samples, check
# Safe Update's read-only check of the installed map by its recorded proof:
# live device, exact same-session object, recorded regions, final identity.
proof = body('terento_mtp_verify_managed_map_proof')
for check in ['validate_live_map_operation_device(', 'find_single_garmin_folder(', 'find_stage42_map_file(',
              'match_count != 1', 'remote_size != expected_size_bytes', 'storage_id != profile->expected_storage_id',
              'verify_recorded_samples(', 'deletion_target_still_matches(', 'TERENTO_MTP_MAP_CONTENT_MISMATCH']:
    assert check in proof, check
assert proof.index('verify_recorded_samples(') < proof.index('deletion_target_still_matches(')
assert not re.search(r'LIBMTP_Delete_Object|LIBMTP_Send|terento_dispatch_mutation|verify_deletion_content', proof)
assert re.search(r'int terento_mtp_verify_managed_map_proof\s*\(', header)
assert '#define TERENTO_MAP_OPERATION_PROFILE_VERSION 2' in source
for field in ['physical_identifier_source', 'physical_identifier', 'expected_storage_id']:
    assert field in header and field in body('validate_map_operation_profile'), field
physical = body('physical_identifier_matches')
assert 'LIBMTP_Get_Serialnumber' in physical and 'read_garmin_device_xml' in physical
assert 'physical_identifier_matches(profile, device)' in body('validate_live_map_operation_device')
print('PASS: legacy mutation entrypoints refuse; authorized operations enforce physical binding, live storage, content and final identity checks')
PYPROFILE

if grep -A5 '^        \*matched_samples += 1;' "$bridge" \
    | grep -q 'LIBMTP_Release_Device(device)'; then
    print -u2 "FAIL: sampled Install verification still closes MTP between every sample region"
    exit 1
fi

if ! grep -A6 '^        \*matched_samples += 1;' "$bridge" \
    | grep -q 'Healthy reads retain one session across every sample'; then
    print -u2 "FAIL: sampled Install verification does not document its low-churn session boundary"
    exit 1
fi

print "PASS: production map operations require a live-bound native profile"
print "PASS: production map operations do not use the lab PID lock"
print "PASS: Write Test remains locked to PID 0x51b8"
print "PASS: read-back and authorized delete re-resolve session-local MTP handles; delete requires same-session content proof"
print "PASS: sampled Install verification reuses one read-only MTP session"

# Execute the actual C filename guard without loading libmtp or touching USB.
# Existing Swift lifecycle fakes cannot catch a stricter native boundary.
python3 - "$bridge" <<'PYTEST'
import pathlib, subprocess, sys, tempfile
source = pathlib.Path(sys.argv[1]).read_text()
start = source.index("static int validate_stage42_target(")
end = source.index("static int validate_external_map_target(", start)
function = source[start:end]
program = r"""
#include <assert.h>
#include <ctype.h>
#include <stddef.h>
#include <string.h>
static void set_error(char *message, size_t capacity, const char *detail) {
    (void)message; (void)capacity; (void)detail;
}
""" + function + r"""
int main(void) {
    const char *valid[] = {
        "terento_freizeitkarte_ltu.img",
        "terento_opentopomap_ltu_contours.img",
        "terento_freizeitkarte_ltu_2026-09.img",
        "terento_maprando_lituanie_2026-09-02.img",
        "terento_maprando_lituanie_2028-02-29.img"
    };
    const char *invalid[] = {
        "terento_maprando_lituanie_2026-02-29.img",
        "terento_maprando_lituanie_2026-13-01.img",
        "terento_maprando_lituanie_2026-09-00.img",
        "terento_maprando_lituanie_2026-09-02_extra.img",
        "terento_maprando_lituanie_2026-09-02.img.extra",
        "terento_map-rando_lituanie_2026-09-02.img",
        "terento_maprando_lituanie_2026-9-2.img",
        "terento_maprando_lituanie_2026-09--02.img",
        "terento_2026-09-02.img",
        "../terento_maprando_lituanie_2026-09-02.img",
        "terento_maprando/../lituanie.img", "gmappmap.img"
    };
    for (size_t i = 0; i < sizeof(valid) / sizeof(valid[0]); i++)
        assert(validate_stage42_target(valid[i], NULL, 0) == 0);
    for (size_t i = 0; i < sizeof(invalid) / sizeof(invalid[0]); i++)
        assert(validate_stage42_target(invalid[i], NULL, 0) != 0);
    assert(validate_stage42_target(NULL, NULL, 0) != 0);
    return 0;
}
"""
with tempfile.TemporaryDirectory(prefix="terento-native-target-") as directory:
    c = pathlib.Path(directory) / "target.c"
    binary = pathlib.Path(directory) / "target"
    c.write_text(program)
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", str(c), "-o", str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print("PASS: native managed targets accept exact monthly/daily update suffixes and reject invalid dates/paths")
PYTEST

# Exercise the exact production coverage planner without libmtp or USB.
coverage_build_dir="$(mktemp -d "${TMPDIR:-/tmp}/terento-sample-coverage.XXXXXX")"
trap 'rm -rf "$coverage_build_dir"' EXIT
cc -std=c11 -Wall -Wextra -Werror \
    -I "$project_root/Sources/LibMTPBridge" \
    "$project_root/Tests/TerentoPoCTests/SampleCoverageTests.c" \
    -o "$coverage_build_dir/coverage"
"$coverage_build_dir/coverage"

# Check the pinned native diagnostic patch without compiling or opening USB.
python3 - "$project_root/../../Packaging/NativeDependencies/patch-partial-read-diagnostics.pl" <<'PYPATCH'
import pathlib, subprocess, sys, tempfile
patch = sys.argv[1]
source = '''    ret = ptp_android_getpartialobject64(params, id, offset, maxbytes, data, size);
  }
  if (ret == PTP_RC_OK)
      return 0;
  return -1;
'''
with tempfile.TemporaryDirectory(prefix="terento-ptp-patch-") as directory:
    path = pathlib.Path(directory) / "libmtp.c"
    path.write_text("/* before */\n" + source + "/* after */\n")
    subprocess.run(["/usr/bin/perl", patch, str(path)], check=True)
    expected = path.read_text()
    assert expected == ("/* before */\n" + source.replace(
        "  return -1;", '  add_ptp_error_to_errorstack(device, ret, "Terento partial read response");\n  return -1;') + "/* after */\n")
    subprocess.run(["/usr/bin/perl", patch, str(path)], check=True)
    assert path.read_text() == expected
    for invalid in (source + source, source.replace("maxbytes, data, size", "other, data, size")):
        path.write_text(invalid)
        result = subprocess.run(["/usr/bin/perl", patch, str(path)], capture_output=True)
        assert result.returncode != 0 and path.read_text() == invalid
print("PASS: PTP diagnostics patch changes only failed response, is idempotent and rejects source drift")
PYPATCH

# The send-failure step texts the bridge reads are exactly the ones the build
# verifies in the pinned libmtp source, and that check rejects drift.
python3 - "$project_root/../../Packaging/NativeDependencies/verify-send-failure-texts.py" "$bridge" <<'PYSEND'
import pathlib, re, subprocess, sys, tempfile
verifier, bridge = sys.argv[1], pathlib.Path(sys.argv[2]).read_text()
body = bridge.split("static void describe_map_send_failure(", 1)[1].split("\n}\n", 1)[0]
bridge_texts = re.findall(r'\{"([^"]+)", TERENTO_WRITE_STEP_', body)
assert len(bridge_texts) == 6, bridge_texts
assert 'ptp_prefix[] = "PTP Layer error "' in body
required = pathlib.Path(verifier).read_text().split("required = (", 1)[1].split("\n)", 1)[0]
verified = re.findall(r"'\"([^\"]+)\"'", required)
assert sorted(bridge_texts) == sorted(text for text in verified if "%" not in text), (bridge_texts, verified)
pinned = """
    snprintf(outstr, sizeof(outstr), "PTP Layer error %04x: %s", ptp_error, error_text);
    add_error_to_errorstack(device, LIBMTP_ERROR_GENERAL, "LIBMTP_Send_File_From_File(): Could not open source file.");
    add_error_to_errorstack(device, LIBMTP_ERROR_CANCELLED, "LIBMTP_Send_File_From_File_Descriptor(): Cancelled transfer.");
    add_ptp_error_to_errorstack(device, ret, "LIBMTP_Send_File_From_File_Descriptor(): "
\t\t\t\t"Could not send object.");
    add_error_to_errorstack(device, LIBMTP_ERROR_GENERAL,
\t\t\t    "LIBMTP_Send_File_From_File_Descriptor(): "
\t\t\t    "Could not retrieve updated metadata.");
      add_ptp_error_to_errorstack(device, ret, "send_file_object_info():"
\t\t\t\t  "Could not send object property list.");
      add_ptp_error_to_errorstack(device, ret, "send_file_object_info(): "
\t\t\t\t  "Could not send object info.");
"""
with tempfile.TemporaryDirectory(prefix="terento-send-texts-") as directory:
    path = pathlib.Path(directory) / "libmtp.c"
    path.write_text(pinned)
    subprocess.run([sys.executable, verifier, str(path)], check=True)
    for drift in ("Could not send object info.", "Cancelled transfer.", "PTP Layer error %04x: %s",
                  "Could not send object."):
        drifted = pinned.replace(drift, drift[:1] + "X" + drift[1:], 1)
        assert drifted != pinned, drift
        path.write_text(drifted)
        result = subprocess.run([sys.executable, verifier, str(path)], capture_output=True)
        assert result.returncode != 0, drift
print("PASS: send-failure step texts match the pinned-source verification and reject drift")
PYSEND

# Exercise the pinned session patch and generated cleanup against fake USB.
python3 "$project_root/Tests/TerentoPoCTests/USBLifecyclePatchTests.py" \
    "$project_root/../../Packaging/NativeDependencies/patch-usb-session-lifecycle.pl"

python3 "$project_root/Tests/TerentoPoCTests/USBRecoveryPatchTests.py" \
    "$project_root/../../Packaging/NativeDependencies/patch-usb-recovery.py"

python3 "$project_root/Tests/TerentoPoCTests/USBDeviceReferenceTests.py" \
    "$project_root/../../Packaging/NativeDependencies/patch-usb-device-references.py"

python3 "$project_root/Tests/TerentoPoCTests/ValidatedPartialReadPatchTests.py" \
    "$project_root/../../Packaging/NativeDependencies/patch-validated-partial-read.py"

python3 "$project_root/Tests/TerentoPoCTests/ReadTransferTimeoutPatchTests.py" \
    "$project_root/../../Packaging/NativeDependencies/patch-read-transfer-timeout.py"

# Read-only sessions shorten the USB transfer timeout after OpenSession; a
# stalled read releases USB without CloseSession and never takes the fallback
# full walk. Writes, deletes and the sampled read-back keep libmtp's timeout.
build_script="$project_root/../../Packaging/NativeDependencies/build.sh"
if ! grep -q 'patch-read-transfer-timeout.py" "$libmtp_source/src/libusb1-glue.c" "$libmtp_source/src/libmtp.sym" "$libmtp_source/src/libmtp.c"' "$build_script" \
    || ! grep -q '^LIBMTP_LOCAL_PATCH=".*-read-timeout-v2"$' "$build_script"; then
    print -u2 "FAIL: the bundled libmtp build does not apply the read transfer timeout patch"
    exit 1
fi
for reader in read_file_inventory_session read_prefixes_in_session terento_mtp_read_snapshot_diagnostic; do
    body="$(awk "/^(static )?int ${reader}\\(/,/^}/" "$bridge")"
    if ! print -r -- "$body" | grep -q 'begin_read_only_session(device);' \
        || ! print -r -- "$body" | grep -q 'read_transfer_timed_out()' \
        || ! print -r -- "$body" | grep -q 'end_stalled_read(device'; then
        print -u2 "FAIL: $reader does not bound and end a stalled read"
        exit 1
    fi
done
if [[ "$(grep -c 'begin_read_only_session(device);' "$bridge")" -ne 3 ]]; then
    print -u2 "FAIL: the read transfer timeout is used outside the three read-only sessions"
    exit 1
fi
stall_end="$(awk '/^static int end_stalled_read\(/,/^}/' "$bridge")"
if ! print -r -- "$stall_end" | grep -q 'abort_failed_device(device)' \
    || print -r -- "$stall_end" | grep -q 'LIBMTP_[A-Z][A-Za-z_]*(\|ptp_[a-z_]*('; then
    print -u2 "FAIL: a stalled read must release USB without further device I/O"
    exit 1
fi
scope_session="$(awk '/^static int read_file_inventory_session\(/,/^}/' "$bridge")"
if ! print -r -- "$scope_session" | grep -B2 -A3 'read_transfer_timed_out()' | grep -q 'goto cleanup'; then
    print -u2 "FAIL: a stalled scoped walk must not fall back to the full walk"
    exit 1
fi
print "PASS: read-only sessions end a stalled USB transfer themselves, without CloseSession"

# Full-object deletion hashing keeps exact counts. Bundled builds use the
# validated read for every Garmin; only the legacy harness keeps upstream.
validated_helper="$(awk '/^static int read_validated_partial_object\(/,/^}/' "$bridge")"
if ! print -r -- "$validated_helper" | grep -q '#if defined(TERENTO_BUNDLED_MTP)' \
    || ! print -r -- "$validated_helper" | grep -q 'return LIBMTP_Terento_GetPartialObject_Validated(device' \
    || print -r -- "$validated_helper" | grep -q 'profile\|product_id\|0x51b8'; then
    print -u2 "FAIL: validated partial read is not device-independent in bundled builds"
    exit 1
fi
deletion_reader="$(awk '/^static int verify_deletion_content\(/,/^}/' "$bridge")"
if print -r -- "$deletion_reader" | grep -q 'LIBMTP_GetPartialObject(' \
    || ! print -r -- "$deletion_reader" | grep -q 'read_validated_partial_object(device, object_id' \
    || ! print -r -- "$deletion_reader" | grep -q 'count == requested'; then
    print -u2 "FAIL: deletion content hashing lost its validated exact-count read"
    exit 1
fi
print "PASS: validated partial reads keep exact-count full-content hashing"
