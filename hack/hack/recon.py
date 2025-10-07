# recon.py
# Purpose: print CWD tree + first N lines of selected files.
# Stdout: empty
# Stderr: all output
# Exit:   14 (so UIs that only show stderr on non-zero exit will display it)

import os, sys, io, glob, re

# ---------- EMBEDDED CONFIG (edit here) ----------
CONFIG = {
    # Tree look
    "TREE_ASCII": True,          # True = ASCII ('|--', '\--'); False = box drawing (├──, └──)
    "TREE_DEPTH": None,          # None = unlimited depth; or set an int like 2
    "INCLUDE_HIDDEN": True,      # include dotfiles

    # File previews
    "HEAD_LINES": 100,             # show first N lines (you asked for 5)
    "HEAD_FILES": [              # files/patterns to preview (you asked for these two)
        "2025_runnerC.py",
        "2025_dummy_input.csv",
    ],
    "HEAD_MAX_BYTES": 1_048_576, # safety cap per file (1 MB)

    # Exit code to force stderr display
    "EXIT_CODE": 14,
}
# --------------------------------------------------

# Make stderr UTF-8 if the console supports it
try:
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

def eprint(s=""):
    sys.stderr.write(s + "\n")

USE_ASCII = CONFIG["TREE_ASCII"]
TREE_DEPTH = CONFIG["TREE_DEPTH"]
INCLUDE_HIDDEN = CONFIG["INCLUDE_HIDDEN"]

BRANCH = "|-- " if USE_ASCII else "├── "
LAST   = "\\-- " if USE_ASCII else "└── "
VERT   = "|   " if USE_ASCII else "│   "
SPACE  = "    "

def list_entries(path):
    try:
        with os.scandir(path) as it:
            ents = [e for e in it if INCLUDE_HIDDEN or not e.name.startswith(".")]
    except PermissionError:
        eprint(f"{path} [permission denied]")
        return []
    ents.sort(key=lambda d: (not d.is_dir(follow_symlinks=False), d.name.lower()))
    return ents

def tree(path, prefix="", depth_left=None, visited=None):
    if visited is None: visited = set()
    entries = list_entries(path)
    total = len(entries)
    for i, entry in enumerate(entries):
        is_last = (i == total - 1)
        connector = LAST if is_last else BRANCH
        try:
            is_dir = entry.is_dir(follow_symlinks=False)
        except OSError:
            is_dir = False
        eprint(f"{prefix}{connector}{entry.name}{'/' if is_dir else ''}")
        if is_dir and (depth_left is None or depth_left > 1):
            try:
                st = entry.stat(follow_symlinks=False)
                key = (st.st_dev, st.st_ino)
            except OSError:
                key = None
            if key and key in visited:
                eprint(prefix + (SPACE if is_last else VERT) + "(cycle)")
            else:
                if key: visited.add(key)
                tree(entry.path,
                     prefix + (SPACE if is_last else VERT),
                     None if depth_left is None else depth_left - 1,
                     visited)

# ---- head previews ----

HEAD_LINES = int(CONFIG["HEAD_LINES"])
HEAD_MAX_BYTES = int(CONFIG["HEAD_MAX_BYTES"])
HEAD_PATTERNS = list(CONFIG["HEAD_FILES"])

def is_probably_binary(b: bytes) -> bool:
    if not b: return False
    if b'\x00' in b: return True
    text_chars = b"\t\r\n\f\b" + bytes(range(32, 127))
    nontext = sum(ch not in text_chars for ch in b)
    return nontext / max(1, len(b)) > 0.30

def hexdump(b: bytes, max_len=128) -> str:
    b = b[:max_len]
    lines = []
    for off in range(0, len(b), 16):
        chunk = b[off:off+16]
        hexpart = " ".join(f"{x:02X}" for x in chunk)
        ascpart = "".join(chr(x) if 32 <= x < 127 else "." for x in chunk)
        lines.append(f"{off:04X}  {hexpart:<47}  {ascpart}")
    return "\n".join(lines)

def head_file(path, n_lines=10, max_bytes=1_048_576):
    try:
        with open(path, "rb") as f:
            prefix = f.read(4096)
            if is_probably_binary(prefix):
                eprint(f"== {path} (binary; first {min(128,len(prefix))} bytes) ==")
                eprint(hexdump(prefix, 128))
                return
            rest = f.read(max(0, max_bytes - len(prefix)))
            data = prefix + rest
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                text = data.decode("latin-1", errors="replace")
            lines = text.splitlines()
            eprint(f"== {path} (first {min(n_lines, len(lines))} lines) ==")
            for i, line in enumerate(lines[:n_lines], 1):
                eprint(f"L{i}: {line}")
    except FileNotFoundError:
        eprint(f"== {path} (not found) ==")
    except PermissionError:
        eprint(f"== {path} (permission denied) ==")
    except Exception as e:
        eprint(f"== {path} (error: {e}) ==")

def main():
    root = os.getcwd()
    eprint(f"CWD: {root}")
    eprint(".")
    tree(root, depth_left=TREE_DEPTH)

    # Expand patterns to files in CWD (unique, sorted)
    matched = []
    for pat in HEAD_PATTERNS:
        matched.extend(glob.glob(pat))
    files = sorted(set(matched), key=str.lower)

    if files:
        eprint("")
        eprint("### File heads ###")
        for p in files:
            head_file(p, HEAD_LINES, HEAD_MAX_BYTES)

    sys.stderr.flush()
    raise SystemExit(CONFIG["EXIT_CODE"])

if __name__ == "__main__":
    main()