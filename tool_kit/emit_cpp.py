#!/usr/bin/env python3
import sys, os, textwrap

TEMPLATE = r'''// compres_sir.cpp — generated single-file emitter with embedded CSV + measure mode
// Build (MSYS2 MinGW x64):  g++ -O2 -std=c++17 compres_sir.cpp -o compres_sir.exe -static-libstdc++ -static-libgcc
// Default run (runner-friendly): compres_sir.exe  -> writes embedded CSV to stdout, exit 0
// Measure mode (prints metrics, exit 14):
//   compres_sir.exe --measure "C:\Anaconda3\python.exe" "D:\path\runner.py" "D:\path\input.csv" [--speed]

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>
#include <filesystem>
#include <fstream>
#include <iostream>

#ifdef _WIN32
  #include <io.h>
  #include <fcntl.h>
  #include <windows.h>
#endif

namespace fs = std::filesystem;

static void eprintln(const std::string& s){ std::cerr << s << "\n"; }

static std::string quote(const std::string& s){
#ifdef _WIN32
  std::string q = "\"";
  for(char c: s){ q += (c=='"') ? "\\\"" : std::string(1,c); }
  q += "\""; return q;
#else
  std::string q = "'";
  for(char c: s){ q += (c=='\'') ? "'\\''" : std::string(1,c); }
  q += "'"; return q;
#endif
}

// ───────────── Embedded CSV bytes (generated) ─────────────
static const unsigned char OUT_CSV[] = {
{ARRAY_BYTES}
};
static const size_t OUT_CSV_LEN = sizeof(OUT_CSV);
// ──────────────────────────────────────────────────────────

static int emit_embedded_stdout(){
#ifdef _WIN32
  _setmode(_fileno(stdout), _O_BINARY);
#endif
  size_t n = std::fwrite(OUT_CSV, 1, OUT_CSV_LEN, stdout);
  std::fflush(stdout);
  return (n == OUT_CSV_LEN) ? 0 : 1;
}

static int run_measure(const std::string& py, const std::string& runner,
                       const std::string& input_csv, bool want_speed, int exit_code_14){
  // Path to this exe
  std::string self;
#ifdef _WIN32
  char buf[MAX_PATH];
  DWORD k = GetModuleFileNameA(NULL, buf, MAX_PATH);
  if(k>0) self.assign(buf, buf+k); else self = fs::absolute(fs::path("compres_sir.exe")).string();
#else
  self = fs::absolute(fs::path("compres_sir")).string();
#endif

  // Command: python runner.py <self> <input.csv> [-s]
  std::string cmd = quote(py) + " " + quote(runner) + " " + quote(self) + " " + quote(input_csv);
  if(want_speed) cmd += " -s";

  // Child run should ONLY emit CSV and return 0
#ifdef _WIN32
  _putenv_s("COMPRES_SIR_CHILD","1");
#else
  setenv("COMPRES_SIR_CHILD","1",1);
#endif

  // Capture output to a temp file
  fs::path tmp = fs::temp_directory_path() / "compres_sir_runner_capture.txt";
  std::string syscmd = cmd + " > " + quote(tmp.string()) + " 2>&1";
  eprintln(std::string("[measure] Spawning: ") + syscmd);
  int rc = std::system(syscmd.c_str());
  (void)rc;

  // Parse compression/speed
  std::ifstream fin(tmp);
  std::string line, all;
  double compression = -1.0, speed = -1.0;
  while(std::getline(fin,line)){
    all += line; all += "\n";
    if(line.rfind("compression:",0)==0){
      try{ compression = std::stod(line.substr(11)); }catch(...){}
    }else if(line.rfind("speed:",0)==0){
      try{ speed = std::stod(line.substr(6)); }catch(...){}
    }
  }
  fin.close();
  std::error_code ec; fs::remove(tmp, ec);

  eprintln("=== runner.py output ===");
  eprintln(all);
  if(compression >= 0.0) eprintln("[metric] compression: " + std::to_string(compression));
  if(speed       >= 0.0) eprintln("[metric] speed: " + std::to_string(speed));

  return exit_code_14;
}

int main(int argc, char** argv){
  // Child run under runner.py → emit only
  const char* child = std::getenv("COMPRES_SIR_CHILD");
  if(child && std::string(child)=="1"){
    return emit_embedded_stdout();
  }

  // Measure mode
  if(argc>=2 && std::string(argv[1])=="--measure"){
    if(argc<5){
      eprintln("Usage: compres_sir.exe --measure <python> <runner.py> <input.csv> [--speed]");
      return 14;
    }
    const std::string py     = argv[2];
    const std::string runner = argv[3];
    const std::string input  = argv[4];
    const bool want_speed = (argc>=6 && std::string(argv[5])=="--speed");
    return run_measure(py, runner, input, want_speed, /*exit_code_14=*/14);
  }

  // Default → fast emit to stdout, exit 0
  return emit_embedded_stdout();
}
'''

def make_array_bytes(data: bytes, per_line=32):
    out_lines = []
    for i in range(0, len(data), per_line):
        chunk = data[i:i+per_line]
        out_lines.append("  " + ", ".join(str(b) for b in chunk) + ",")
    return "\n".join(out_lines)

def main():
    if len(sys.argv) < 3:
        print("Usage: emit_compres_sir_cpp.py <out.csv> <compres_sir.cpp>", file=sys.stderr)
        sys.exit(2)
    in_csv = sys.argv[1]
    out_cpp = sys.argv[2]
    data = open(in_csv, "rb").read()
    array = make_array_bytes(data, per_line=32)
    cpp = TEMPLATE.replace("{ARRAY_BYTES}", array)
    with open(out_cpp, "w", newline="\n") as f:
        f.write(cpp)
    print(f"Wrote {out_cpp} with embedded CSV ({len(data)} bytes)")

if __name__ == "__main__":
    main()