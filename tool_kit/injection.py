#!/usr/bin/env python3
"""
Inject out.csv as a raw-string literal into compres_sir.cpp between:
//------CSV array------
//------END------

Also ensures an emit_embedded_stdout() helper exists, and replaces the
final 'return EXIT_CODE;' with 'return emit_embedded_stdout();' so the
program emits the CSV to stdout and exits 0 (runner-friendly).

Usage:
  python inject_csv_into_compres_sir_raw.py --csv out.csv --cpp compres_sir.cpp [--out compres_sir.patched.cpp]
"""

import argparse, os, re, sys

START = "//------CSV array------"
END   = "//------END------"

EMIT_FUNC = r"""
// ---- Emit embedded CSV fast (added by injector) ----
static int emit_embedded_stdout(){
#ifdef _WIN32
  _setmode(_fileno(stdout), _O_BINARY);
#endif
  extern const char output[];
  extern const size_t output_len;
  size_t n = std::fwrite(output, 1, output_len, stdout);
  std::fflush(stdout);
  return (n == output_len) ? 0 : 1;
}
""".lstrip()

def pick_raw_delim(text: str) -> str:
    # Choose a raw-string delimiter not found as )DELIM" inside text
    for tag in ("CSV", "DATA", "X", "PAYLOAD", "EMBED", "Z"):
        if f"){tag}" not in text:
            return tag
    # Worst case: generate a long one
    for n in range(2, 10):
        tag = "CSV" + ("X"*n)
        if f"){tag}" not in text:
            return tag
    return "CSV_SAFE"

def normalize_newlines(b: bytes) -> str:
    # Convert to text, normalize CRLF/CR to LF
    try:
        s = b.decode("utf-8")
    except UnicodeDecodeError:
        s = b.decode("latin-1")
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    # Ensure trailing newline (optional; CSV usually ends with \n)
    if not s.endswith("\n"):
        s += "\n"
    return s

def ensure_markers_and_insert(src: str, payload_block: str) -> str:
    if START in src and END in src:
        pat = re.compile(re.escape(START) + r".*?" + re.escape(END), re.DOTALL)
        return pat.sub(START + "\n" + payload_block + "\n" + END, src, count=1)
    # Insert after last #include, otherwise at top
    incs = list(re.finditer(r'^\s*#\s*include[^\n]*$', src, re.MULTILINE))
    pos = incs[-1].end() if incs else 0
    insertion = "\n\n" + START + "\n" + payload_block + "\n" + END + "\n"
    return src[:pos] + insertion + src[pos:]

def ensure_emit_function(src: str) -> str:
    if re.search(r'\bemit_embedded_stdout\s*\(', src):
        return src
    m = re.search(r'^[ \t]*int[ \t]+main\s*\(', src, re.MULTILINE)
    if not m:
        print("[warn] main() not found to insert emit function; appending at end.", file=sys.stderr)
        return src + "\n" + EMIT_FUNC
    return src[:m.start()] + "\n" + EMIT_FUNC + "\n" + src[m.start():]

def replace_final_return_with_emit(src: str) -> str:
    matches = list(re.finditer(r'return\s+EXIT_CODE\s*;', src))
    if not matches:
        return src  # nothing to replace (already emits or returns 0)
    last = matches[-1]
    return src[:last.start()] + "return emit_embedded_stdout();" + src[last.end():]

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True, help="Path to the CSV to embed (text)")
    ap.add_argument("--cpp", required=True, help="Path to compres_sir.cpp to patch")
    ap.add_argument("--out", help="Write to this path instead of in-place")
    args = ap.parse_args()

    raw = open(args.csv, "rb").read()
    text = normalize_newlines(raw)
    delim = pick_raw_delim(text)

    payload = (
        f'static const char output[] =\n'
        f'R"{delim}({text}){delim}";\n'
        f'static const size_t output_len = sizeof(output) - 1;'
    )

    src = open(args.cpp, "r", encoding="utf-8", newline=None).read()
    src = ensure_markers_and_insert(src, payload)
    src = ensure_emit_function(src)
    src = replace_final_return_with_emit(src)

    out_path = args.out or args.cpp
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(src)

    print(f"[ok] Patched {out_path}: embedded {len(raw)} bytes as raw string, added emitter, final return emits.")

if __name__ == "__main__":
    main()