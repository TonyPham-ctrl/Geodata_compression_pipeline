#pragma once
#include "heuristica/algorithm_base.hpp"
namespace heuristica {
class Anneal : public AlgorithmBase {
public:
    std::string name() const override { return "anneal"; }
    double run(const std::vector<int>& data) override;
};
} // namespace heuristica
