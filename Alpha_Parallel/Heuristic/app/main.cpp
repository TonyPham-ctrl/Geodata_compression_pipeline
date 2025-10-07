#include <iostream>
#include <fstream>
#include <vector>
#include <chrono>
#include <string>
#include <stdexcept>

#include "heuristica/algorithm_base.hpp"
#include "heuristica/greedy.hpp"
#include "heuristica/local_search.hpp"
#include "heuristica/tabu_search.hpp"
#include "heuristica/anneal.hpp"

static std::vector<int> load_data(const std::string& filename) {
    std::ifstream in(filename);
    if (!in) throw std::runtime_error("Cannot open data file: " + filename);
    std::vector<int> data;
    int x;
    while (in >> x) data.push_back(x);
    return data;
}

int main(int argc, char* argv[]) {
    if (argc < 2) {
        std::cerr << "Usage: " << argv[0] << " <datafile>\n";
        return 1;
    }
    auto data = load_data(argv[1]);

    std::vector<heuristica::AlgorithmBase*> algos;
    heuristica::Greedy a1; heuristica::LocalSearch a2; heuristica::TabuSearch a3; heuristica::Anneal a4;
    algos = { &a1, &a2, &a3, &a4 };

    for (auto* algo : algos) {
        auto t0 = std::chrono::high_resolution_clock::now();
        double result = algo->run(data);
        auto t1 = std::chrono::high_resolution_clock::now();
        std::chrono::duration<double> dt = t1 - t0;
        std::cout << algo->name() << ", result=" << result << ", time=" << dt.count() << "s\n";
    }
    return 0;
}
