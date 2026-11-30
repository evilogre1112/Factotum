from factotum.core.extension import is_dangling_phrase, remove_accents
from factotum.engine.graph_index import GraphIndex
from factotum.engine.models import QueryMatch, effective_log_prob, evidence_tier
from factotum.engine.reviewer_repairs import (
    _repair_broken_markov_bridge,
    _resolve_edits,
    _sentence_global_metrics,
    _try_bridge_broken_edge_by_overlapping_kb,
)


def _count_strong_acronym_kb_hits(
    index: GraphIndex,
    match: QueryMatch,
    orig_tokens: list[str],
    words: list[str],
) -> int:
    """Đếm số khối viết tắt Worker đã bung (`kind == 'acronym'`) khớp đúng cụm KB mạnh (freq >= 5)."""
    edits = _resolve_edits(match, orig_tokens, words)
    if not edits:
        return 0
    n = len(words)
    dict_freq = index.dict_freq
    ua_map = index.unaccented_map
    abbrev_pos = {
        pos
        for ev in edits
        if ev.kind == "abbrev"
        for pos in range(ev.start, ev.end)
    }
    hits = 0
    for e in edits:
        if e.kind == "acronym" and 0 <= e.start < e.end <= n:
            span = e.end - e.start
            sub = words[e.start : e.end]
            if dict_freq.get(" ".join(sub), 0) >= 5:
                # Với khối viết tắt bung thêm từ có chứa token đã có giải mã 1 từ hợp lệ
                # (vd: 'dc' -> 'được chào' / 'được cấp' / 'điều chỉnh' thay vì 'được'),
                # chỉ cộng điểm ưu tiên bung thêm từ khi cụm bung nối được vào cụm KB với từ ngữ cảnh thật kề bên.
                orig_toks = e.orig.split()
                splits_known_shorthand = span > len(orig_toks) and any(
                    tok in ua_map for tok in orig_toks
                )
                if splits_known_shorthand:
                    fwd = index.fwd_graph
                    left_edge_ok = e.start == 0 or fwd.get(words[e.start - 1], {}).get(words[e.start], 0) > 0
                    right_edge_ok = e.end == n or fwd.get(words[e.end - 1], {}).get(words[e.end], 0) > 0
                    if not (left_edge_ok and right_edge_ok):
                        continue
                    left_ctx_ok = (
                        e.start > 0
                        and (e.start - 1) not in abbrev_pos
                        and dict_freq.get(" ".join(words[e.start - 1 : e.end]), 0) > 0
                    )
                    right_ctx_ok = (
                        e.end < n
                        and e.end not in abbrev_pos
                        and dict_freq.get(" ".join(words[e.start : e.end + 1]), 0) > 0
                    )
                    if not (left_ctx_ok or right_ctx_ok):
                        continue
                hits += 1
    return hits


def _broken_edge_nfd_distortion(
    index: GraphIndex,
    orig_tokens: list[str],
    words: list[str],
) -> tuple[float, int]:
    """Tính tổng độ biến dạng NFD + dấu thanh tại các token bị đứt toàn bộ cạnh nối (P_markov = 0)."""
    n = len(words)
    if n < 3 or len(orig_tokens) != n:
        return (0.0, 0)
    fwd = index.fwd_graph
    real_vocab = index.real_vocab
    dict_freq = index.dict_freq
    strong_f = index.strong_kb_freq
    total_c = 0.0
    total_tones = 0
    for i in range(n):
        if remove_accents(orig_tokens[i]) in real_vocab:
            continue
        if i > 0 and words[i - 1] not in real_vocab:
            continue
        if i + 1 < n and words[i + 1] not in real_vocab:
            continue
        left_ok = i > 0 and fwd.get(words[i - 1], {}).get(words[i], 0) > 0
        right_ok = i + 1 < n and fwd.get(words[i], {}).get(words[i + 1], 0) > 0
        if not left_ok and not right_ok:
            prev_connected = i <= 1 or fwd.get(words[i - 2], {}).get(words[i - 1], 0) > 0
            next_connected = i + 2 >= n or fwd.get(words[i + 1], {}).get(words[i + 2], 0) > 0
            if not (prev_connected and next_connected):
                continue
            if dict_freq.get(words[i], 0) < strong_f:
                total_c += 1.0
                total_tones += 2
            else:
                c_nfd, d_tone = index.nfd_token_distortion(orig_tokens[i], words[i])
                total_c += c_nfd
                total_tones += d_tone
    return (round(total_c, 4), total_tones)


def _count_acronym_domain_closure(
    index: GraphIndex,
    match: QueryMatch,
    orig_tokens: list[str],
    words: list[str],
) -> int:
    """
    Với khối viết tắt đa từ ghép Markov (`dict_freq == 0`), kiểm tra tính đóng ngữ nghĩa đầu-cuối:
    từ chủ thể đầu `w_0` và cụm thuộc tính cuối `(w_{-2}, w_{-1})` có tạo thành cụm danh từ đảo chuẩn
    `w_{-2} w_{-1} w_0` trong KB mạnh hay không (vd: 'xe không có biển số' <-> 'biển số xe').
    """
    edits = _resolve_edits(match, orig_tokens, words)
    if not edits:
        return 0
    n = len(words)
    dict_freq = index.dict_freq
    strong_f = index.strong_kb_freq
    min_p_len = min((k for k in index.len_to_phrases if k > 1), default=0)
    if min_p_len == 0:
        return 0
    hits = 0
    for e in edits:
        if e.kind == "acronym" and 0 <= e.start < e.end <= n:
            sub = words[e.start : e.end]
            if len(sub) > min_p_len and len(set(sub)) == len(sub) and dict_freq.get(" ".join(sub), 0) == 0:
                if dict_freq.get(f"{sub[-2]} {sub[-1]} {sub[0]}", 0) >= strong_f:
                    hits += 1
    return hits


