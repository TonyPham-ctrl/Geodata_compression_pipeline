#include "heuristica/tabu_search.hpp"
#include <numeric>
namespace heuristica {
double TabuSearch::run(const std::vector<int>& data) {
    // TODO: Replace this placeholder with calls into your original implementation.
    // For now, return a simple aggregate to confirm wiring & timing.
    return std::accumulate(data.begin(), data.end(), 0.0);
}
} // namespace heuristica
