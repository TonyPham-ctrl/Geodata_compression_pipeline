
#include <iostream>
#include <vector>
#include <string>
#include <chrono>
#include <cstdlib>

using clock = std::chrono::steady_clock;

int run_cmd(const std::string& cmd) {
#if defined(_WIN32)
    std::string full = cmd;
#else
    std::string full = cmd + " >/dev/null 2>&1";
#endif
    auto t0 = clock::now();
    int rc = std::system(full.c_str());
    auto t1 = clock::now();
    double secs = std::chrono::duration<double>(t1 - t0).count();
    std::cout << cmd << " | time=" << secs << "s | rc=" << rc << "\n";
    return rc;
}

int main(int argc, char** argv) {
    if (argc < 2) {
        std::cerr << "Usage: " << argv[0] << " <model_file>\n";
        return 2;
    }
    std::string model = argv[1];

    std::vector<std::string> bins = {
        "compressor_seq",
        "compressor_parallel",
        "compressor_chatgpt",
        "compressor_chatgpt2",
        "compressor_grok",
        "compressor_grok2"
    };

    int bad = 0;
    for (const auto& b : bins) {
        std::string cmd = "./" + b + " --model " + model + " --quiet --no-progress";
        bad |= (run_cmd(cmd) != 0);
    }
    return bad;
}
