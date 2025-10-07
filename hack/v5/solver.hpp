#pragma once
#include <vector>
#include <cstdint>
#include <algorithm>
#include <chrono>
#include "candidates.hpp"   // <- use Cand defined here

struct SolveParams {
    size_t max_nodes = 200000; // node cap for BnB
    int    max_ms    = 200;    // time cap (milliseconds)
    bool   timebox   = false;  // if true, obey caps strictly
};

// bitset helpers
static inline bool disjoint_bits(const std::vector<uint64_t>& a, const std::vector<uint64_t>& b){
    size_t n=a.size();
    for (size_t i=0;i<n;++i) if (a[i] & b[i]) return false;
    return true;
}
static inline void or_bits_inplace(std::vector<uint64_t>& dst, const std::vector<uint64_t>& src){
    size_t n=dst.size();
    for (size_t i=0;i<n;++i) dst[i] |= src[i];
}
static inline void copy_bits(const std::vector<uint64_t>& src, std::vector<uint64_t>& dst){
    dst = src;
}
static inline void clear_bits(std::vector<uint64_t>& v){ std::fill(v.begin(), v.end(), 0); }

// ---------- Greedy (max-weight independent set on bitsets) ----------
inline std::vector<int> greedy_select(const std::vector<Cand>& cands){
    std::vector<int> order(cands.size());
    for (int i=0;i<(int)cands.size();++i) order[i]=i;
    std::sort(order.begin(), order.end(), [&](int a,int b){
        if (cands[a].weight != cands[b].weight) return cands[a].weight > cands[b].weight;
        int va = (cands[a].x1-cands[a].x0)*(cands[a].y1-cands[a].y0)*(cands[a].z1-cands[a].z0);
        int vb = (cands[b].x1-cands[b].x0)*(cands[b].y1-cands[b].y0)*(cands[b].z1-cands[b].z0);
        return va > vb;
    });
    std::vector<uint64_t> used(cands.empty()?0:cands[0].bits.size(), 0);
    std::vector<int> pick;
    pick.reserve(order.size());
    for (int idx : order){
        if (disjoint_bits(used, cands[idx].bits)){
            or_bits_inplace(used, cands[idx].bits);
            pick.push_back(idx);
        }
    }
    return pick;
}

// ---------- Exact branch-and-bound over bitsets ----------
struct BnBState {
    const std::vector<Cand>* cands=nullptr;
    std::vector<int> order;           // indices sorted by heuristic
    std::vector<int> prefix;          // prefix sums of weights in order
    std::vector<uint64_t> used;       // current coverage
    std::vector<int> cur;             // current solution
    int cur_w=0;
    std::vector<int> best;
    int best_w=0;
    size_t nodes=0;
    SolveParams par;
    std::chrono::steady_clock::time_point t0;
};

static inline bool time_exceeded(const BnBState& st){
    if (!st.par.timebox) return false;
    if (st.nodes >= st.par.max_nodes) return true;
    auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now()-st.t0).count();
    return ms > st.par.max_ms;
}

static void bnb_dfs(BnBState& st, int pos){
    if (time_exceeded(st)) return;
    if (pos==(int)st.order.size()){
        if (st.cur_w > st.best_w){ st.best_w = st.cur_w; st.best = st.cur; }
        return;
    }
    // optimistic upper bound: current + sum of remaining weights
    int remMax = st.prefix.back() - (pos>0 ? st.prefix[pos-1] : 0);
    if (st.cur_w + remMax <= st.best_w) return;

    int idx = st.order[pos];
    const auto& C = (*st.cands)[idx];

    // TRY TAKE
    ++st.nodes;
    if (disjoint_bits(st.used, C.bits)){
        std::vector<uint64_t> snap = st.used;
        or_bits_inplace(st.used, C.bits);
        st.cur.push_back(idx);
        st.cur_w += C.weight;

        bnb_dfs(st, pos+1);

        st.cur_w -= C.weight;
        st.cur.pop_back();
        st.used.swap(snap);
    }

    // TRY SKIP
    ++st.nodes;
    bnb_dfs(st, pos+1);
}

inline std::vector<int> exact_or_timeboxed(const std::vector<Cand>& cands, const SolveParams& par){
    if (cands.empty()) return {};

    // sort order: high weight first, then volume
    std::vector<int> order(cands.size());
    for (int i=0;i<(int)cands.size();++i) order[i]=i;
    std::sort(order.begin(), order.end(), [&](int a,int b){
        if (cands[a].weight != cands[b].weight) return cands[a].weight > cands[b].weight;
        int va = (cands[a].x1-cands[a].x0)*(cands[a].y1-cands[a].y0)*(cands[a].z1-cands[a].z0);
        int vb = (cands[b].x1-cands[b].x0)*(cands[b].y1-cands[b].y0)*(cands[b].z1-cands[b].z0);
        return va > vb;
    });

    // prefix sums for bound
    std::vector<int> pref(order.size());
    int acc=0;
    for (size_t i=0;i<order.size();++i){ acc += cands[order[i]].weight; pref[i]=acc; }

    BnBState st;
    st.cands = &cands;
    st.order = std::move(order);
    st.prefix= std::move(pref);
    st.used.assign(cands[0].bits.size(), 0);
    st.par = par;
    st.t0 = std::chrono::steady_clock::now();

    bnb_dfs(st, 0);

    // If timeboxed and we got nothing (rare), fall back to greedy
    if (st.best.empty() && par.timebox){
        return greedy_select(cands);
    }
    return st.best;
}

// ---------- Apply selection & compute leftover ----------
inline void build_used_mask(const std::vector<Cand>& cands, const std::vector<int>& pick, std::vector<uint64_t>& used){
    if (cands.empty()){ used.clear(); return; }
    used.assign(cands[0].bits.size(), 0);
    for (int id : pick) or_bits_inplace(used, cands[id].bits);
}

inline std::vector<int> greedy_fill_with_mask(const std::vector<Cand>& pool,
                                              const std::vector<uint64_t>& used_mask)
{
    if (pool.empty()) return {};
    std::vector<uint64_t> used = used_mask;
    std::vector<int> order(pool.size());
    for (int i=0;i<(int)pool.size();++i) order[i]=i;
    std::sort(order.begin(), order.end(), [&](int a,int b){
        if (pool[a].weight != pool[b].weight) return pool[a].weight > pool[b].weight;
        int va = (pool[a].x1-pool[a].x0)*(pool[a].y1-pool[a].y0)*(pool[a].z1-pool[a].z0);
        int vb = (pool[b].x1-pool[b].x0)*(pool[b].y1-pool[b].y0)*(pool[b].z1-pool[b].z0);
        return va > vb;
    });
    std::vector<int> pick;
    pick.reserve(order.size());
    for (int idx : order){
        if (disjoint_bits(used, pool[idx].bits)){
            or_bits_inplace(used, pool[idx].bits);
            pick.push_back(idx);
        }
    }
    return pick;
}
