"""Semi-Markov Phrase Lattice DP decoder."""

import math
from typing import TYPE_CHECKING

from factotum.core.extension import (
    DANGLING_END_WORDS,
    is_class_token,
    is_dangling_phrase,
    remove_accents,
)
from factotum.engine.models import (
    CTX_TIER_GRAPH_EDGE,
    MAX_CANDIDATES_PER_KEY,
    QueryMatch,
    compute_confidence,
)

if TYPE_CHECKING:
    from factotum.engine.query_engine import GraphQueryEngine


def _exact_skeleton_candidates(
    engine: "GraphQueryEngine",
    tok: str,
) -> list[str]:
    if is_class_token(tok) or tok != remove_accents(tok):
        return [tok]
    ua_t = remove_accents(tok)
    raw = engine.unaccented_map.get(tok) or engine.unaccented_map.get(ua_t) or ()
    exact = [w for w in raw if remove_accents(w) == ua_t]
    if tok in engine.real_vocab and tok not in exact:
        exact.insert(0, tok)
    if not exact:
        exact = [tok]
    return exact[:MAX_CANDIDATES_PER_KEY]


def decode_vo_lattice(
    engine: "GraphQueryEngine",
    norm_tokens: list[str],
    *,
    beam_width: int = 32,
    top_k: int = 5,
    avoid_dangling_end: bool = True,
) -> list[QueryMatch]:
    """Decode `norm_tokens` globally via Semi-Markov Phrase Lattice DP."""
    n = len(norm_tokens)
    if n == 0:
        return []

    dict_freq = engine.dict_freq
    indep_freq = engine.indep_freq
    edge_prob = engine.edge_prob
    phrases = engine.phrases
    bound_l_map = engine._bound_left_nbrs
    bound_r_map = engine._bound_right_nbrs

    total_mass = float(max(sum(engine.word_freq.values()), len(engine.real_vocab), 1))
    log_total_mass = math.log(total_mass)
    max_seg_len = min(max(engine.len_to_phrases, default=2), 6)

    seg_penalty = 0.55 * log_total_mass
    broken_penalty = log_total_mass

    ua_tokens = [
        t if is_class_token(t) else remove_accents(t)
        for t in norm_tokens
    ]
    fixed_flags = [
        is_class_token(t) or t != remove_accents(t)
        for t in norm_tokens
    ]
    cols = [_exact_skeleton_candidates(engine, tok) for tok in norm_tokens]

    left_bound_cache: dict[str, bool] = {}

    def _is_majority_left_bound(w: str) -> bool:
        cached = left_bound_cache.get(w)
        if cached is not None:
            return cached
        fw = dict_freq.get(w, 0)
        if fw <= 0:
            left_bound_cache[w] = False
            return False
        nbrs = bound_l_map.get(w)
        if not nbrs:
            left_bound_cache[w] = False
            return False
        sum_b = sum(dict_freq.get(f"{u} {w}", 0) for u in nbrs)
        res = sum_b > fw - sum_b
        left_bound_cache[w] = res
        return res

    def _singleton_emit(w: str) -> float:
        fw = dict_freq.get(w, 0)
        if fw <= 0:
            return math.log(0.1) - log_total_mass - seg_penalty
        base_f = float(max(indep_freq.get(w, 0) or fw, 1))
        sum_l = sum(dict_freq.get(f"{u} {w}", 0) for u in bound_l_map.get(w, ()))
        sum_r = sum(dict_freq.get(f"{w} {v}", 0) for v in bound_r_map.get(w, ()))
        sum_b = sum_l + sum_r
        if sum_b > fw - sum_b:
            rem = max(0.5, float(fw - sum_b))
            base_f = min(base_f, rem * (rem / float(fw)))
        return math.log(max(base_f, 0.1)) - log_total_mass - seg_penalty

    rev_graph = engine.rev_graph
    fwd_graph = engine.fwd_graph
    chopped_cache: dict[str, bool] | None = getattr(engine, "_vo_chopped_cache", None)
    if chopped_cache is None:
        chopped_cache = {}
        setattr(engine, "_vo_chopped_cache", chopped_cache)

    def _is_majority_chopped_phrase(p_str: str, p_words: tuple[str, ...], p_freq: int) -> bool:
        cached = chopped_cache.get(p_str)
        if cached is not None:
            return cached
        w0, w1 = p_words[0], p_words[1]
        f_01 = dict_freq.get(f"{w0} {w1}", 0)
        for u in rev_graph.get(w0, ()):
            if is_class_token(u) or u in DANGLING_END_WORDS:
                continue
            ext_l = dict_freq.get(f"{u} {p_str}", 0)
            if ext_l > p_freq - ext_l and dict_freq.get(f"{u} {w0}", 0) > f_01:
                chopped_cache[p_str] = True
                return True
        w_prev, w_last = p_words[-2], p_words[-1]
        f_last = dict_freq.get(f"{w_prev} {w_last}", 0)
        for v in fwd_graph.get(w_last, ()):
            if is_class_token(v):
                continue
            ext_r = dict_freq.get(f"{p_str} {v}", 0)
            if ext_r > p_freq - ext_r and dict_freq.get(f"{w_last} {v}", 0) > f_last:
                chopped_cache[p_str] = True
                return True
        chopped_cache[p_str] = False
        return False

    def _phrase_emit(p_str: str, p_words: tuple[str, ...], free_f: int) -> float:
        dangling_pen = 0.35 * log_total_mass if is_dangling_phrase(p_str) else 0.0
        return math.log(max(float(free_f), 0.1)) - log_total_mass - seg_penalty - dangling_pen

    def _trans_score(prev_word: str, prev_is_broken_singleton: bool, next_word: str) -> tuple[float, bool]:
        if not prev_word:
            return 0.0, False
        if prev_is_broken_singleton:
            p2 = f"{prev_word} {next_word}"
            f_p2 = dict_freq.get(p2, 0)
            if f_p2 == 0 and _is_majority_left_bound(prev_word):
                return -broken_penalty, True
            if f_p2 > 0 and _is_majority_chopped_phrase(p2, (prev_word, next_word), f_p2):
                return -broken_penalty, True
        p_e = edge_prob(prev_word, next_word)
        if p_e is not None and p_e > 0.0:
            return math.log(p_e), False
        return -broken_penalty, True

    segments_by_end: list[list[tuple[int, tuple[str, ...], float, bool]]] = [[] for _ in range(n + 1)]
    for i in range(n):
        for w in cols[i]:
            segments_by_end[i + 1].append((i, (w,), _singleton_emit(w), True))
        upper_l = min(max_seg_len, n - i)
        for span_l in range(2, upper_l + 1):
            ua_key = " ".join(ua_tokens[i : i + span_l])
            pids = engine.get_ua_pids(ua_key)
            if not pids:
                continue
            has_fix = any(fixed_flags[i : i + span_l])
            for pid in pids:
                p_str, p_words, p_freq = phrases[pid]
                if len(p_words) != span_l:
                    continue
                if has_fix and any(
                    fixed_flags[i + k] and p_words[k] != norm_tokens[i + k]
                    for k in range(span_l)
                ):
                    continue
                free_f = engine.free_phrase_freq(p_str)
                if free_f <= p_freq - free_f:
                    continue
                if _is_majority_chopped_phrase(p_str, p_words, p_freq):
                    continue
                segments_by_end[i + span_l].append(
                    (i, tuple(p_words), _phrase_emit(p_str, p_words, free_f), False)
                )

    dp: list[list[tuple[float, str, bool, tuple[str, ...]]]] = [[] for _ in range(n + 1)]
    dp[0] = [(0.0, "", False, ())]

    for end in range(1, n + 1):
        best_by_state: dict[tuple[str, bool], tuple[float, str, bool, tuple[str, ...]]] = {}
        for start, seg_words, emit_sc, is_single in segments_by_end[end]:
            w_first = seg_words[0]
            w_last = seg_words[-1]
            for prev_sc, prev_w, prev_brk_single, prev_path in dp[start]:
                tr_sc, edge_brk = _trans_score(prev_w, prev_brk_single, w_first)
                bonus_3g = 0.0
                if not edge_brk and prev_w:
                    if len(prev_path) >= 2 and engine.has_kb_3gram(prev_path[-2], prev_w, w_first):
                        bonus_3g += 0.35 * log_total_mass
                    if len(seg_words) >= 2 and engine.has_kb_3gram(prev_w, w_first, seg_words[1]):
                        bonus_3g += 0.35 * log_total_mass
                cur_brk_single = is_single and (edge_brk or start == 0)
                total_sc = prev_sc + emit_sc + tr_sc + bonus_3g
                state_key = (w_last, cur_brk_single)
                old = best_by_state.get(state_key)
                if old is None or total_sc > old[0]:
                    best_by_state[state_key] = (total_sc, w_last, cur_brk_single, prev_path + seg_words)
        dp[end] = sorted(best_by_state.values(), key=lambda x: x[0], reverse=True)[:beam_width]

    final_beam = dp[n]
    if not final_beam:
        return []

    if avoid_dangling_end and n >= 2:
        non_dangling = [item for item in final_beam if not is_dangling_phrase(item[3][-1])]
        if non_dangling:
            dangling = [item for item in final_beam if is_dangling_phrase(item[3][-1])]
            final_beam = non_dangling + dangling

    results: list[QueryMatch] = []
    seen_p: set[str] = set()
    for _sc, _lw, _bs, path_tup in final_beam:
        words = list(path_tup)
        phrase_str = " ".join(words)
        if phrase_str in seen_p:
            continue
        seen_p.add(phrase_str)
        exact_f = dict_freq.get(phrase_str, 0)
        m_log_p = engine.markov_log_prob(words)
        m_prob = engine.markov_prob(words)
        broken = engine.count_broken_edges(words)
        is_connected = exact_f == 0 and broken == 0
        eff_freq = exact_f if exact_f > 0 else (engine.strong_kb_freq if is_connected else 0)
        cand = QueryMatch(
            phrase=phrase_str,
            freq=eff_freq,
            missing_count=0,
            superstring_diff=0 if (exact_f > 0 or is_connected) else -1,
            source_phrase=phrase_str if exact_f > 0 else "",
            missing_words=[],
            context_tier=CTX_TIER_GRAPH_EDGE if is_connected else 0,
            context_span_len=n,
            markov_prob=m_prob,
            markov_log_prob=m_log_p,
        )
        cand.confidence = compute_confidence(cand)
        results.append(cand)
        if len(results) >= top_k:
            break
    return results
