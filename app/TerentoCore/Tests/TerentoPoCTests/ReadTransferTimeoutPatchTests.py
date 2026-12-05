"""Pinned read transfer timeout patch contract on synthetic libusb1-glue and libmtp sources."""
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

patch = Path(sys.argv[1])
define = "#define USB_TIMEOUT_LONG        60000\n"
read_timeout = "    if (ret == LIBUSB_ERROR_TIMEOUT) {\n      return PTP_ERROR_TIMEOUT;\n    }\n"
write_failure = "\t    if (ret != LIBUSB_SUCCESS) {\n              free(bytes);\n\t      return PTP_ERROR_IO;\n\t    }\n"
zero_write = "  if (ret != LIBUSB_SUCCESS)\n    return PTP_ERROR_IO;\n  return PTP_RC_OK;\n}\n"
setter = "void set_usb_device_timeout(PTP_USB *ptp_usb, int timeout)\n{\n  ptp_usb->timeout = timeout;\n}\n"
source = (define + "static short ptp_read_func(void) {\n" + read_timeout + "}\n"
          + "static short ptp_write_func(void) {\n" + write_failure + zero_write
          + "void close_device (PTP_USB *ptp_usb, PTPParams *params)\n{\n}\n" + setter)
symbols = "LIBMTP_FreeMemory\nLIBMTP_Terento_Abort_Device\n"
# Upstream 1.1.23 LIBMTP_Get_Files_And_Folders loop, compilable with the fakes
# below: a failed metadata read skips to the next object.
listing = """    file = LIBMTP_Get_Filemetadata(device, currentHandles.Handler[i]);
    if (file == NULL)
      continue;
"""
library = """#include <stdlib.h>
typedef struct LIBMTP_file_struct { struct LIBMTP_file_struct *next; unsigned id; } LIBMTP_file_t;
typedef struct { unsigned *Handler; unsigned n; } PTPObjectHandles;
typedef int LIBMTP_mtpdevice_t;
#define LIBMTP_ERROR_GENERAL 1
LIBMTP_file_t *LIBMTP_Get_Filemetadata(LIBMTP_mtpdevice_t *device, unsigned handle);
void LIBMTP_destroy_file_t(LIBMTP_file_t *file);
static void add_error_to_errorstack(LIBMTP_mtpdevice_t *device, int code, const char *text);
LIBMTP_file_t *LIBMTP_Get_Files_And_Folders(LIBMTP_mtpdevice_t *device, PTPObjectHandles currentHandles)
{
  LIBMTP_file_t *retfiles = NULL;
  LIBMTP_file_t *curfile = NULL;
  unsigned int i = 0;
  for (i = 0; i < currentHandles.n; i++) {
    LIBMTP_file_t *file;

    // Get metadata for one file, if it fails, try next file
""" + listing + """
    if (curfile == NULL) {
      curfile = file;
      retfiles = file;
    } else {
      curfile->next = file;
      curfile = file;
    }
  }

  free(currentHandles.Handler);
  return retfiles;
}
"""
# Handles 1..6; metadata of 3 fails. With a timed-out transfer the listing
# must stop there (no read of 4..6), free what it built and report an error.
harness = r"""
#include <stdio.h>
#include <string.h>
static int pending, reads, errors, destroyed, alive;
int LIBMTP_Terento_Transfer_Timed_Out_Pending(void) { return pending; }
LIBMTP_file_t *LIBMTP_Get_Filemetadata(LIBMTP_mtpdevice_t *device, unsigned handle) {
  ++reads;
  if (handle == 3) return NULL;
  LIBMTP_file_t *f = calloc(1, sizeof *f); f->id = handle; ++alive; return f;
}
void LIBMTP_destroy_file_t(LIBMTP_file_t *file) { ++destroyed; --alive; free(file); }
static void add_error_to_errorstack(LIBMTP_mtpdevice_t *device, int code, const char *text) {
  if (code == LIBMTP_ERROR_GENERAL && strstr(text, "timed out")) ++errors;
}
static PTPObjectHandles handles(void) {
  PTPObjectHandles h; h.n = 6; h.Handler = malloc(6 * sizeof *h.Handler);
  for (unsigned i = 0; i < 6; ++i) h.Handler[i] = i + 1;
  return h;
}
int main(void) {
  LIBMTP_mtpdevice_t device = 0;
  LIBMTP_file_t *list = LIBMTP_Get_Files_And_Folders(&device, handles());
  int count = 0;
  while (list) { LIBMTP_file_t *n = list->next; ++count; LIBMTP_destroy_file_t(list); list = n; }
  if (count != 5 || reads != 6 || errors != 0) { puts("FAIL: an ordinary metadata failure no longer skips"); return 1; }
  pending = 1; reads = destroyed = 0;
  list = LIBMTP_Get_Files_And_Folders(&device, handles());
  if (list != NULL || reads != 3 || errors != 1 || destroyed != 2 || alive != 0) {
    printf("FAIL: timed-out listing list=%p reads=%d errors=%d destroyed=%d alive=%d\n",
           (void *)list, reads, errors, destroyed, alive);
    return 1;
  }
  return 0;
}
"""


