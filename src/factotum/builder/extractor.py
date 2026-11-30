from collections import defaultdict
from collections.abc import Iterable
try:
    from concurrent.futures import ProcessPoolExecutor
except (ImportError, ModuleNotFoundError):
    ProcessPoolExecutor = None  # Môi trường WebAssembly/Pyodide không có _multiprocessing
import math
import os
from pathlib import Path
import re
import sys
import time

# Tách ranh giới mệnh đề theo dấu câu, ngoặc, nháy, gạch đứng, tab, xuống dòng;
# giữ nguyên dấu chấm/phẩy/hai chấm nằm giữa hai chữ số (vd: 0,5 | 1.000 | 08:30).
_CLAUSE_SPLIT_RE = re.compile(
    r'(?:(?<!\d)[.,:]|[.,:](?!\d)|[!;?…()\[\]{}"“”«»|\n\r\t]+)'
)
_SENTENCE_SPLIT_RE = _CLAUSE_SPLIT_RE

SRC_DIR = Path(__file__).resolve().parent.parent.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from factotum.builder.suffix_array import (
    NgramResult,
    build_sa_lcp,
    extract_candidates,
)
from factotum.core.config import DEFAULT_PATHS, FactotumPaths, get_logger
from factotum.core.doc_reader import read_all_files
from factotum.core.extension import get_current_timestamp, is_single_consonant_bullet, split_and_clean

logger = get_logger("factotum.builder.extractor")


def filter_and_process_ngrams(
    candidates: list[tuple[int, int, int]],
    arr: list[str],
    sa: list[int],
    n: int,
) -> list[NgramResult]:
    """Lọc nhiễu ký hiệu mục đơn lẻ và loại chuỗi con trùng tần suất với chuỗi tối đại cha (O(1) cho 1-gram/2-gram)."""
    result: list[NgramResult] = []
    seen_words_at_freq: set[str] = set()
    bigram_to_printed: dict[tuple[str, str], list[str]] = defaultdict(list)
    seen_phrases: set[str] = set()
    last_freq: int = -1

    for length, freq, sa_idx in candidates:
        if freq <= 1:
            continue
        if freq != last_freq:
            seen_words_at_freq.clear()
            bigram_to_printed.clear()
            last_freq = freq

        start_pos = sa[sa_idx]
        if start_pos + length > n:
            length = n - start_pos

        tokens = arr[start_pos : start_pos + length]
        while tokens and is_single_consonant_bullet(tokens[0]):
            tokens = tokens[1:]
        while tokens and is_single_consonant_bullet(tokens[-1]):
            tokens = tokens[:-1]

        t_len = len(tokens)
        if t_len == 0:
            continue
        if any(
            is_single_consonant_bullet(tokens[idx])
            and (idx == 0 or tokens[idx - 1] != "điểm")
            for idx in range(t_len)
        ):
            continue

        reconstructed = tokens[0] if t_len == 1 else " ".join(tokens)
        if reconstructed in seen_phrases:
            continue

        if t_len == 1:
            if tokens[0] in seen_words_at_freq:
                continue
            padded_current = f" {reconstructed} "
        elif t_len == 2:
            if (tokens[0], tokens[1]) in bigram_to_printed:
                continue
            padded_current = f" {reconstructed} "
        else:
            shortest_list: list[str] | None = None
            for i in range(t_len - 1):
                lst = bigram_to_printed.get((tokens[i], tokens[i + 1]))
                if not lst:
                    shortest_list = None
                    break
                if shortest_list is None or len(lst) < len(shortest_list):
                    shortest_list = lst
            padded_current = f" {reconstructed} "
            if shortest_list is not None:
                curr_len = len(padded_current)
                if any(curr_len <= len(p) and padded_current in p for p in shortest_list):
                    continue

        seen_phrases.add(reconstructed)
        seen_words_at_freq.update(tokens)
        if t_len >= 2:
            seen_bg: set[tuple[str, str]] = set()
            for i in range(t_len - 1):
                bg = (tokens[i], tokens[i + 1])
                if bg not in seen_bg:
                    seen_bg.add(bg)
                    bigram_to_printed[bg].append(padded_current)
        result.append(NgramResult(freq, reconstructed))

    return result


