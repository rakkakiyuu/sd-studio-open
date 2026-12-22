"""Perform CLIP 75-token-aware long prompt cleanup by reading the local open_clip BPE vocabulary without importing torch, mildly upweighting positive tags beyond the first block without explicit weights, removing exact duplicates, and skipping LoRA tags and BREAK while leaving user weights intact."""
from __future__ import annotations

import math
import gzip
import html
import re
import sys
import threading
from pathlib import Path
from typing import Any

import generation_request
import prompt_rules

CHUNK_TOKENS = 75
WEIGHT_CHUNK_2 = 1.12
WEIGHT_CHUNK_3 = 1.18

_tokenizer = None
_tokenizer_name = ""
_tokenizer_error = ""
_tokenizer_lock = threading.Lock()
_LORA_RE = re.compile(r"<lora:[^>]*>", re.IGNORECASE)
_WEIGHT_SUFFIX_RE = re.compile(
    r"^(.*):\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+))\s*$", re.DOTALL
)


class _ClipBpeTokenizer:
    """Provide a lightweight tokenizer reading only the CLIP BPE vocabulary and merges from open_clip and OpenAI CLIP without model weights, falling back to open_clip or an estimator only when the vocabulary is missing."""

    def __init__(self, bpe_path):
        try:
            import regex as regex_module
        except ImportError:
            regex_module = re
        self._regex = regex_module
        self.byte_encoder = self._bytes_to_unicode()
        merges = gzip.open(bpe_path, "rt", encoding="utf-8").read().split("\n")
        merges = merges[1:49152 - 256 - 2 + 1]
        self.bpe_ranks = {
            tuple(merge.split()): index
            for index, merge in enumerate(merges)
            if merge.strip()
        }
        self.cache = {}
        if regex_module is re:
            # Without the third-party regex package, fall back to ASCII rules; SD tags are mostly English, which is enough for statistics.
            pattern = r"'s|'t|'re|'ve|'m|'ll|'d|[A-Za-z]+|[0-9]|[^\sA-Za-z0-9]+"
        else:
            pattern = r"'s|'t|'re|'ve|'m|'ll|'d|[\p{L}]+|[\p{N}]|[^\s\p{L}\p{N}]+"
        self.pat = regex_module.compile(pattern, regex_module.IGNORECASE)

    @staticmethod
    def _bytes_to_unicode():
        bs = (list(range(ord("!"), ord("~") + 1))
              + list(range(ord("¡"), ord("¬") + 1))
              + list(range(ord("®"), ord("ÿ") + 1)))
        cs = bs[:]
        n = 0
        for byte in range(2 ** 8):
            if byte not in bs:
                bs.append(byte)
                cs.append(2 ** 8 + n)
                n += 1
        return dict(zip(bs, [chr(value) for value in cs]))

    @staticmethod
    def _pairs(word):
        return {(word[i], word[i + 1]) for i in range(len(word) - 1)}

    def _bpe(self, token: str) -> str:
        if token in self.cache:
            return self.cache[token]
        word = tuple(token[:-1]) + (token[-1] + "</w>",)
        pairs = self._pairs(word)
        if not pairs:
            return token + "</w>"
        while True:
            bigram = min(pairs, key=lambda pair: self.bpe_ranks.get(pair, float("inf")))
            if bigram not in self.bpe_ranks:
                break
            first, second = bigram
            new_word = []
            i = 0
            while i < len(word):
                try:
                    j = word.index(first, i)
                    new_word.extend(word[i:j])
                    i = j
                except ValueError:
                    new_word.extend(word[i:])
                    break
                if word[i] == first and i < len(word) - 1 and word[i + 1] == second:
                    new_word.append(first + second)
                    i += 2
                else:
                    new_word.append(word[i])
                    i += 1
            word = tuple(new_word)
            if len(word) == 1:
                break
            pairs = self._pairs(word)
        result = " ".join(word)
        self.cache[token] = result
        return result

    def encode(self, text: str) -> list[str]:
        text = html.unescape(html.unescape(str(text or "")))
        text = re.sub(r"\s+", " ", text).strip().lower()
        output: list[str] = []
        for token in self._regex.findall(self.pat, text):
            token = "".join(self.byte_encoder[byte] for byte in token.encode("utf-8"))
            output.extend(self._bpe(token).split(" "))
        return output


