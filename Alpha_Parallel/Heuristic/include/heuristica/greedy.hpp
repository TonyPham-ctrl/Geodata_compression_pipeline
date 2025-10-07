#pragma once
#include "heuristica/algorithm_base.hpp"
namespace heuristica {
class Greedy : public AlgorithmBase {
public:
    std::string name() const override { return "greedy"; }
    double run(const std::vector<int>& data) override;
};
} // namespace heuristica
