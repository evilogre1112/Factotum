"""Easy-First (island-driven) decoder for mixed/hard-token clauses."""

import math
from typing import TYPE_CHECKING

from factotum.core.extension import (
    DANGLING_END_WORDS,
    is_class_token,
    is_dangling_phrase,
    is_single_consonant_bullet,
    is_valid_vietnamese_syllable,
    remove_accents,
)
from factotum.engine.context import is_normalized_anchor, query_with_context
from factotum.engine.kb_search import direct_kb_search
from factotum.engine.models import (
    CTX_TIER_GRAPH_EDGE,
    MAX_CANDIDATES_PER_KEY,
    MAX_CONTEXT_WINDOW,
    QueryMatch,
    build_edit_spans,
    compute_confidence,
    finalize_matches,
)
from factotum.engine.reviewer_repairs import _has_graph_edge, _repair_broken_markov_bridge
from factotum.engine.spell import try_graph_spell_correction
from factotum.engine.vo_lattice import decode_vo_lattice

if TYPE_CHECKING:
    from factotum.engine.query_engine import GraphQueryEngine


def is_hard_token(engine: "GraphQueryEngine", tok: str, is_anc: bool) -> bool:
    if is_anc or is_class_token(tok):
        return False
    ua = remove_accents(tok)
    if tok != ua:
        return True
    if is_single_consonant_bullet(tok) or not is_valid_vietnamese_syllable(tok):
        return True
    return tok not in engine.unaccented_map and ua not in engine.unaccented_map


def is_multi_char_hard_token(engine: "GraphQueryEngine", tok: str, is_anc: bool) -> bool:
    return not is_single_consonant_bullet(tok) and is_hard_token(engine, tok, is_anc)


def _is_headless_or_dangling_island(
    engine: "GraphQueryEngine",
    p_str: str,
    p_words: tuple[str, ...],
    p_freq: int,
    prev_raw_tok: str = "",
) -> bool:
    """Return True if `p_str` ends with a dangling word or is majority-absorbed into a parent phrase."""
    if is_dangling_phrase(p_str):
        return True
    if len(p_words) < 2:
        return False
    w0, w1 = p_words[0], p_words[1]
    df = engine.dict_freq
    f_01 = df.get(f"{w0} {w1}", 0)
    ua_prev = remove_accents(prev_raw_tok) if prev_raw_tok else ""
    for u in engine.rev_graph.get(w0, ()):
        if is_class_token(u):
            continue
        ext_f = df.get(f"{u} {p_str}", 0)
        if ext_f > p_freq - ext_f:
            if u not in DANGLING_END_WORDS and df.get(f"{u} {w0}", 0) > f_01:
                return True
            if ua_prev and remove_accents(u) == ua_prev:
                return True
    w_prev, w_last = p_words[-2], p_words[-1]
    f_last = df.get(f"{w_prev} {w_last}", 0)
    for v in engine.fwd_graph.get(w_last, ()):
        if is_class_token(v):
            continue
        ext_r = df.get(f"{p_str} {v}", 0)
        if ext_r > p_freq - ext_r and df.get(f"{w_last} {v}", 0) > f_last:
            return True
    return False


def _match_certain_kb_span(
    engine: "GraphQueryEngine",
    sub_tokens: list[str],
    sub_anc: list[bool],
    *,
    borders_non_acronym_hard: bool,
    prev_raw_tok: str = "",
) -> tuple[list[str], int] | None:
    """Match `sub_tokens` to a unique unambiguous KB phrase (`f1 >= strong_kb_freq`)."""
    span_len = len(sub_tokens)
    if borders_non_acronym_hard and not any(sub_anc):
        return None
    if all(sub_anc):
        anc_freq = min((engine.word_freq.get(t, 1) for t in sub_tokens), default=1)
        return (list(sub_tokens), anc_freq)

    ua_key = " ".join(remove_accents(t) if not is_class_token(t) else t for t in sub_tokens)
    pids = engine.get_ua_pids(ua_key)
    if not pids:
        return None

    has_fixed = any(sub_anc[k] or sub_tokens[k] != remove_accents(sub_tokens[k]) for k in range(span_len))
    phrases = engine.phrases
    strong_f = engine.strong_kb_freq
    f1 = 0
    has_competitor = False
    best_words: tuple[str, ...] | None = None

    for pid in pids:
        p_str, p_words, p_freq = phrases[pid]
        if len(p_words) != span_len or p_freq < strong_f:
            continue
        if has_fixed:
            if any(
                (sub_anc[k] or sub_tokens[k] != remove_accents(sub_tokens[k])) and p_words[k] != sub_tokens[k]
                for k in range(span_len)
            ):
                continue
        else:
            if engine.free_phrase_freq(p_str) == 0 or _is_headless_or_dangling_island(
                engine, p_str, p_words, p_freq, prev_raw_tok=prev_raw_tok
            ):
                if best_words is None:
                    return None
                continue
        if best_words is None:
            best_words = p_words
            f1 = p_freq
        else:
            has_competitor = True
            break

    if best_words is None or has_competitor or f1 < strong_f:
        return None
    return (list(best_words), f1)


