#!/usr/bin/env python3
"""
recon.py — print a directory tree plus either file metrics or code previews.
Edit the CONFIG below, then run:  python3 recon.py
"""

import os, sys, fnmatch, hashlib
from datetime import datetime
from typing import List, Optional, Iterable, Tuple

# ==================== EMBEDDED CONFIG (edit me) ====================
CONFIG = {
    # What to show after the tree: "metrics" or "code"
    "MODE": "metrics",

    # Tree options
    "ROOT": ".",                # directory to start from
    "DEPTH": None,              # None = unlimited; or an int like 2
    "INCLUDE_HIDDEN": True,     # include dotfiles/dirs
    "UNICODE_TREE": False,      # True = (├──, └──); False = ASCII (|--, \--)

    # File selection
    "MATCH": [],                # glob patterns (list). e.g. ["*.py","*.cpp"]
    "ONLY": [],                 # explicit files to include; when non-empty, MATCH is ignored
    "SHOW_TREE": True,          # set False to hide the tree

    # Code preview (MODE="code")
    "HEAD": 40,                 # first N lines to show
    "LINES": None,              # a range "START:END" (1-based, inclusive) or None

    # Safety cap (for reading files)
    "BYTES_LIMIT": 1_048_576,   # 1 MB

    # Exit code (14 helps UIs that only surface stderr on non-zero exit)
    "EXIT_CODE": 14,
}
# ===================================================================

# ==================== Update the config ====================
CONFIG.update({
    "MODE": "metrics",
    "MATCH": ["*"],
})
# ===================================================================

def configure_stderr():
    try:
        if hasattr(sys.stderr, "reconfigure"):
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

def eprint(s=""):
    sys.stderr.write(str(s) + "\n")

def is_probably_binary(prefix: bytes) -> bool:
    if not prefix: return False
    if b"\x00" in prefix: return True
    text_chars = b"\t\r\n\f\b" + bytes(range(32, 127))
    nontext = sum(ch not in text_chars for ch in prefix)
    return nontext / max(1, len(prefix)) > 0.30

def human_bytes(n: int) -> str:
    size = float(n)
    for unit in ("B","KB","MB","GB","TB"):
        if size < 1024.0: return f"{size:.0f} {unit}"
        size /= 1024.0
    return f"{size:.1f} PB"

def list_entries(path: str, include_hidden: bool) -> List[os.DirEntry]:
    try:
        with os.scandir(path) as it:
            ents = [e for e in it if include_hidden or not e.name.startswith(".")]
    except PermissionError:
        eprint(f"{path} [permission denied]")
        return []
    ents.sort(key=lambda d: (not d.is_dir(follow_symlinks=False), d.name.lower()))
    return ents

def print_tree(root: str, depth: Optional[int], unicode_tree: bool, include_hidden: bool):
    BRANCH = "├── " if unicode_tree else "|-- "
    LAST   = "└── " if unicode_tree else "\\-- "
    VERT   = "│   " if unicode_tree else "|   "
    SPACE  = "    "

    def walk(path: str, prefix: str, depth_left: Optional[int]):
        entries = list_entries(path, include_hidden)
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
                walk(entry.path,
                     prefix + (SPACE if is_last else VERT),
                     None if depth_left is None else depth_left - 1)

    eprint(f"CWD: {os.path.abspath(root)}")
    eprint(".")
    walk(root, "", depth)

def iter_files(root: str, depth: Optional[int], include_hidden: bool) -> Iterable[Tuple[str,int]]:
    root = os.path.abspath(root)
    root_depth = root.count(os.sep)
    for dirpath, dirnames, filenames in os.walk(root):
        level = os.path.abspath(dirpath).count(os.sep) - root_depth
        if depth is not None and level > depth:
            dirnames[:] = []
            continue
        if not include_hidden:
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            filenames = [f for f in filenames if not f.startswith(".")]
        for f in filenames:
            yield os.path.join(dirpath, f), level

def match_file(path: str, patterns: List[str]) -> bool:
    """Return True if basename matches any pattern. Empty patterns means 'match nothing'."""
    if not patterns:
        return False  # <-- important: don't default to ["*"] anymore
    name = os.path.basename(path)
    return any(fnmatch.fnmatch(name, pat) for pat in patterns)

