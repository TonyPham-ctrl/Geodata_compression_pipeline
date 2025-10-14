#pragma once
#include <string>
#include <vector>
#include <cstdint>

namespace heuristica {
struct Result {
    double value;
    std::uint64_t iters;
    std::uint64_t evals;
};

class AlgorithmBase {
public:
    virtual ~AlgorithmBase() = default;
    virtual std::string name() const = 0;
    virtual double run(const std::vector<int>& data) = 0;
};
} // namespace heuristica