def _tokenize_doc_clauses(raw_str: str) -> list[list[str]]:
    """Tách văn bản theo dấu câu/mệnh đề và chuẩn hóa từng mệnh đề thành danh sách token."""
    clauses: list[list[str]] = []
    for seg in _CLAUSE_SPLIT_RE.split(raw_str):
        if not seg or not seg.strip():
            continue
        tokens = split_and_clean(seg)
        if tokens:
            clauses.append(tokens)
    return clauses


def _dedup_doc_clauses(
    docs_clauses: list[list[list[str]]],
) -> list[list[list[str]]]:
    """
    Khử văn bản đa mệnh đề bị nạp trùng lặp theo bất biến độ lệch chuẩn Poisson:
    hai tập mệnh đề S1, S2 là bản sao của cùng một văn bản khi |S1 Δ S2|^2 < |S1 ∪ S2|.
    """
    kept: list[list[list[str]]] = []
    seen_sets: list[set[str]] = []
    for clauses in docs_clauses:
        cset = {" ".join(cl) for cl in clauses if len(cl) > 1}
        if len(cset) <= 1:
            kept.append(clauses)
            continue
        is_dup = False
        for prev in seen_sets:
            inter_n = len(cset & prev)
            union_n = len(cset) + len(prev) - inter_n
            sym_diff = union_n - inter_n
            if sym_diff * sym_diff < union_n:
                is_dup = True
                break
        if not is_dup:
            seen_sets.append(cset)
            kept.append(clauses)
    return kept


