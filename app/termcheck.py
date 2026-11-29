# -*- coding: utf-8 -*-
"""专名译法核查。

语义（对应需求）：
- 词对为「源词 → 固定译名」，逐行按原样查找（区分大小写，不做分词或模糊匹配）。
- 同一个词在一行内从左到右只计互不重叠的出现。
- 某一行源词出现的位置，只能使用与该行**直接对应**的译文行（即 pairs 中
  ``(该源行, 译文行)``）里的同名译名；同一段内每处译名最多使用一次。
- 一个片段能同时为每一处源词配上译名才算通过；没有源词的片段视为通过。
- 未通过时，给出一个「源行 → 可用译文行」集合，并保证其所需译名数
  （源词出现数）严格大于实际可用译名数（可用译文行中的译名出现数）。

实现上把「源词出现」和「译名出现」建成二分图，先求最大匹配；若存在未匹配的
源词出现，则从所有未匹配左点出发沿交替路径求可达集。对最大匹配而言，该可达集
是一个 Hall 违例集：左点数（所需）一定大于右点数（可用），因此可以直接作为
核查失败证据展示。
"""
from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass
from typing import Dict, List, Mapping, Sequence, Tuple, Union


@dataclass(frozen=True)
class Term:
    source: str
    target: str


@dataclass(frozen=True)
class SourceOccurrence:
    line_no: int
    start: int
    source: str
    target: str


@dataclass(frozen=True)
class TargetOccurrence:
    line_no: int
    start: int
    target: str


TermLike = Union[Term, Mapping[str, str], Tuple[str, str]]


def find_non_overlapping(text: str, word: str) -> List[int]:
    """返回 ``word`` 在 ``text`` 中所有互不重叠出现的起始下标（从左到右）。"""
    if not word:
        return []
    starts: List[int] = []
    pos = 0
    while True:
        found = text.find(word, pos)
        if found < 0:
            break
        starts.append(found)
        pos = found + len(word)
    return starts


def _normalize_terms(terms: Sequence[TermLike]) -> List[Term]:
    """去掉空词对，并按源词去重（同一源词只保留最后一次填写的译名）。"""
    by_source: Dict[str, str] = {}
    order: List[str] = []
    for term in terms:
        if isinstance(term, Term):
            source, target = term.source, term.target
        elif isinstance(term, Mapping):
            source, target = term.get("source", ""), term.get("target", "")
        else:
            source, target = term
        source = (source or "").strip()
        target = (target or "").strip()
        if not source or not target:
            continue
        if source not in by_source:
            order.append(source)
        by_source[source] = target
    return [Term(source, by_source[source]) for source in order]


def _maximum_matching(
    adjacency: Sequence[Sequence[int]], n_right: int
) -> Tuple[List[int], List[int]]:
    """二分图最大匹配（BFS 增广）。返回 (左点匹配, 右点匹配)，-1 表示未匹配。"""
    match_left = [-1] * len(adjacency)
    match_right = [-1] * n_right

    for root in range(len(adjacency)):
        if match_left[root] != -1:
            continue
        parent_right: Dict[int, int] = {}
        visited_left = {root}
        queue = deque([root])
        found_right = -1
        while queue and found_right == -1:
            left = queue.popleft()
            for right in adjacency[left]:
                if right in parent_right:
                    continue
                parent_right[right] = left
                if match_right[right] == -1:
                    found_right = right
                    break
                next_left = match_right[right]
                if next_left not in visited_left:
                    visited_left.add(next_left)
                    queue.append(next_left)
        if found_right == -1:
            continue
        right = found_right
        while right != -1:
            left = parent_right[right]
            previous_right = match_left[left]
            match_left[left] = right
            match_right[right] = left
            right = previous_right

    return match_left, match_right


def _line_texts(numbers: Sequence[int], lines: Sequence[str], offset: int) -> List[dict]:
    texts = []
    for number in sorted(set(numbers)):
        index = number - offset
        text = lines[index] if 0 <= index < len(lines) else ""
        texts.append({"line_no": number, "text": text})
    return texts


def _word_counts(counter: Counter) -> List[dict]:
    return [
        {"word": word, "count": count}
        for word, count in sorted(counter.items())
    ]


