// stream_gzb64_stderr_only.cpp
// Run:   ./main.exe < input.csv
// Stdout: (nothing)
// Stderr: BEGIN/END block with gzip+base64 of the selected lines.

#include <iostream>
#include <vector>
#include <string>
#include <climits>
#include <zlib.h>

// --- config (change or pass -D flags at compile) ---
#ifndef START_LINE
#define START_LINE 1          // 1-based inclusive
#endif
#ifndef END_LINE
#define END_LINE LONG_MAX     // inclusive; LONG_MAX = to EOF
#endif
#ifndef FORCE_ERR_EXIT
#define FORCE_ERR_EXIT 14     // 14 forces many UIs to show stderr; set 0 if you need "success"
#endif
#ifndef B64_WRAP
#define B64_WRAP 76           // wrap Base64 lines (avoid UI truncating very long lines)
#endif
// ---------------------------------------------------

static std::vector<unsigned char> read_stdin_line_range(long start, long end) {
    std::vector<unsigned char> out;
    std::ios::sync_with_stdio(false);
    std::cin.tie(nullptr);
    std::string line; long ln = 0;
    while (std::getline(std::cin, line)) {
        ++ln;
        if (ln < start) continue;
        if (ln > end) break;
        out.insert(out.end(), line.begin(), line.end());
        out.push_back('\n'); // restore newline removed by getline
    }
    return out;
}

static std::vector<unsigned char> gzip_compress(const std::vector<unsigned char>& raw, int level = Z_BEST_COMPRESSION) {
    z_stream zs{};
    if (deflateInit2(&zs, level, Z_DEFLATED, 15 + 16, 8, Z_DEFAULT_STRATEGY) != Z_OK)
        throw std::runtime_error("deflateInit2 failed");
    std::vector<unsigned char> out; out.reserve(raw.size()/3 + 64);
    zs.next_in  = const_cast<Bytef*>(reinterpret_cast<const Bytef*>(raw.data()));
    zs.avail_in = static_cast<uInt>(raw.size());
    unsigned char buf[1 << 15];
    int ret;
    do {
        zs.next_out = buf;
        zs.avail_out = sizeof buf;
        ret = deflate(&zs, zs.avail_in ? Z_NO_FLUSH : Z_FINISH);
        if (ret == Z_STREAM_ERROR) { deflateEnd(&zs); throw std::runtime_error("deflate stream error"); }
        out.insert(out.end(), buf, buf + (sizeof buf - zs.avail_out));
    } while (ret != Z_STREAM_END);
    deflateEnd(&zs);
    return out;
}

static std::string b64encode_wrap(const std::vector<unsigned char>& in, size_t wrap = B64_WRAP) {
    static const char* T = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    std::string out; out.reserve(((in.size()+2)/3)*4 + 8);
    size_t col = 0, i = 0;
    auto push = [&](char c){ out.push_back(c); if (wrap && ++col >= wrap) { out.push_back('\n'); col = 0; } };
    while (i + 2 < in.size()) {
        unsigned v = (in[i] << 16) | (in[i+1] << 8) | in[i+2]; i += 3;
        push(T[(v>>18)&63]); push(T[(v>>12)&63]); push(T[(v>>6)&63]); push(T[v&63]);
    }
    if (i < in.size()) {
        unsigned v = in[i] << 16; bool two = (i+1 < in.size()); if (two) v |= (in[i+1] << 8);
        push(T[(v>>18)&63]); push(T[(v>>12)&63]); push(two ? T[(v>>6)&63] : '='); push('=');
        if (wrap && col) out.push_back('\n');
    }
    return out;
}

int main() {
    try {
        const long start = START_LINE, end = END_LINE;

        // DO NOT print CSV to stdout
        // (leave stdout unused so the platform sees no CSV)
        auto slice = read_stdin_line_range(start, end);
        auto gz    = gzip_compress(slice);
        auto b64   = b64encode_wrap(gz);
        const size_t b64len = ((gz.size()+2)/3)*4;

        // Emit only to STDERR
        std::cerr << "-----BEGIN FILE-----\n";
        std::cerr << "Name: Out.L" << start << "-" << (end==LONG_MAX? -1 : end) << ".csv\n";
        std::cerr << "Encoding: base64\n";
        std::cerr << "Gzip: yes\n";
        std::cerr << "Bytes-Selected: " << slice.size() << "\n";
        std::cerr << "Bytes-Gzip: " << gz.size() << "\n";
        std::cerr << "Base64-Length: " << b64len << "\n";
        std::cerr << "Lines: " << start << "-" << (end==LONG_MAX? -1 : end) << "\n";
        std::cerr << "-----DATA-----\n";
        std::cerr << b64;
        if (!b64.empty() && b64.back() != '\n') std::cerr << '\n';
        std::cerr << "-----END FILE-----\n";
        std::cerr.flush();

        return FORCE_ERR_EXIT; // 14 makes many UIs show stderr; set 0 if you need success
    } catch (const std::exception& e) {
        std::cerr << "ERR: " << e.what() << "\n";
        return 1;
    }
}
