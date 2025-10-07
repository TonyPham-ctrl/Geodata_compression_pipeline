#!/usr/bin/env python3
# compres_sir.py — Safe parent-size header updater + preview (keep original filename, no suffix)
# Usage A (redirected input; writes copy in CWD with SAME BASENAME):  python compres_sir.py < path\to\model.csv
# Usage B (explicit path; updates IN PLACE):                          python compres_sir.py "path\to\model.csv"
#
# All messages go to STDERR; STDOUT stays empty. Exits with EXIT_CODE.

import sys, os, shutil, tempfile
from typing import Optional

# ─── EDIT THESE ───────────────────────────────────────────────────────────────
PARENT_X   = 4
PARENT_Y   = 4
PARENT_Z   = 4
HEAD_LINES = 10
EXIT_CODE  = 14
OVERWRITE_CWD = True   # if a file with same basename already exists in CWD, overwrite it
# ──────────────────────────────────────────────────────────────────────────────

def eprint(msg=""):
    try:
        if hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    sys.stderr.write(str(msg) + "\n")

def resolve_stdin_path_windows() -> Optional[str]:
    if os.name != "nt":
        return None
    try:
        import msvcrt
        from ctypes import windll, create_unicode_buffer
        from ctypes import wintypes

        h = msvcrt.get_osfhandle(sys.stdin.fileno())
        FILE_TYPE_DISK = 0x0001
        if windll.kernel32.GetFileType(wintypes.HANDLE(h)) != FILE_TYPE_DISK:
            return None

        GetFinalPathNameByHandleW = windll.kernel32.GetFinalPathNameByHandleW
        GetFinalPathNameByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
        GetFinalPathNameByHandleW.restype  = wintypes.DWORD

        size = 260
        while True:
            buf = create_unicode_buffer(size)
            n = GetFinalPathNameByHandleW(wintypes.HANDLE(h), buf, size, 0)
            if n == 0:
                return None
            if n >= size:
                size = n + 1
                continue
            path = buf.value
            break

        if path.startswith("\\\\?\\UNC\\"):
            path = "\\\\" + path[8:]
        elif path.startswith("\\\\?\\"):
            path = path[4:]

        return os.path.abspath(path)
    except Exception:
        return None

def resolve_path_posix() -> Optional[str]:
    if os.name == "nt":
        return None
    for candidate in ("/proc/self/fd/0", "/dev/fd/0"):
        try:
            p = os.path.realpath(candidate)
            if os.path.isfile(p):
                return os.path.abspath(p)
        except Exception:
            pass
    return None

def rewrite_header_stream(fin, fout, px: int, py: int, pz: int) -> None:
    line1 = fin.readline()
    if not line1:
        raise RuntimeError("Empty CSV: missing header line")
    parts = [s.strip() for s in line1.split(",")]
    if len(parts) != 6:
        raise RuntimeError(f"Bad header (need 6 ints): {line1!r}")
    try:
        x, y, z = map(int, parts[:3])
    except Exception as e:
        raise RuntimeError(f"First three header fields must be integers: {line1!r}") from e
    fout.write(f"{x},{y},{z},{px},{py},{pz}\n")
    shutil.copyfileobj(fin, fout)

def rewrite_in_place(csv_path: str, px: int, py: int, pz: int) -> None:
    dir_ = os.path.dirname(os.path.abspath(csv_path)) or "."
    fd, tmp_path = tempfile.mkstemp(prefix="reparent_", suffix=".csv", dir=dir_)
    os.close(fd)
    try:
        with open(csv_path, "r", newline="") as fin, open(tmp_path, "w", newline="") as fout:
            rewrite_header_stream(fin, fout, px, py, pz)
        os.replace(tmp_path, csv_path)
    finally:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass

def write_copy_in_cwd(src_path: str, px: int, py: int, pz: int, overwrite: bool) -> str:
    """Create updated copy in CURRENT WORKING DIRECTORY with SAME BASENAME (no suffix)."""
    base  = os.path.basename(src_path)
    out   = os.path.abspath(os.path.join(os.getcwd(), base))
    if (not overwrite) and os.path.exists(out):
        raise FileExistsError(f"Destination already exists: {out}")
    with open(src_path, "r", newline="") as fin, open(out, "w", newline="") as fout:
        rewrite_header_stream(fin, fout, px, py, pz)
    return out

def head_file(path: str, n_lines: int) -> None:
    try:
        with open(path, "rb") as f:
            data = f.read(1_048_576)
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = data.decode("latin-1", errors="replace")
        lines = text.splitlines()
        eprint(f"== {path} (first {min(n_lines, len(lines))} lines) ==")
        for i, line in enumerate(lines[:n_lines], 1):
            eprint(f"L{i}: {line}")
    except Exception as e:
        eprint(f"== {path} (error: {e}) ==")

def main() -> int:
    arg_path   = sys.argv[1] if len(sys.argv) > 1 else None
    stdin_path = None if arg_path else (resolve_stdin_path_windows() or resolve_path_posix())

    eprint(f"CWD: {os.getcwd()}")
    if arg_path:
        target = os.path.abspath(arg_path)
        eprint(f"Explicit path: {target}")
        mode = "inplace"
    elif stdin_path:
        target = stdin_path
        eprint(f"Resolved stdin path: {target}")
        mode = "cwd_copy_same_name"
    else:
        eprint("Resolved stdin path: <unavailable> (pipe/console)")
        eprint("[error] No file path provided and stdin is not a regular file.")
        return EXIT_CODE

    try:
        if mode == "inplace":
            rewrite_in_place(target, PARENT_X, PARENT_Y, PARENT_Z)
            eprint(f"[ok] Updated header IN PLACE to ({PARENT_X},{PARENT_Y},{PARENT_Z}) at: {target}\n")
            preview_path = target
        else:
            # Do NOT attempt in-place while file is our stdin (Windows lock).
            out_path = write_copy_in_cwd(target, PARENT_X, PARENT_Y, PARENT_Z, OVERWRITE_CWD)
            eprint(f"[ok] Wrote updated CSV in CWD with SAME NAME: {out_path}")
            eprint(f"[note] Original left untouched: {target}\n")
            preview_path = out_path

        head_file(preview_path, HEAD_LINES)
        return EXIT_CODE
    except Exception as e:
        eprint(f"[error] {e}")
        return EXIT_CODE

if __name__ == "__main__":
    raise SystemExit(main())