def check_segment(
    l1_lines: Sequence[str],
    l2_lines: Sequence[str],
    pairs: Sequence[Tuple[int, int]],
    l1_lo: int,
    l2_lo: int,
    terms: Sequence[TermLike],
) -> dict:
    """核查一个片段。

    ``l1_lines`` / ``l2_lines`` 是片段自身的行文本（从段首行开始），
    ``l1_lo`` / ``l2_lo`` 是片段首行的绝对行号；``pairs`` 使用绝对行号。
    """
    normalized_terms = _normalize_terms(terms)

    pair_map: Dict[int, List[int]] = {}
    paired_l2_lines: List[int] = []
    seen_l2 = set()
    for l1_no, l2_no in pairs:
        pair_map.setdefault(l1_no, [])
        if l2_no not in pair_map[l1_no]:
            pair_map[l1_no].append(l2_no)
        if l2_no not in seen_l2:
            seen_l2.add(l2_no)
            paired_l2_lines.append(l2_no)

    source_occurrences: List[SourceOccurrence] = []
    for offset, text in enumerate(l1_lines):
        line_no = l1_lo + offset
        for term in normalized_terms:
            for start in find_non_overlapping(text, term.source):
                source_occurrences.append(
                    SourceOccurrence(line_no, start, term.source, term.target)
                )

    # 只收集「被 pairs 直接指向」的译文行上的译名出现。
    distinct_targets: List[str] = []
    seen_targets = set()
    for term in normalized_terms:
        if term.target not in seen_targets:
            seen_targets.add(term.target)
            distinct_targets.append(term.target)

    target_occurrences: List[TargetOccurrence] = []
    target_index: Dict[Tuple[int, int, str], int] = {}
    target_by_line_word: Dict[Tuple[int, str], List[int]] = {}
    for l2_no in paired_l2_lines:
        offset = l2_no - l2_lo
        if not 0 <= offset < len(l2_lines):
            continue
        text = l2_lines[offset]
        for target in distinct_targets:
            for start in find_non_overlapping(text, target):
                key = (l2_no, start, target)
                index = target_index.get(key)
                if index is None:
                    index = len(target_occurrences)
                    target_index[key] = index
                    target_occurrences.append(
                        TargetOccurrence(l2_no, start, target)
                    )
                target_by_line_word.setdefault((l2_no, target), []).append(index)

    adjacency: List[List[int]] = []
    for occurrence in source_occurrences:
        edges = set()
        for l2_no in pair_map.get(occurrence.line_no, []):
            edges.update(target_by_line_word.get((l2_no, occurrence.target), []))
        adjacency.append(sorted(edges))

    match_left, match_right = _maximum_matching(adjacency, len(target_occurrences))
    unmatched = [index for index, right in enumerate(match_left) if right == -1]

    if not unmatched:
        return {
            "passed": True,
            "source_occurrences": len(source_occurrences),
            "target_occurrences": len(target_occurrences),
            "unmatched": 0,
            "issue": None,
        }

    # 最大匹配下，从所有未匹配左点沿交替路径可达的左右点构成 Hall 违例集：
    # |可达左点| > |可达右点|，恰好给出「所需多于可用」的一组源行与译文行。
    reachable_left = set(unmatched)
    reachable_right = set()
    queue = deque(unmatched)
    while queue:
        left = queue.popleft()
        for right in adjacency[left]:
            if right in reachable_right:
                continue
            reachable_right.add(right)
            matched_left = match_right[right]
            if matched_left != -1 and matched_left not in reachable_left:
                reachable_left.add(matched_left)
                queue.append(matched_left)

    left_set = sorted(reachable_left)
    right_set = sorted(reachable_right)
    required = len(left_set)
    available = len(right_set)

    # 理论上对最大匹配必有 available < required；保留兜底以防内部不变量被破坏。
    if available >= required:  # pragma: no cover - 防御性分支
        left_set = list(range(len(source_occurrences)))
        neighbour_right = set()
        for left in left_set:
            neighbour_right.update(adjacency[left])
        right_set = sorted(neighbour_right)
        required = len(left_set)
        available = len(right_set)

    required_words = Counter(source_occurrences[left].target for left in left_set)
    available_words = Counter(target_occurrences[right].target for right in right_set)
    source_lines = [source_occurrences[left].line_no for left in left_set]
    target_lines = [target_occurrences[right].line_no for right in right_set]

    return {
        "passed": False,
        "source_occurrences": len(source_occurrences),
        "target_occurrences": len(target_occurrences),
        "unmatched": len(unmatched),
        "issue": {
            "source_lines": sorted(set(source_lines)),
            "target_lines": sorted(set(target_lines)),
            "required": required,
            "available": available,
            "required_words": _word_counts(required_words),
            "available_words": _word_counts(available_words),
            "source_texts": _line_texts(source_lines, l1_lines, l1_lo),
            "target_texts": _line_texts(target_lines, l2_lines, l2_lo),
        },
    }