def run(directory, text, exports=symbols, library_text=library):
    c_path = Path(directory) / "libusb1-glue.c"
    sym_path = Path(directory) / "libmtp.sym"
    lib_path = Path(directory) / "libmtp.c"
    c_path.write_text(text)
    sym_path.write_text(exports)
    lib_path.write_text(library_text)
    result = subprocess.run([sys.executable, str(patch), str(c_path), str(sym_path), str(lib_path)],
                            capture_output=True)
    return result, c_path.read_text(), sym_path.read_text(), lib_path.read_text()


with tempfile.TemporaryDirectory(prefix="terento-read-timeout-") as directory:
    result, patched, exported, patched_library = run(directory, source)
    assert result.returncode == 0, result.stderr
    # Declared before the read/write functions that set it.
    assert patched.index("static int terento_transfer_timed_out = 0;") < patched.index("ptp_read_func")
    # Every bulk data/response timeout is recorded; nothing else in those paths changes.
    assert patched.count("terento_transfer_timed_out = 1;") == 3
    assert "return PTP_ERROR_TIMEOUT;" in patched and patched.count("return PTP_ERROR_IO;") == 2
    setter_body = patched[patched.index("void LIBMTP_Terento_Set_Transfer_Timeout("):]
    setter_body = setter_body[:setter_body.index("\n}\n")]
    # Only ever shortens the open session's timeout; never sends anything.
    assert "milliseconds > ptp_usb->timeout) return;" in setter_body
    assert not re.search(r"libusb_|ptp_[a-z]+\(", setter_body)
    take = patched[patched.index("int LIBMTP_Terento_Take_Transfer_Timed_Out(void)"):]
    assert "terento_transfer_timed_out = 0;" in take[:take.index("\n}\n")]
    for name in ("LIBMTP_Terento_Set_Transfer_Timeout", "LIBMTP_Terento_Take_Transfer_Timed_Out"):
        assert exported.splitlines().count(name) == 1, name
    # The listing check reads the flag without clearing it (the bridge still
    # takes it to report the stall) and stays internal to the library.
    pending = patched[patched.index("int LIBMTP_Terento_Transfer_Timed_Out_Pending(void)"):]
    pending = pending[:pending.index("\n}\n")]
    assert "return terento_transfer_timed_out;" in pending and "= 0" not in pending
    assert "LIBMTP_Terento_Transfer_Timed_Out_Pending" not in exported
    # Only the failed-metadata branch of the listing changes.
    assert patched_library.count("LIBMTP_Terento_Transfer_Timed_Out_Pending()") == 1
    assert patched_library.count("continue;") == 1 and "if (file == NULL)\n      continue;" not in patched_library

    compiler = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
    assert compiler, "no C compiler for the listing behaviour check"
    program = Path(directory) / "listing.c"
    program.write_text(patched_library + harness)
    binary = Path(directory) / "listing"
    built = subprocess.run([compiler, "-Wall", "-Werror", "-o", str(binary), str(program)], capture_output=True)
    assert built.returncode == 0, built.stderr.decode()
    ran = subprocess.run([str(binary)], capture_output=True)
    assert ran.returncode == 0, ran.stdout.decode() + ran.stderr.decode()

    again, repeated, repeated_symbols, repeated_library = run(directory, patched, exported, patched_library)
    assert again.returncode == 0 and repeated == patched and repeated_symbols == exported
    assert repeated_library == patched_library

    for anchor in (define, read_timeout, write_failure, zero_write, setter):
        for invalid in (source.replace(anchor, ""), source + anchor):
            failed, unchanged, unchanged_symbols, unchanged_library = run(directory, invalid)
            assert failed.returncode != 0 and unchanged == invalid and unchanged_symbols == symbols
            assert unchanged_library == library
    # Listing drift: nothing is written, the glue included.
    for invalid in (library.replace(listing, ""), library + listing):
        failed, unchanged, unchanged_symbols, unchanged_library = run(directory, source, symbols, invalid)
        assert failed.returncode != 0 and unchanged == source and unchanged_symbols == symbols
        assert unchanged_library == invalid

print("PASS: read transfer timeout patch records bulk timeouts, only shortens the timeout, stops a listing at the first object after a timeout (compiled check), is idempotent and rejects source drift")
