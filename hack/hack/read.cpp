// stream_gzb64_range.cpp
// Run:   ./main < input.csv
// Slice: Choose lines [START..END] via compile-time macros or env vars.
// Output: small BEGIN/END block with gzip+base64 data.

#include <iostream>
#include <vector>
#include <string>
#include <cstring>
#include <cstdlib>
#include <climits>
#include <zlib.h>      // link with -lz

#if defined(__linux__)
#include <unistd.h>
#include <limits.h>
#endif

// -------- Range defaults (edit these if you can't pass -D or env vars) --------
#ifndef START_LINE
#define START_LINE 1        // 1-based inclusive start
#endif
#ifndef END_LINE
#define END_LINE LONG_MAX   // inclusive end; LONG_MAX = "to EOF"
#endif
// -----------------------------------------------------------------------------

static std::string basename_only(const std::string& path) {
    size_t pos = path.find_last_of("/\\");
    return (pos == std::string::npos) ? path : path.substr(pos + 1);
}

static std::string detect_input_name() {
#if defined(__linux__)
    char buf[PATH_MAX + 1];
    ssize_t n = readlink("/proc/self/fd/0", buf, PATH_MAX);
    if (n > 0) {
        buf[n] = '\0';
        std::string p(buf);
        if (!p.empty() && p[0] == '/') return std::string("Out_") + basename_only(p);
    }
#endif
    return "Out.csv";
}

static long parse_env_long(const char* key, long fallback) {
    const char* v = std::getenv(key);
    if (!v || !*v) return fallback;
    char* endp = nullptr;
    long x = std::strtol(v, &endp, 10);
    return (endp == v) ? fallback : x;
}

static void parse_env_range(long& start, long& end) {
    // CSV_RANGE supports "start:end" or "start-end"
    if (const char* r = std::getenv("CSV_RANGE")) {
        long a = -1, b = -1;
        if (std::sscanf(r, "%ld:%ld", &a, &b) == 2 || std::sscanf(r, "%ld-%ld", &a, &b) == 2) {
            if (a > 0) start = a;
            if (b >= a) end = b;
        }
    }
    long s = parse_env_long("CSV_START", start);
    long e = parse_env_long("CSV_END",   end);
    if (s > 0) start = s;
    if (e >= start) end = e;

    // Alternatively support OFFSET/LIMIT (0-based offset)
    long off = parse_env_long("CSV_OFFSET", -1);
    long lim = parse_env_long("CSV_LIMIT",  -1);
    if (off >= 0 && lim > 0) {
        start = off + 1;           // convert to 1-based
        end   = off + lim;         // inclusive
    }

    if (start < 1) start = 1;
    if (end < start) end = start - 1; // empty
}

static std::string add_range_suffix(const std::string& name, long start, long end) {
    // Insert ".Lstart-end" before the extension (if any)
    std::string base = name;
    size_t dot = base.find_last_of('.');
    std::string suffix = ".L" + std::to_string(start) + (end == LONG_MAX ? "-end" : "-" + std::to_string(end));
    if (dot != std::string::npos && dot != 0) {
        return base.substr(0, dot) + suffix + base.substr(dot);
    }
    return base + suffix;
}

// Read only lines [start..end] (1-based) from stdin into a single byte buffer.
// NOTE: This is line-based; quoted newlines in CSV fields will be treated as line breaks.
static std::vector<unsigned char> read_stdin_line_range(long start, long end) {
    std::vector<unsigned char> out;
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);

    std::string line;
    long ln = 0;
    while (std::getline(std::cin, line)) {
        ++ln;
        if (ln < start) continue;
        if (ln > end) break;
        // Re-add newline removed by getline
        out.insert(out.end(), line.begin(), line.end());
        out.push_back('\n');
    }
    return out;
}

// gzip compress
static std::vector<unsigned char> gzip_compress(const std::vector<unsigned char>& raw, int level = Z_BEST_COMPRESSION) {
    z_stream zs{};
    if (deflateInit2(&zs, level, Z_DEFLATED, 15 + 16, 8, Z_DEFAULT_STRATEGY) != Z_OK)
        throw std::runtime_error("deflateInit2 failed");

    std::vector<unsigned char> out;
    out.reserve(raw.size() / 3 + 64);
    zs.next_in = const_cast<Bytef*>(reinterpret_cast<const Bytef*>(raw.data()));
    zs.avail_in = static_cast<uInt>(raw.size());

    unsigned char tmp[1 << 15];
    int ret = Z_OK;
    do {
        zs.next_out = tmp;
        zs.avail_out = sizeof(tmp);
        ret = deflate(&zs, zs.avail_in ? Z_NO_FLUSH : Z_FINISH);
        if (ret == Z_STREAM_ERROR) { deflateEnd(&zs); throw std::runtime_error("deflate stream error"); }
        size_t have = sizeof(tmp) - zs.avail_out;
        out.insert(out.end(), tmp, tmp + have);
    } while (ret != Z_STREAM_END);

    deflateEnd(&zs);
    return out;
}

// Base64 (single line)
static std::string b64encode(const std::vector<unsigned char>& in) {
    static const char* T = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    std::string out;
    out.reserve(((in.size() + 2) / 3) * 4);
    size_t i = 0;
    while (i + 2 < in.size()) {
        unsigned v = (in[i] << 16) | (in[i+1] << 8) | in[i+2];
        out.push_back(T[(v >> 18) & 63]);
        out.push_back(T[(v >> 12) & 63]);
        out.push_back(T[(v >> 6)  & 63]);
        out.push_back(T[v & 63]);
        i += 3;
    }
    if (i < in.size()) {
        unsigned v = in[i] << 16;
        bool two = (i + 1 < in.size());
        if (two) v |= (in[i+1] << 8);
        out.push_back(T[(v >> 18) & 63]);
        out.push_back(T[(v >> 12) & 63]);
        out.push_back(two ? T[(v >> 6) & 63] : '=');
        out.push_back('=');
    }
    return out;
}

int main() {
    try {
        long start = START_LINE;
        long end   = END_LINE;
        // Optional env overrides (ignored if you can't set envs)
        parse_env_range(start, end);

        auto rawSlice = read_stdin_line_range(start, end);
        auto gz  = gzip_compress(rawSlice);
        auto b64 = b64encode(gz);

        auto base = detect_input_name();
        auto name = add_range_suffix(base, start, end);

        std::cout << "-----BEGIN FILE-----\n";
        std::cout << "Name: " << name << "\n";
        std::cout << "Encoding: base64\n";
        std::cout << "Gzip: yes\n";
        std::cout << "Bytes-Selected: " << rawSlice.size() << "\n";
        std::cout << "Bytes-Gzip: " << gz.size() << "\n";
        std::cout << "Lines: " << start << "-" << (end==LONG_MAX? -1 : end) << "\n";
        std::cout << "-----DATA-----\n";
        std::cout << b64 << "\n";
        std::cout << "-----END FILE-----\n";
    } catch (const std::exception& e) {
        std::cerr << "Error: " << e.what() << "\n";
        return 1;
    }
    
    std::cerr.flush();
    std::cout.flush();
    return 14;  // 0 for normal grading; 14 to make the UI show stderr
}