def _token_candidates(
    engine: "GraphQueryEngine",
    tok: str,
    is_anc: bool,
) -> tuple[bool, list[str]]:
    """Trả về `(is_fixed, danh_sách_ứng_viên)` cho một token trong đoạn."""
    if is_anc or is_class_token(tok) or tok != remove_accents(tok):
        return True, [tok]
    return False, list(engine.unaccented_map.get(tok) or [tok])


def _breaks_boundary_compound(
    engine: "GraphQueryEngine",
    norm_tokens: list[str],
    anc_flags: list[bool],
    seg_st: int,
    seg_ed: int,
    abs_i: int,
    abs_j: int,
    m_words: list[str],
) -> bool:
    """
    Kiểm tra việc khóa đảo `m_words` trên `[abs_i:abs_j]` có cô lập token biên (không tồn tại cạnh đồ thị)
    đồng thời phá vỡ cụm KB 2 từ mạnh nối liên tiếp thành 3-gram KB với phần tử kế tiếp bên trong đảo hay không.
    """
    if len(m_words) < 2:
        return False
    fwd_g = engine.fwd_graph
    phrases = engine.phrases
    strong_f = engine.strong_kb_freq

    if abs_i > seg_st and not (
        anc_flags[abs_i] or norm_tokens[abs_i] != remove_accents(norm_tokens[abs_i])
    ):
        prev_tok = norm_tokens[abs_i - 1]
        prev_fixed, prev_cands = _token_candidates(engine, prev_tok, anc_flags[abs_i - 1])
        if not any(_has_graph_edge(fwd_g, u, m_words[0]) for u in prev_cands):
            ua_pair = f"{remove_accents(prev_tok)} {remove_accents(norm_tokens[abs_i])}"
            for pid in engine.get_ua_pids(ua_pair) or ():
                _, p_words, p_freq = phrases[pid]
                if (
                    len(p_words) == 2
                    and p_freq >= strong_f
                    and p_words[1] != m_words[0]
                    and (not prev_fixed or p_words[0] == prev_tok)
                    and engine.has_kb_3gram(p_words[0], p_words[1], m_words[1])
                ):
                    return True

    if abs_j < seg_ed and not (
        anc_flags[abs_j - 1] or norm_tokens[abs_j - 1] != remove_accents(norm_tokens[abs_j - 1])
    ):
        next_tok = norm_tokens[abs_j]
        next_fixed, next_cands = _token_candidates(engine, next_tok, anc_flags[abs_j])
        if not any(_has_graph_edge(fwd_g, m_words[-1], w) for w in next_cands):
            ua_pair = f"{remove_accents(norm_tokens[abs_j - 1])} {remove_accents(next_tok)}"
            for pid in engine.get_ua_pids(ua_pair) or ():
                _, p_words, p_freq = phrases[pid]
                if (
                    len(p_words) == 2
                    and p_freq >= strong_f
                    and p_words[0] != m_words[-1]
                    and (not next_fixed or p_words[1] == next_tok)
                    and engine.has_kb_3gram(m_words[-2], p_words[0], p_words[1])
                ):
                    return True

    return False


