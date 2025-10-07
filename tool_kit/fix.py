#!/usr/bin/env python3
# print_recon.py — rewrite ONLY the parent sizes in the header of a block-model CSV.
# Usage (Windows, no args):  python print_recon.py < path\to\model.csv
# The script attempts an in-place header rewrite; if not possible, it writes a new file
# "reparented_px{X}_py{Y}_pz{Z}.csv" in the current working directory.
#
# Header format expected on line 1:
#   x_count,y_count,z_count,parent_size_x,parent_size_y,parent_size_z
#
# ─────────────────────────────────────────────────────────────────────────────

import sys             # access stdin, stderr, exit
import os              # path ops, OS detection
import shutil          # efficient stream copy
import tempfile        # safe temp files for atomic replace
from typing import Optional  # type hints

# ─── EDIT THESE THREE VALUES ──────────────────────────────────────────────────
PARENT_X = 4  # desired parent_size_x
PARENT_Y = 4  # desired parent_size_y
PARENT_Z = 4  # desired parent_size_z
# ─────────────────────────────────────────────────────────────────────────────


def _resolve_stdin_path_windows() -> Optional[str]:
    """
    Windows: if stdin is redirected from a disk file (using '< file.csv'),
    return the absolute file path for that handle. Otherwise return None.
    """
    if os.name != "nt":
        return None
    try:
        import msvcrt
        from ctypes import windll, create_unicode_buffer
        from ctypes import wintypes

        # Get the OS handle for stdin (fd 0)
        handle = msvcrt.get_osfhandle(sys.stdin.fileno())

        # FILE_TYPE_DISK == 0x0001 → ensure it's a real file, not a pipe/console.
        FILE_TYPE_DISK = 0x0001
        if windll.kernel32.GetFileType(wintypes.HANDLE(handle)) != FILE_TYPE_DISK:
            return None

        # Query the final path from the handle.
        GetFinalPathNameByHandleW = windll.kernel32.GetFinalPathNameByHandleW
        GetFinalPathNameByHandleW.argtypes = [
            wintypes.HANDLE,    # hFile
            wintypes.LPWSTR,    # lpszFilePath
            wintypes.DWORD,     # cchFilePath
            wintypes.DWORD      # dwFlags
        ]
        GetFinalPathNameByHandleW.restype = wintypes.DWORD

        size = 260  # start with MAX_PATHish, grow if needed
        while True:
            buf = create_unicode_buffer(size)
            n = GetFinalPathNameByHandleW(wintypes.HANDLE(handle), buf, size, 0)
            if n == 0:
                return None
            if n >= size:
                size = n + 1
                continue
            path = buf.value
            break

        # Normalize the infamous \\?\ and \\?\UNC\ prefixes into regular paths.
        # NOTE: use normal strings here; raw strings ending with '\' are invalid in Python.
        if path.startswith("\\\\?\\UNC\\"):
            # \\?\UNC\server\share\path → \\server\share\path
            path = "\\\\" + path[8:]
        elif path.startswith("\\\\?\\"):
            # \\?\C:\path → C:\path
            path = path[4:]

        # Return an absolute normal path string.
        return os.path.abspath(path)
    except Exception:
        return None


def _resolve_stdin_path_posix() -> Optional[str]:
    """
    Best-effort path resolution on POSIX systems.
    - Linux: /proc/self/fd/0 is a symlink to the source; resolves for regular files.
    - macOS: /dev/fd/0 may resolve to a pseudo path; often not a real file path.
    Returns a usable absolute path if confidently resolved, else None.
    """
    if os.name == "nt":
        return None

    # Try Linux’s /proc first
    proc_fd0 = "/proc/self/fd/0"
    try:
        if os.path.islink(proc_fd0):
            real = os.path.realpath(proc_fd0)
            if os.path.isfile(real):
                return os.path.abspath(real)
    except Exception:
        pass

    # Try /dev/fd/0 (may not map back to a real file on macOS)
    dev_fd0 = "/dev/fd/0"
    try:
        if os.path.islink(dev_fd0):
            real = os.path.realpath(dev_fd0)
            if os.path.isfile(real):
                return os.path.abspath(real)
    except Exception:
        pass

    return None