def _find_bpe_vocab():
    for entry in sys.path:
        candidate = Path(entry) / "open_clip" / "bpe_simple_vocab_16e6.txt.gz"
        if candidate.is_file():
            return candidate
    return None


def _load_tokenizer():
    """Lazily loads lightweight BPE and falls back to open_clip and finally estimation when unavailable."""
    global _tokenizer, _tokenizer_name, _tokenizer_error
    if _tokenizer is not None or _tokenizer_error:
        return _tokenizer
    with _tokenizer_lock:
        if _tokenizer is not None or _tokenizer_error:
            return _tokenizer
        try:
            vocab = _find_bpe_vocab()
            if vocab is not None:
                _tokenizer = _ClipBpeTokenizer(vocab)
                _tokenizer_name = "clip_bpe"
                return _tokenizer
            from open_clip import tokenizer as open_clip_tokenizer
            _tokenizer = open_clip_tokenizer.SimpleTokenizer()
            _tokenizer_name = "open_clip"
        except Exception as exc:  # Catch-all is intentional for optional dependencies because any import failure falls back to estimation.
            _tokenizer_error = f"{type(exc).__name__}: {exc}"
        return _tokenizer


def _estimated_tokens(text: str) -> int:
    """Use this conservative estimate only when open_clip is unavailable, marking results explicitly as estimated."""
    total = 0
    for word in re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?|\d+|[^\sA-Za-z\d]", text):
        if word.isspace():
            continue
        if re.fullmatch(r"[A-Za-z]+(?:'[A-Za-z]+)?", word):
            total += max(1, math.ceil(len(word) / 4))
        elif word.isdigit():
            total += max(1, math.ceil(len(word) / 3))
        else:
            total += 1
    return total


def _token_count(text: str) -> tuple[int, bool]:
    """Return token count and whether it is estimated, excluding LoRA tags because A1111 parses them separately."""
    clean = _LORA_RE.sub("", str(text or ""))
    tokenizer = _load_tokenizer()
    if tokenizer is None:
        return _estimated_tokens(clean), True
    try:
        return len(tokenizer.encode(clean)), False
    except Exception:  # Lint suppression BLE001 keeps a damaged tokenizer from breaking the generation pipeline.
        return _estimated_tokens(clean), True


def _normalized_key(term: str) -> str:
    return " ".join(str(term or "").strip().casefold().split())


def _has_explicit_weight(term: str) -> bool:
    text = str(term or "").strip()
    if not (text.startswith("(") and text.endswith(")")):
        return False
    body = text[1:-1].strip()
    match = _WEIGHT_SUFFIX_RE.match(body)
    return bool(match and match.group(1).strip())


def _is_structural_term(term: str) -> bool:
    text = str(term or "").strip()
    return (
        not text
        or text.upper() == "BREAK"
        or bool(_LORA_RE.fullmatch(text))
    )


def _dedupe_terms(terms: list[str]) -> tuple[list[str], list[str]]:
    out: list[str] = []
    removed: list[str] = []
    seen: set[str] = set()
    for term in terms:
        key = _normalized_key(term)
        if not key:
            continue
        if key in seen:
            removed.append(term)
            continue
        seen.add(key)
        out.append(term)
    return out, removed


def _weight_for_chunk(chunk: int) -> float:
    if chunk <= 0:
        return 1.0
    if chunk == 1:
        return WEIGHT_CHUNK_2
    return WEIGHT_CHUNK_3