def find_certain_islands(
    engine: "GraphQueryEngine",
    norm_tokens: list[str],
    sentence_has_accent: bool,
) -> tuple[list[str | None], list[bool], list[bool]]:
    """
    Chặng 1 (Easy-First): Quy hoạch động tìm tập đảo chắc chắn không giao nhau trên toàn câu
    tối đại hóa `(tổng token phủ, tổng bình phương độ dài đảo, tổng tần suất)`.
    """
    n = len(norm_tokens)
    anc_flags = [
        is_normalized_anchor(
            engine,
            norm_tokens[i],
            sentence_has_accent=sentence_has_accent,
            prev_tok=norm_tokens[i - 1] if i > 0 else "",
            next_tok=norm_tokens[i + 1] if i + 1 < n else "",
        )
        for i in range(n)
    ]
    hard_flags = [is_hard_token(engine, norm_tokens[i], anc_flags[i]) for i in range(n)]
    non_acr_hard = [
        is_multi_char_hard_token(engine, norm_tokens[i], anc_flags[i])
        and not engine.get_acronym_pids(remove_accents(norm_tokens[i]))
        for i in range(n)
    ]

    locked: list[str | None] = [norm_tokens[i] if anc_flags[i] else None for i in range(n)]
    max_span = max(engine.len_to_phrases, default=0)
    min_phrase_len = min((k for k in engine.len_to_phrases if k > 1), default=0)
    if max_span == 0 or min_phrase_len == 0:
        return locked, anc_flags, hard_flags

    pos = 0
    while pos < n:
        if hard_flags[pos]:
            pos += 1
            continue
        seg_st = pos
        while pos < n and not hard_flags[pos]:
            pos += 1
        seg_ed = pos
        seg_len = seg_ed - seg_st
        if seg_len < min_phrase_len:
            continue

        # dp_score[k] = (covered_tokens, sum_of_span_len_squared, sum_freq)
        dp_score: list[tuple[int, int, int]] = [(0, 0, 0)] * (seg_len + 1)
        dp_step: list[tuple[int, list[str] | None]] = [(1, None)] * seg_len

        for rel_i in range(seg_len - 1, -1, -1):
            abs_i = seg_st + rel_i
            nxt_s = dp_score[rel_i + 1]
            if anc_flags[abs_i]:
                w_f = engine.word_freq.get(norm_tokens[abs_i], 1)
                best_sc = (1 + nxt_s[0], 1 + nxt_s[1], w_f + nxt_s[2])
                best_choice: tuple[int, list[str] | None] = (1, [norm_tokens[abs_i]])
            else:
                best_sc = nxt_s
                best_choice = (1, None)

            upper_l = min(max_span, seg_len - rel_i)
            for span_l in range(upper_l, min_phrase_len - 1, -1):
                abs_j = abs_i + span_l
                borders_typo = (
                    span_l == min_phrase_len
                    and (
                        (abs_i == seg_st and seg_st > 0 and non_acr_hard[seg_st - 1])
                        or (abs_j == seg_ed and seg_ed < n and non_acr_hard[seg_ed])
                    )
                )
                matched = _match_certain_kb_span(
                    engine,
                    norm_tokens[abs_i:abs_j],
                    anc_flags[abs_i:abs_j],
                    borders_non_acronym_hard=borders_typo,
                    prev_raw_tok=norm_tokens[abs_i - 1] if abs_i > seg_st else "",
                )
                if matched is None:
                    continue
                m_words, m_freq = matched
                if _breaks_boundary_compound(
                    engine, norm_tokens, anc_flags, seg_st, seg_ed, abs_i, abs_j, m_words
                ):
                    continue
                tail_s = dp_score[rel_i + span_l]
                cand_sc = (
                    span_l + tail_s[0],
                    span_l * span_l + tail_s[1],
                    m_freq + tail_s[2],
                )
                if cand_sc > best_sc:
                    best_sc = cand_sc
                    best_choice = (span_l, m_words)

            dp_score[rel_i] = best_sc
            dp_step[rel_i] = best_choice

        cur_rel = 0
        while cur_rel < seg_len:
            step_l, words_l = dp_step[cur_rel]
            if words_l is not None:
                for k, w in enumerate(words_l):
                    locked[seg_st + cur_rel + k] = w
            cur_rel += step_l

    return locked, anc_flags, hard_flags