def _rewrite_header_stream(fin, fout, px: int, py: int, pz: int) -> None:
    """
    Read header from 'fin', write same x,y,z with new px,py,pz to 'fout',
    then copy the rest of the file through unchanged.
    """
    line1 = fin.readline()
    if not line1:
        raise RuntimeError("Empty CSV: missing header line")

    parts = [s.strip() for s in line1.split(",")]
    if len(parts) != 6:
        raise RuntimeError(f"Bad header (expect 6 comma-separated ints): {line1!r}")

    # Parse only x,y,z; we will overwrite parent sizes.
    try:
        x, y, z = map(int, parts[:3])
    except Exception as e:
        raise RuntimeError(f"Header counts must be integers: {line1!r}") from e

    # Write new header with desired parent sizes.
    fout.write(f"{x},{y},{z},{px},{py},{pz}\n")

    # Stream-copy the remainder verbatim.
    shutil.copyfileobj(fin, fout)


def _rewrite_header_in_place(csv_path: str, px: int, py: int, pz: int) -> None:
    """
    Safely replace the first line of 'csv_path' with updated parent sizes.
    Writes to a temp file in the same directory, then atomically replaces.
    """
    directory = os.path.dirname(os.path.abspath(csv_path)) or "."
    fd, tmp_path = tempfile.mkstemp(prefix="reparent_", suffix=".csv", dir=directory)
    os.close(fd)

    try:
        with open(csv_path, "r", newline="") as fin, open(tmp_path, "w", newline="") as fout:
            _rewrite_header_stream(fin, fout, px, py, pz)
        os.replace(tmp_path, csv_path)  # atomic on the same filesystem
    finally:
        # Best-effort cleanup if something went wrong mid-way
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass


def main() -> int:
    """
    Orchestrates:
      1) Try to discover the real path behind stdin redirection.
      2) If found, close stdin (release lock) and do an in-place header update.
      3) Else, read from stdin and write a new 'reparented_*.csv' in CWD.
    """
    # First, attempt to resolve the file path behind '< file.csv'
    csv_path = _resolve_stdin_path_windows() or _resolve_stdin_path_posix()

    # If we have a resolvable, existing file, prefer in-place replacement.
    if csv_path and os.path.isfile(csv_path):
        try:
            # Release read-handle so we can replace the file on Windows.
            try:
                sys.stdin.close()
            except Exception:
                pass

            _rewrite_header_in_place(csv_path, PARENT_X, PARENT_Y, PARENT_Z)
            print(
                f"[ok] Updated header to parent sizes "
                f"({PARENT_X},{PARENT_Y},{PARENT_Z}) at: {csv_path}",
                file=sys.stderr,
            )
            return 0
        except Exception as e:
            # If in-place failed (e.g., permission/share issues), fall back.
            print(f"[warn] In-place update failed ({e}). Falling back to write a new file.", file=sys.stderr)

    # Fallback path: stdin → new file in CWD (works on any OS).
    line1 = sys.stdin.readline()
    if not line1:
        print("[error] No input on stdin and no file path detected.", file=sys.stderr)
        return 2

    # Validate header and build new file path.
    parts = [s.strip() for s in line1.split(",")]
    if len(parts) != 6:
        print(f"[error] Bad header on stdin: {line1!r}", file=sys.stderr)
        return 3

    try:
        x, y, z = map(int, parts[:3])
    except Exception:
        print(f"[error] First three header items must be integers: {line1!r}", file=sys.stderr)
        return 4

    out_name = f"reparented_px{PARENT_X}_py{PARENT_Y}_pz{PARENT_Z}.csv"
    out_path = os.path.abspath(out_name)

    with open(out_path, "w", newline="") as fout:
        fout.write(f"{x},{y},{z},{PARENT_X},{PARENT_Y},{PARENT_Z}\n")
        shutil.copyfileobj(sys.stdin, fout)

    print(f"[ok] Wrote updated CSV to: {out_path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())