def analyze_prompt(prompt: Any, *, enabled: bool = True,
                   loras: Any = None) -> dict:
    """Count, deduplicate and produce the actual positive prompt to send; effective excludes structured LoRA tags which compose_prompt() appends before generation so previews and backend payloads never duplicate or omit them."""
    raw = generation_request.strip_managed_lora_tokens(str(prompt or ""), loras)
    parts = prompt_rules.split_negative_terms(raw)
    unique_terms, removed = _dedupe_terms(parts)

    total_tokens, estimated = _token_count(", ".join(unique_terms))
    terms: list[dict] = []
    effective_terms: list[str] = []
    cursor = 0
    late_count = 0
    explicit_count = 0

    for index, term in enumerate(unique_terms):
        if index:
            comma_tokens, comma_estimated = _token_count(", ")
            cursor += comma_tokens
            estimated = estimated or comma_estimated
        term_tokens, term_estimated = _token_count(term)
        estimated = estimated or term_estimated
        start = cursor
        end = start + term_tokens
        chunk = start // CHUNK_TOKENS
        chunk_end = max(0, end - 1) // CHUNK_TOKENS
        effective = term
        added_weight: float | None = None

        if _has_explicit_weight(term):
            explicit_count += 1
        elif enabled and not _is_structural_term(term) and chunk_end >= 1:
            factor = _weight_for_chunk(chunk_end)
            effective = f"({term}:{factor:g})"
            added_weight = factor
            late_count += 1

        effective_terms.append(effective)
        terms.append({
            "text": term,
            "effective": effective,
            "tokens": term_tokens,
            "start": start,
            "end": end,
            "chunk": chunk,
            "chunk_end": chunk_end,
            "added_weight": added_weight,
            "explicit_weight": _has_explicit_weight(term),
        })
        cursor = end

    # Per-token sums can have boundary rounding errors, so validate again with the full string and show the full-string value in the analysis panel.
    whole_tokens, whole_estimated = _token_count(", ".join(unique_terms))
    total_tokens = max(total_tokens, whole_tokens)
    estimated = estimated or whole_estimated
    chunks = max(1, math.ceil(total_tokens / CHUNK_TOKENS)) if total_tokens else 0

    warnings: list[str] = []
    if removed:
        warnings.append(f"已去掉 {len(removed)} 个完全重复的词。")
    if chunks >= 2:
        warnings.append(
            f"提示词跨 {chunks} 个 75-token 块；第二块起的新增词会得到温和提权，"
            "但无法保证每个词都可见。建议删减同义或互相冲突的词。"
        )
    if chunks >= 4:
        warnings.append("提示词已很长，主线角色、服装和动作更容易互相稀释。")

    return {
        "ok": True,
        "enabled": bool(enabled),
        "tokenizer": "open_clip" if not estimated else "estimated",
        "tokenizer_impl": _tokenizer_name if not estimated else "estimate",
        "tokenizer_error": _tokenizer_error if estimated else "",
        "estimated": estimated,
        "chunk_tokens": CHUNK_TOKENS,
        "token_count": total_tokens,
        "chunks": chunks,
        "term_count": len(unique_terms),
        "late_count": late_count,
        "explicit_weight_count": explicit_count,
        "removed_duplicates": removed,
        "warnings": warnings,
        "terms": terms,
        "raw": raw,
        "effective": ", ".join(effective_terms),
    }


def summary(result: dict) -> dict:
    """Writes a task audit summary without storing full prompts or tail text."""
    return {
        "enabled": bool(result.get("enabled")),
        "tokenizer": result.get("tokenizer"),
        "tokenizer_impl": result.get("tokenizer_impl"),
        "estimated": bool(result.get("estimated")),
        "chunk_tokens": int(result.get("chunk_tokens") or CHUNK_TOKENS),
        "token_count": int(result.get("token_count") or 0),
        "chunks": int(result.get("chunks") or 0),
        "term_count": int(result.get("term_count") or 0),
        "late_count": int(result.get("late_count") or 0),
        "explicit_weight_count": int(result.get("explicit_weight_count") or 0),
        "removed_duplicate_count": len(result.get("removed_duplicates") or []),
    }