def _collect_left_locked(locked: list[str | None], g_st: int, limit: int) -> list[str]:
    buf: list[str] = []
    idx = g_st - 1
    while idx >= 0 and locked[idx] is not None and len(buf) < limit:
        buf.append(locked[idx])  # type: ignore[arg-type]
        idx -= 1
    buf.reverse()
    return buf


def _collect_right_locked(locked: list[str | None], g_ed: int, limit: int) -> list[str]:
    buf: list[str] = []
    n = len(locked)
    idx = g_ed
    while idx < n and locked[idx] is not None and len(buf) < limit:
        buf.append(locked[idx])  # type: ignore[arg-type]
        idx += 1
    return buf


def _solve_syllable_gap_bilateral(
    engine: "GraphQueryEngine",
    gap_tokens: list[str],
    left_ctx: list[str],
    right_ctx: list[str],
    max_diff_k: int,
) -> list[str]:
    """
    Chặng 2: Giải khoảng âm tiết đầy đủ `gap_tokens` bằng bằng chứng hai đầu (Left Island + Right Island):
    1. Thử khớp trực tiếp cụm KB nối xuyên biên trái/phải.
    2. Quy hoạch động Viterbi hai phía tối đại hóa bộ ba từ điển thuần túy:
       `(số cạnh đồ thị liên thông, số cụm 3-gram KB xác thực, tổng log-xác suất Markov)`.
    3. Nếu còn cạnh đứt, gọi sửa cầu cục bộ của Reviewer.
    """
    m = len(gap_tokens)
    ua_map = engine.unaccented_map
    dict_freq = engine.dict_freq
    fwd_g = engine.fwd_graph
    max_kb_l = max(engine.len_to_phrases, default=0)

    cols: list[list[str]] = []
    for t in gap_tokens:
        if is_class_token(t) or t != remove_accents(t):
            cols.append([t])
        else:
            ua_t = remove_accents(t)
            raw_cands = ua_map.get(t) or ua_map.get(ua_t) or [t]
            exact_cands = [w for w in raw_cands if remove_accents(w) == ua_t]
            cands = list((exact_cands or raw_cands)[:MAX_CANDIDATES_PER_KEY])
            if t in engine.real_vocab and t not in cands:
                cands.insert(0, t)
            cols.append(cands)

    l1 = left_ctx[-1] if left_ctx else ""
    l2 = left_ctx[-2] if len(left_ctx) > 1 else ""
    r1 = right_ctx[0] if right_ctx else ""
    r2 = right_ctx[1] if len(right_ctx) > 1 else ""

    if m < max_kb_l and (left_ctx or right_ctx):
        best_kb_words: list[str] | None = None
        best_kb_key: tuple[int, int, int, int, int, int, float] | None = None
        probes: list[tuple[list[str], list[str], int]] = []
        if left_ctx and right_ctx:
            for lw in range(len(left_ctx), 0, -1):
                for rw in range(len(right_ctx), 0, -1):
                    if lw + m + rw <= max_kb_l:
                        probes.append((left_ctx[-lw:], right_ctx[:rw], 2))
        if left_ctx:
            for lw in range(len(left_ctx), 0, -1):
                if lw + m <= max_kb_l:
                    probes.append((left_ctx[-lw:], [], 1))
        if right_ctx:
            for rw in range(len(right_ctx), 0, -1):
                if m + rw <= max_kb_l:
                    probes.append(([], right_ctx[:rw], 1))

        for l_part, r_part, sides in probes:
            if best_kb_key is not None and sides < best_kb_key[0]:
                break
            p_cols = [[w] for w in l_part] + cols + [[w] for w in r_part]
            kb_ms = direct_kb_search(engine, p_cols, allow_missing=False, max_diff_k=max_diff_k)
            if not kb_ms:
                continue
            lp_len = len(l_part)
            for km in kb_ms:
                kw = km.phrase.split()
                mid_w = kw[lp_len : lp_len + m]
                if len(mid_w) != m:
                    continue
                l_ok = (not l1) or _has_graph_edge(fwd_g, l1, mid_w[0])
                r_ok = (not r1) or _has_graph_edge(fwd_g, mid_w[-1], r1)
                both_conn = 1 if (l_ok and r_ok) else 0
                unchopped = 0 if km.is_chopped else 1
                log_p = engine.markov_log_prob(
                    ([l1] if l1 else []) + mid_w + ([r1] if r1 else [])
                )
                key = (
                    sides if both_conn else 0,
                    both_conn,
                    len(kw),
                    unchopped,
                    -km.superstring_diff,
                    km.freq,
                    log_p,
                )
                if best_kb_key is None or key > best_kb_key:
                    best_kb_key = key
                    best_kb_words = mid_w
        if (
            best_kb_words is not None
            and best_kb_key is not None
            and (best_kb_key[1] == 1 or (best_kb_key[3] == 1 and best_kb_key[2] >= m + 2))
        ):
            return best_kb_words

    has_3g = engine.has_kb_3gram
    edge_prob = engine.edge_prob
    indep_freq = engine.indep_freq
    bound_l_map = engine._bound_left_nbrs
    bound_r_map = engine._bound_right_nbrs
    total_mass = float(max(sum(engine.word_freq.values()), len(engine.real_vocab), 1))

    def _is_majority_left_bound(w: str) -> bool:
        fw = dict_freq.get(w, 0)
        if fw <= 0:
            return False
        sum_b = sum(dict_freq.get(f"{u} {w}", 0) for u in bound_l_map.get(w, ()))
        return sum_b > fw - sum_b

    def _is_majority_right_bound(w: str) -> bool:
        fw = dict_freq.get(w, 0)
        if fw <= 0:
            return False
        sum_b = sum(dict_freq.get(f"{w} {v}", 0) for v in bound_r_map.get(w, ()))
        return sum_b > fw - sum_b

    def _prior_log(w: str, *, is_disconnected_bridge: bool = False) -> float:
        fw = dict_freq.get(w, 0)
        if fw <= 0:
            return math.log(0.1 / total_mass)
        base_f = float(max(indep_freq.get(w, 0) or fw, 1))
        if (
            is_disconnected_bridge
            and bound_l_map.get(w)
            and bound_r_map.get(w)
            and (_is_majority_left_bound(w) or _is_majority_right_bound(w))
        ):
            sum_b = sum(dict_freq.get(f"{u} {w}", 0) for u in bound_l_map.get(w, ())) + sum(
                dict_freq.get(f"{w} {v}", 0) for v in bound_r_map.get(w, ())
            )
            rem = max(1.0, float(fw - sum_b))
            base_f = min(base_f, max(1.0, rem * (rem / float(fw))))
        return math.log(max(base_f, 0.5) / total_mass)

    def _edge_step(u: str, v: str, *, u_has_left: bool = True) -> tuple[int, float]:
        if not u_has_left and _is_majority_left_bound(u) and dict_freq.get(f"{u} {v}", 0) == 0:
            return (0, _prior_log(v) - math.log(total_mass))
        p = edge_prob(u, v)
        if p is not None and p > 0.0:
            return (1, math.log(p))
        return (0, _prior_log(v) - math.log(total_mass))

    def _is_kb_2gram(u: str, v: str) -> int:
        p2 = f"{u} {v}"
        return 1 if (dict_freq.get(p2, 0) > 0 and not is_dangling_phrase(p2) and engine.free_phrase_freq(p2) > 0) else 0

    # DP state: word -> ((connected_edges, kb_3gram_hits, kb_2gram_hits, log_prob), path_words)
    dp: dict[str, tuple[tuple[int, int, int, float], list[str]]] = {}
    for w0 in cols[0]:
        conn = 0
        hits3 = 0
        kb2 = 0
        if l1:
            c_l, lp_l = _edge_step(l1, w0, u_has_left=True)
            conn += c_l
            lp = lp_l
            if c_l:
                kb2 += _is_kb_2gram(l1, w0)
            if l2 and c_l and _has_graph_edge(fwd_g, l2, l1) and has_3g(l2, l1, w0):
                hits3 += 1
        else:
            c_l = 0
            lp = _prior_log(w0)
        if m == 1 and r1:
            c_r, lp_r = _edge_step(w0, r1, u_has_left=(c_l > 0 or not l1))
            conn += c_r
            lp += lp_r
            if c_r:
                kb2 += _is_kb_2gram(w0, r1)
            if l1 and c_l == 0 and c_r == 0:
                lp = _prior_log(w0, is_disconnected_bridge=True) - 2.0 * math.log(total_mass)
            if l1 and c_l and c_r and has_3g(l1, w0, r1):
                hits3 += 1
            if r2 and c_r and _has_graph_edge(fwd_g, r1, r2) and has_3g(w0, r1, r2):
                hits3 += 1
        dp[w0] = ((conn, hits3, kb2, lp), [w0])

    for step in range(1, m):
        prev_items = list(dp.items())
        next_dp: dict[str, tuple[tuple[int, int, int, float], list[str]]] = {}
        is_last = step == m - 1
        for v in cols[step]:
            best_key: tuple[int, int, int, float] | None = None
            best_path: list[str] = []
            for u, ((p_conn, p_h3, p_kb2, p_lp), p_seq) in prev_items:
                c_uv, lp_uv = _edge_step(u, v, u_has_left=(p_conn > 0 or len(p_seq) == 1 and not l1))
                conn = p_conn + c_uv
                h3 = 0 if (step == 1 and not c_uv) else p_h3
                kb2 = p_kb2 + (_is_kb_2gram(u, v) if c_uv else 0)
                lp = p_lp + lp_uv
                prev2 = p_seq[-2] if len(p_seq) > 1 else l1
                if prev2 and c_uv and _has_graph_edge(fwd_g, prev2, u) and has_3g(prev2, u, v):
                    h3 += 1
                if is_last and r1:
                    c_vr, lp_vr = _edge_step(v, r1)
                    conn += c_vr
                    lp += lp_vr
                    if c_vr:
                        kb2 += _is_kb_2gram(v, r1)
                    if c_uv and c_vr and has_3g(u, v, r1):
                        h3 += 1
                    if r2 and (c_vr or not c_uv) and _has_graph_edge(fwd_g, r1, r2) and has_3g(v, r1, r2):
                        h3 += 1
                cur_key = (conn, h3, kb2, lp)
                if best_key is None or cur_key > best_key:
                    best_key = cur_key
                    best_path = p_seq + [v]
            if best_key is not None:
                next_dp[v] = (best_key, best_path)
        dp = next_dp

    best_words = max(dp.values(), key=lambda x: x[0])[1] if dp else list(gap_tokens)

    l_win = left_ctx[-MAX_CONTEXT_WINDOW:]
    r_win = right_ctx[:MAX_CONTEXT_WINDOW]
    win_words = l_win + best_words + r_win
    if len(win_words) > 1 and any(
        not _has_graph_edge(fwd_g, win_words[k], win_words[k + 1]) for k in range(len(win_words) - 1)
    ):
        orig_win = l_win + list(gap_tokens) + r_win
        edits_win = build_edit_spans(orig_win, win_words, include_unaccented_unchanged=True)
        tmp_m = QueryMatch(
            phrase=" ".join(win_words),
            freq=0,
            missing_count=0,
            superstring_diff=-1,
            source_phrase="",
            missing_words=[],
            markov_prob=engine.markov_prob(win_words),
            markov_log_prob=engine.markov_log_prob(win_words),
            edits=edits_win,
        )
        rep_m = _repair_broken_markov_bridge(engine, tmp_m, orig_win, allow_kb_upgrade=True)
        rep_w = rep_m.phrase.split()
        expected_len = len(l_win) + m + len(r_win)
        if len(rep_w) == expected_len:
            best_words = rep_w[len(l_win) : len(l_win) + m]

    return best_words