def file_metrics(path: str, bytes_limit: int) -> dict:
    st = os.stat(path)
    size = st.st_size
    mtime = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    sha256 = hashlib.sha256()
    is_text = True
    lines = nonblank = None
    with open(path, "rb") as f:
        prefix = f.read(4096)
        is_text = not is_probably_binary(prefix)
        sha256.update(prefix)
        read = len(prefix)
        buf = [prefix] if is_text else None
        while True:
            chunk = f.read(262144)
            if not chunk: break
            sha256.update(chunk)
            read += len(chunk)
            if is_text and read <= bytes_limit:
                buf.append(chunk)
    if is_text:
        data = b"".join(buf)
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = data.decode("latin-1", errors="replace")
        count = 0; nb = 0
        for line in text.splitlines():
            count += 1
            if line.strip(): nb += 1
        lines, nonblank = count, nb
    return {
        "path": path,
        "size": size,
        "human": human_bytes(size),
        "mtime": mtime,
        "is_text": is_text,
        "lines": lines,
        "nonblank": nonblank,
        "sha256": sha256.hexdigest(),
    }

def head_file(path: str, *, head: int, lines_spec: Optional[str], bytes_limit: int):
    sel = None
    if lines_spec:
        try:
            a, b = lines_spec.split(":")
            start = int(a) if a.strip() else 1
            end = int(b) if b.strip() else None
            if end is None or end < start: raise ValueError
            sel = (start, end)
        except Exception:
            eprint(f"== {path} (error: bad LINES spec '{lines_spec}', expected START:END) ==")
            return

    try:
        with open(path, "rb") as f:
            data = f.read(bytes_limit)
        if is_probably_binary(data[:4096]):
            eprint(f"== {path} (binary; first 128 bytes) ==")
            b = data[:128]
            for off in range(0, len(b), 16):
                chunk = b[off:off+16]
                hexpart = " ".join(f"{x:02X}" for x in chunk)
                ascpart = "".join(chr(x) if 32 <= x < 127 else "." for x in chunk)
                eprint(f"{off:04X}  {hexpart:<47}  {ascpart}")
            return
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = data.decode("latin-1", errors="replace")
        lines = text.splitlines()
        if sel:
            start, end = sel
            start = max(1, start)
            end = min(len(lines), end)
            eprint(f"== {path} (lines {start}-{end}) ==")
            for i in range(start, end+1):
                eprint(f"L{i}: {lines[i-1]}")
        else:
            n = min(head, len(lines))
            eprint(f"== {path} (first {n} lines) ==")
            for i in range(1, n+1):
                eprint(f"L{i}: {lines[i-1]}")
    except FileNotFoundError:
        eprint(f"== {path} (not found) ==")
    except PermissionError:
        eprint(f"== {path} (permission denied) ==")
    except Exception as e:
        eprint(f"== {path} (error: {e}) ==")

def main():
    configure_stderr()
    MODE = CONFIG["MODE"]
    ROOT = CONFIG["ROOT"]
    DEPTH = CONFIG["DEPTH"]
    INCLUDE_HIDDEN = CONFIG["INCLUDE_HIDDEN"]
    UNICODE_TREE = CONFIG["UNICODE_TREE"]
    MATCH = CONFIG["MATCH"]
    ONLY = CONFIG["ONLY"]
    HEAD = CONFIG["HEAD"]
    LINES = CONFIG["LINES"]
    BYTES_LIMIT = CONFIG["BYTES_LIMIT"]
    EXIT_CODE = CONFIG["EXIT_CODE"]

    root_abs = os.path.abspath(ROOT)
    if CONFIG.get("SHOW_TREE", True):
        print_tree(root_abs, DEPTH, UNICODE_TREE, INCLUDE_HIDDEN)

    # ---------- selection (ONLY is exclusive) ----------
    selected = set()
    # normalize ONLY entries relative to ROOT if they are not absolute
    for p in ONLY:
        selected.add(os.path.abspath(p if os.path.isabs(p) else os.path.join(root_abs, p)))

    if not selected:  # ONLY empty -> fall back to MATCH
        for path, _lvl in iter_files(root_abs, DEPTH, INCLUDE_HIDDEN):
            if match_file(path, MATCH):
                selected.add(os.path.abspath(path))
    selected = sorted(selected)
    # ---------------------------------------------------

    if MODE == "metrics":
        if selected:
            eprint("\n### Metrics ###")
        for p in selected:
            try:
                m = file_metrics(p, BYTES_LIMIT)
                eprint(f"- {p}")
                eprint(f"  size:    {m['human']} ({m['size']} bytes)")
                eprint(f"  mtime:   {m['mtime']}")
                eprint(f"  text:    {m['is_text']}")
                if m['is_text']:
                    eprint(f"  lines:   {m['lines']}, nonblank: {m['nonblank']}")
                eprint(f"  sha256:  {m['sha256']}")
            except Exception as ex:
                eprint(f"- {p} (metrics error: {ex})")
    else:  # MODE == "code"
        if selected:
            eprint("\n### Code previews ###")
        for p in selected:
            head_file(p, head=HEAD, lines_spec=LINES, bytes_limit=BYTES_LIMIT)

    sys.stderr.flush()
    raise SystemExit(EXIT_CODE)

if __name__ == "__main__":
    main()