def dedup_named_documents(docs: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Khử bản sao văn bản đa mệnh đề trên danh sách `(tên_file, nội_dung)` theo bất biến Poisson."""
    kept: list[tuple[str, str]] = []
    seen_sets: list[set[str]] = []
    for name, raw_str in docs:
        clauses = _tokenize_doc_clauses(raw_str)
        cset = {" ".join(cl) for cl in clauses if len(cl) > 1}
        if len(cset) <= 1:
            kept.append((name, raw_str))
            continue
        is_dup = False
        for prev in seen_sets:
            inter_n = len(cset & prev)
            union_n = len(cset) + len(prev) - inter_n
            sym_diff = union_n - inter_n
            if sym_diff * sym_diff < union_n:
                is_dup = True
                break
        if not is_dup:
            seen_sets.append(cset)
            kept.append((name, raw_str))
    return kept


def _run_sa_extraction_on_clauses(
    all_clauses: Iterable[list[str]],
) -> tuple[list[NgramResult], int, int]:
    """Chạy Suffix Array + LCP trên chuỗi mệnh đề ngăn cách bởi sentinel âm duy nhất."""
    arr: list[str] = []
    s: list[int] = []
    lookup: dict[str, int] = {}
    next_word_id = 1
    next_sep_id = -1
    word_count = 0

    for tokens in all_clauses:
        if not tokens:
            continue
        for tok in tokens:
            wid = lookup.get(tok)
            if wid is None:
                wid = next_word_id
                lookup[tok] = wid
                next_word_id += 1
            arr.append(tok)
            s.append(wid)
            word_count += 1
        # Sentinel âm duy nhất ngăn LCP vắt ngang qua dấu câu hoặc sang văn bản tiếp theo
        arr.append("")
        s.append(next_sep_id)
        next_sep_id -= 1

    if word_count < 2:
        return [], word_count, 0

    n_total = len(s)
    sa, lcp = build_sa_lcp(s)
    total_unique = sum((n_total - sa[i]) - lcp[i] for i in range(1, n_total))

    candidates = extract_candidates(lcp, n_total)
    results = filter_and_process_ngrams(candidates, arr, sa, n_total)
    results.sort(key=lambda r: (r.text.count(" ") + 1, -r.freq))
    return results, word_count, total_unique


def extract_phrases(raw_str: str) -> tuple[list[NgramResult], int, int]:
    """
    Trích xuất cụm lõi (Maximal Repeats) hoàn toàn trong RAM, không ghi file ra đĩa.
    Chèn sentinel duy nhất tại ranh giới dấu câu/mệnh đề để không dính cụm xuyên mệnh đề.
    Trả về: (danh sách NgramResult đã sắp xếp, tổng số từ N, tổng chuỗi con phân biệt).
    """
    return _run_sa_extraction_on_clauses(_tokenize_doc_clauses(raw_str))


def _extract_clauses_worker(clauses: list[list[str]]) -> set[str]:
    res, _, _ = _run_sa_extraction_on_clauses(clauses)
    return {r.text for r in res}


def extract_phrases_corpus(
    texts: Iterable[str],
    *,
    dedup_docs: bool = True,
) -> tuple[list[NgramResult], int, int]:
    """
    Trích xuất cụm lõi tích luỹ liên văn bản (Cross-Document Maximal Repeats):
    - Tách ranh giới mệnh đề theo dấu câu để loại bỏ các cạnh nhiễu vắt qua dấu câu.
    - Nối toàn bộ mệnh đề của nhiều văn bản qua sentinel âm duy nhất để tích luỹ tần suất.
    - Với cụm chỉ xuất hiện tối đa 1 lần trong mỗi văn bản đơn lẻ, lọc nhiễu va chạm ngẫu nhiên
      theo ngưỡng logarit tự nhiên của quy mô kho `ln(min(số_văn_bản, số_mệnh_đề_TB))`.
    """
    valid_texts = [t for t in texts if isinstance(t, str) and t.strip()]
    if not valid_texts:
        return [], 0, 0
    if len(valid_texts) == 1:
        return extract_phrases(valid_texts[0])

    docs_clauses = [_tokenize_doc_clauses(t) for t in valid_texts]
    if dedup_docs:
        docs_clauses = _dedup_doc_clauses(docs_clauses)
    docs_clauses = [doc for doc in docs_clauses if doc]
    if not docs_clauses:
        return [], 0, 0
    if len(docs_clauses) == 1:
        return _run_sa_extraction_on_clauses(docs_clauses[0])

    n_docs = len(docs_clauses)
    total_clauses = sum(len(doc) for doc in docs_clauses)
    avg_clauses = total_clauses / n_docs
    min_cross_freq = int(math.log(max(1.0, min(float(n_docs), avg_clauses))))

    global_results, word_count, total_unique = _run_sa_extraction_on_clauses(
        cl for doc in docs_clauses for cl in doc
    )
    if min_cross_freq <= 1:
        return global_results, word_count, total_unique

    workers = max(1, min(os.cpu_count() or 1, n_docs))
    multi_clause_docs = [doc for doc in docs_clauses if len(doc) > 1]
    local_proven: set[str] = set()
    if ProcessPoolExecutor is not None and workers > 1 and len(multi_clause_docs) > workers:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for pset in pool.map(
                _extract_clauses_worker,
                multi_clause_docs,
                chunksize=max(1, len(multi_clause_docs) // workers),
            ):
                local_proven.update(pset)
    else:
        for doc in multi_clause_docs:
            local_proven.update(_extract_clauses_worker(doc))

    filtered = [
        r for r in global_results if r.freq > min_cross_freq or r.text in local_proven
    ]
    return filtered, word_count, total_unique


def _extract_worker(raw_str: str) -> list[NgramResult]:
    results, _, _ = extract_phrases(raw_str)
    return results


def extract_phrases_batch(
    texts: list[str],
    max_workers: int | None = None,
) -> list[list[NgramResult]]:
    """Trích xuất cụm lõi song song trên nhiều nhân CPU (dùng ProcessPoolExecutor khi >= 4 văn bản)."""
    if not texts:
        return []
    workers = max_workers or max(1, min(os.cpu_count() or 1, 8))
    if ProcessPoolExecutor is None or workers <= 1 or len(texts) < 4:
        return [_extract_worker(t) for t in texts]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(_extract_worker, texts, chunksize=max(1, len(texts) // (workers * 4))))


def write_pure_log(filename: str | Path, results: list[NgramResult]) -> None:
    """Ghi danh sách cụm cốt lõi dạng CSV sạch vào thư mục Pure_Log."""
    path = Path(filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("N_Gram,Count,Phrase\n")
        for res in results:
            n_gram = res.text.count(" ") + 1
            f.write(f'{n_gram},{res.freq},"{res.text}"\n')


def write_detailed_log(
    filename: str | Path,
    results: list[NgramResult],
    n: int,
    total_unique_substrings: int,
) -> None:
    """Ghi báo cáo chi tiết các cụm cốt lõi kèm thống kê N-gram."""
    path = Path(filename)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("--- DANH SÁCH CÁC CỤM TỪ CỐT LÕI (NLP MAXIMAL REPEATS) ---\n\n")
        f.write("N_Gram,Count,Phrase\n")
        for res in results:
            n_gram = res.text.count(" ") + 1
            f.write(f'{n_gram},{res.freq},"{res.text}"\n')
        f.write("\n------------------------------------------------\n")
        f.write("THỐNG KÊ KHOA HỌC DỮ LIỆU:\n")
        f.write(f"Tổng số từ (N):,{n}\n")
        f.write(f"Số lượng chuỗi con thực tế PHÂN BIỆT:,{total_unique_substrings}\n")
        f.write(f"Số cụm từ cốt lõi sau lọc NLP:,{len(results)}\n")


def process_document(
    doc_name: str,
    raw_str: str,
    paths: FactotumPaths = DEFAULT_PATHS,
) -> list[NgramResult]:
    """Trích xuất cụm lõi từ 1 văn bản và xuất Log/Pure_Log theo `paths`."""
    t0 = time.perf_counter()
    final_results, n, total_unique = extract_phrases(raw_str)
    if n == 0:
        logger.warning("[%s] Văn bản không có từ hợp lệ sau khi làm sạch.", doc_name)
        return []

    timestamp = get_current_timestamp()
    safe_stem = Path(doc_name).stem.replace(" ", "_")
    detailed_filename = paths.log_dir / f"KetQua_Ngram_{safe_stem}_{timestamp}.txt"
    pure_filename = paths.pure_log_dir / f"Pure_Log_Ngram_{safe_stem}_{timestamp}.txt"

    write_detailed_log(detailed_filename, final_results, n, total_unique)
    write_pure_log(pure_filename, final_results)

    logger.info(
        "[%s] N=%d từ | %d cụm lõi (%.3fs)",
        doc_name,
        n,
        len(final_results),
        time.perf_counter() - t0,
    )
    return final_results


def process_documents_corpus(
    docs: list[tuple[str, str]],
    paths: FactotumPaths = DEFAULT_PATHS,
    corpus_label: str = "Corpus",
) -> list[NgramResult]:
    """Trích xuất cụm lõi tích luỹ liên văn bản trên danh sách `(doc_name, raw_str)` và xuất Log/Pure_Log."""
    if not docs:
        return []
    if len(docs) == 1:
        return process_document(docs[0][0], docs[0][1], paths=paths)

    t0 = time.perf_counter()
    final_results, n, total_unique = extract_phrases_corpus([raw for _, raw in docs])
    if n == 0:
        logger.warning("[%s] Không có từ hợp lệ sau khi làm sạch.", corpus_label)
        return []

    timestamp = get_current_timestamp()
    safe_stem = f"{corpus_label}_{len(docs)}docs"
    detailed_filename = paths.log_dir / f"KetQua_Ngram_{safe_stem}_{timestamp}.txt"
    pure_filename = paths.pure_log_dir / f"Pure_Log_Ngram_{safe_stem}_{timestamp}.txt"

    write_detailed_log(detailed_filename, final_results, n, total_unique)
    write_pure_log(pure_filename, final_results)

    logger.info(
        "[%s] %d văn bản | N=%d từ | %d cụm lõi tích luỹ (%.3fs)",
        corpus_label,
        len(docs),
        n,
        len(final_results),
        time.perf_counter() - t0,
    )
    return final_results


def main() -> None:
    input_folder = Path(sys.argv[1]) if len(sys.argv) > 1 else (DEFAULT_PATHS.data_dir or Path("."))
    t0 = time.perf_counter()
    docs = read_all_files(input_folder)
    if not docs:
        logger.warning("Không tìm thấy file .doc / .docx nào trong: %s", input_folder)
        return

    logger.info("Đã đọc %d file từ %s trong %.3fs.", len(docs), input_folder, time.perf_counter() - t0)
    process_documents_corpus(docs, paths=DEFAULT_PATHS)


if __name__ == "__main__":
    main()