def try_easy_first_decode(
    engine: "GraphQueryEngine",
    norm_tokens: list[str],
    top_k: int,
    allow_missing: bool,
    max_diff_k: int,
    sentence_has_accent: bool,
) -> list[QueryMatch] | None:
    """
    Thực thi giải mã Easy-First 3 chặng trên `norm_tokens` hoàn toàn dựa trên bất biến cấu trúc.
    """
    n = len(norm_tokens)
    min_phrase_len = min((k for k in engine.len_to_phrases if k > 1), default=0)
    if min_phrase_len == 0 or n <= min_phrase_len:
        return None

    if not sentence_has_accent:
        pre_anc = [
            is_normalized_anchor(
                engine,
                norm_tokens[i],
                sentence_has_accent=False,
                prev_tok=norm_tokens[i - 1] if i > 0 else "",
                next_tok=norm_tokens[i + 1] if i + 1 < n else "",
            )
            for i in range(n)
        ]
        if not any(is_multi_char_hard_token(engine, norm_tokens[i], pre_anc[i]) for i in range(n)):
            vo_res = decode_vo_lattice(engine, norm_tokens, top_k=top_k)
            if vo_res:
                return vo_res

    locked, anc_flags, hard_flags = find_certain_islands(engine, norm_tokens, sentence_has_accent)
    orig_anc_cnt = sum(1 for f in anc_flags if f)
    locked_cnt = sum(1 for w in locked if w is not None)
    new_islands_locked = locked_cnt - orig_anc_cnt

    if orig_anc_cnt > 0 and new_islands_locked == 0:
        return None

    max_kb_l = max(engine.len_to_phrases, default=0)
    if locked_cnt == 0:
        if n <= max_kb_l:
            return None
        committed: list[str] = []
        pos = 0
        while pos < n:
            if hard_flags[pos]:
                committed.append(norm_tokens[pos])
                pos += 1
                continue
            ed = pos
            while ed < n and not hard_flags[ed] and (ed - pos) < max_kb_l:
                ed += 1
            l_ctx = committed[-MAX_CONTEXT_WINDOW:]
            committed.extend(_solve_syllable_gap_bilateral(engine, norm_tokens[pos:ed], l_ctx, [], max_diff_k))
            pos = ed
        if not any(hard_flags):
            phrase_str = " ".join(committed)
            m_log_p = engine.markov_log_prob(committed)
            m_prob = engine.markov_prob(committed)
            cand = QueryMatch(
                phrase=phrase_str,
                freq=engine.dict_freq.get(phrase_str, 0),
                missing_count=0,
                superstring_diff=-1,
                source_phrase="",
                missing_words=[],
                markov_prob=m_prob,
                markov_log_prob=m_log_p,
            )
            cand.confidence = compute_confidence(cand)
            return [cand]
        for idx in range(n):
            if not hard_flags[idx]:
                locked[idx] = committed[idx]
        locked_cnt = sum(1 for w in locked if w is not None)

    multi_hard = [
        is_multi_char_hard_token(engine, norm_tokens[i], anc_flags[i])
        for i in range(n)
    ]
    stage2_hard = [
        hard_flags[i]
        and (
            multi_hard[i]
            or norm_tokens[i] not in engine.unaccented_map
            or (i > 0 and multi_hard[i - 1])
            or (i + 1 < n and multi_hard[i + 1])
        )
        for i in range(n)
    ]
    non_acr_oov = [
        multi_hard[i]
        and not is_valid_vietnamese_syllable(norm_tokens[i])
        and not engine.get_acronym_pids(remove_accents(norm_tokens[i]))
        for i in range(n)
    ]

    syll_gaps: list[tuple[int, int]] = []
    i = 0
    while i < n:
        if locked[i] is not None or stage2_hard[i]:
            i += 1
            continue
        st = i
        while i < n and locked[i] is None and not stage2_hard[i]:
            i += 1
        ed = i
        if st < ed and st > 0 and non_acr_oov[st - 1]:
            st += 1
        if st < ed and ed < n and non_acr_oov[ed]:
            ed -= 1
        if st < ed:
            syll_gaps.append((st, ed))

    while syll_gaps:
        best_idx = 0
        best_prio: tuple[int, int, int] | None = None
        for idx, (g_st, g_ed) in enumerate(syll_gaps):
            l_ok = 1 if (g_st > 0 and locked[g_st - 1] is not None) else 0
            r_ok = 1 if (g_ed < n and locked[g_ed] is not None) else 0
            prio = (-(l_ok + r_ok), g_ed - g_st, g_st)
            if best_prio is None or prio < best_prio:
                best_prio = prio
                best_idx = idx
        g_st, g_ed = syll_gaps.pop(best_idx)
        l_ctx = _collect_left_locked(locked, g_st, limit=MAX_CONTEXT_WINDOW)
        r_ctx = _collect_right_locked(locked, g_ed, limit=MAX_CONTEXT_WINDOW)
        solved = _solve_syllable_gap_bilateral(engine, norm_tokens[g_st:g_ed], l_ctx, r_ctx, max_diff_k)
        for k, w in enumerate(solved):
            locked[g_st + k] = w

    if all(w is not None for w in locked):
        final_words = [w for w in locked if w is not None]
        phrase_str = " ".join(final_words)
        exact_f = engine.dict_freq.get(phrase_str, 0)
        m_log_p = engine.markov_log_prob(final_words)
        m_prob = engine.markov_prob(final_words)
        is_connected_islands = (
            exact_f == 0
            and new_islands_locked > 0
            and engine.count_broken_edges(final_words) == 0
        )
        eff_freq = (
            exact_f
            if exact_f > 0
            else (engine.strong_kb_freq if is_connected_islands else 0)
        )
        cand = QueryMatch(
            phrase=phrase_str,
            freq=eff_freq,
            missing_count=0,
            superstring_diff=0 if (exact_f > 0 or is_connected_islands) else -1,
            source_phrase=phrase_str if exact_f > 0 else "",
            missing_words=[],
            context_tier=CTX_TIER_GRAPH_EDGE if is_connected_islands else 0,
            context_span_len=locked_cnt,
            markov_prob=m_prob,
            markov_log_prob=m_log_p,
        )
        cand.confidence = compute_confidence(cand)
        return [cand]

    seeded_tokens = [locked[k] if locked[k] is not None else norm_tokens[k] for k in range(n)]  # type: ignore[misc]
    forced_anchors = {k for k in range(n) if locked[k] is not None}

    ctx_matches = query_with_context(
        engine,
        seeded_tokens,
        top_k=top_k,
        allow_missing=allow_missing and n <= max_kb_l,
        max_diff_k=max_diff_k,
        sentence_has_accent=sentence_has_accent,
        forced_anchors=forced_anchors,
    )
    ctx_words = ctx_matches[0].phrase.split() if ctx_matches else []
    ctx_has_unresolved_oov = bool(
        ctx_words
        and any(
            not is_single_consonant_bullet(t)
            and t.isalpha()
            and t not in engine.real_vocab
            and t not in engine.unaccented_map
            for t in ctx_words
        )
    )
    has_non_syllable_typo = any(
        not is_single_consonant_bullet(t)
        and t.isalpha()
        and not is_valid_vietnamese_syllable(t)
        and not engine.get_acronym_pids(remove_accents(t))
        for k, t in enumerate(seeded_tokens)
        if k not in forced_anchors
    )
    ctx_has_broken = bool(
        has_non_syllable_typo
        and len(ctx_words) > 1
        and any(
            engine.fwd_graph.get(ctx_words[k], {}).get(ctx_words[k + 1], 0) == 0
            for k in range(len(ctx_words) - 1)
        )
    )
    if (
        ctx_matches
        and not (has_non_syllable_typo and ctx_has_unresolved_oov)
        and not ctx_has_broken
        and any(m.superstring_diff >= 0 for m in ctx_matches)
    ):
        return finalize_matches(ctx_matches, preserve_kb_order=True)

    if sentence_has_accent or has_non_syllable_typo:
        spell_matches = try_graph_spell_correction(
            engine,
            seeded_tokens,
            top_k=top_k,
            max_diff_k=max_diff_k,
            allow_beam=sentence_has_accent,
        )
        if spell_matches and (
            not ctx_matches
            or ctx_has_unresolved_oov
            or ctx_has_broken
            or any(m.superstring_diff >= 0 for m in spell_matches)
            or spell_matches[0].confidence > compute_confidence(ctx_matches[0])
        ):
            return spell_matches
    if ctx_matches:
        return finalize_matches(ctx_matches, preserve_kb_order=True)
    return None