def _deep_rerank_score(
    index: GraphIndex,
    m: QueryMatch,
    orig_tokens: list[str],
) -> tuple[int, int, int, int, int, int, int, float, tuple[float, int], float, int]:
    """Khóa xếp hạng tổng thể toàn câu theo hạng bằng chứng, cụm viết tắt KB, cạnh đứt, độ phủ KB, biến dạng NFD khi đứt cạnh và Markov."""
    words = m.phrase.split()
    is_acr_exp = m.missing_count == 0 and len(words) > len(orig_tokens)
    broken_edges, _kb_covered, weighted_kb, kb4_plus_hits, kb3_hits, _ = _sentence_global_metrics(index, words)
    acr_kb_hits = _count_strong_acronym_kb_hits(index, m, orig_tokens, words) if is_acr_exp else 0
    acr_closure = _count_acronym_domain_closure(index, m, orig_tokens, words) if is_acr_exp else 0
    broken_dist = (
        _broken_edge_nfd_distortion(index, orig_tokens, words)
        if (broken_edges > 0 and round(m.confidence, 4) <= 0.12)
        else (0.0, 0)
    )
    tier = evidence_tier(m)
    log_p = effective_log_prob(m)
    return (
        tier,
        m.missing_count,
        -acr_kb_hits,
        broken_edges,
        0 if (is_acr_exp and m.context_tier > 0) else -weighted_kb,
        0 if is_acr_exp else -(kb4_plus_hits + kb3_hits),
        -acr_closure,
        # Nhánh Markov thuần (tier == 5): so tổng log-probability toàn câu trước confidence
        # để tránh thiên lệch chia độ dài (tách 1 từ thành 2 từ làm tăng giả tạo logP / n_steps).
        0.0 if (tier == 5 and m.missing_count == 0) else -round(m.confidence, 4),
        broken_dist,
        -log_p,
        -m.freq,
    )


def review_matches(
    index: GraphIndex,
    matches: list[QueryMatch],
    fallback_phrase: str,
    top_k: int = 5,
    *,
    check_dangling: bool = True,
) -> list[QueryMatch]:
    """
    Tầng hậu kiểm 2 chặng trên danh sách đoạn chỉnh sửa `match.edits`:
    - Chặng 1: Hiệu chỉnh từng đoạn trong `match.edits` bằng cửa sổ ngữ cảnh thích ứng theo đồ thị và KB.
    - Chặng 2: Xếp hạng tổng thể toàn câu và lọc câu kết thúc cụt lủn.
    """
    orig_tokens = fallback_phrase.split() if fallback_phrase else []
    orig_by_phrase: dict[str, QueryMatch] = {}
    for m in matches:
        if m.phrase not in orig_by_phrase:
            orig_by_phrase[m.phrase] = m
    repaired_matches: list[QueryMatch] = []
    seen_phrases: set[str] = set()
    deep_limit = max(5, top_k)
    for idx_m, m in enumerate(matches):
        if orig_tokens or m.edits:
            rm = _repair_broken_markov_bridge(
                index,
                m,
                orig_tokens,
                allow_kb_upgrade=(idx_m < deep_limit),
                orig_by_phrase=orig_by_phrase,
            )
        else:
            rm = m
        if rm.phrase not in seen_phrases:
            seen_phrases.add(rm.phrase)
            repaired_matches.append(rm)
        if idx_m < deep_limit and rm.superstring_diff < 0 and rm.missing_count == 0:
            for base_m in ((rm, m) if rm.phrase != m.phrase and m.superstring_diff < 0 and m.missing_count == 0 else (rm,)):
                bm_words = base_m.phrase.split()
                bm_edits = list(_resolve_edits(base_m, orig_tokens, bm_words))
                bridged = _try_bridge_broken_edge_by_overlapping_kb(index, base_m, bm_words, bm_edits)
                if bridged is not None and bridged.phrase not in seen_phrases:
                    seen_phrases.add(bridged.phrase)
                    repaired_matches.append(bridged)

    if check_dangling:
        had_dangling = any(is_dangling_phrase(m.phrase) for m in repaired_matches)
        valid: list[QueryMatch] = []
        for m in repaired_matches:
            if is_dangling_phrase(m.phrase):
                continue
            if had_dangling and m.superstring_diff < 0:
                words = m.phrase.split()
                if len(words) >= 2 and index.fwd_graph.get(words[-2], {}).get(words[-1], 0) == 0:
                    continue
            valid.append(m)
    else:
        valid = list(repaired_matches)

    if valid:
        if orig_tokens:
            head_slice = valid[:deep_limit]
            head_keep = [item for item in head_slice if item.superstring_diff >= 0]
            head_mk = sorted(
                (item for item in head_slice if item.superstring_diff < 0),
                key=lambda item: _deep_rerank_score(index, item, orig_tokens),
            )
            valid = head_keep + head_mk + valid[deep_limit:]
        return valid[:top_k]

    if not fallback_phrase:
        return []
    return [
        QueryMatch(
            phrase=fallback_phrase,
            freq=0,
            missing_count=0,
            superstring_diff=-1,
            source_phrase="",
            missing_words=[],
            context_tier=5,
            confidence=0.0,
            is_fallback=True,
        )
    ]
