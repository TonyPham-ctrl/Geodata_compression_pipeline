#pragma once
#include "heuristica/algorithm_base.hpp"
namespace heuristica {
class LocalSearch : public AlgorithmBase {
public:
    std::string name() const override { return "local_search"; }
    double run(const std::vector<int>& data) override;
};
} // namespace heuristica
