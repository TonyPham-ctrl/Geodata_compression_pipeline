#pragma once
#include "heuristica/algorithm_base.hpp"
namespace heuristica {
class TabuSearch : public AlgorithmBase {
public:
    std::string name() const override { return "tabu_search"; }
    double run(const std::vector<int>& data) override;
};
} // namespace heuristica
