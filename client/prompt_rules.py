"""负面提示词的纯函数：按顶层逗号切分，保住括号内的逗号和权重。"""
from __future__ import annotations


def split_negative_terms(text: str) -> list[str]:
    """按顶层逗号切负面词，括号里的逗号不切（保住 ``(a, b:1.3)`` 的权重语义）。"""
    terms: list[str] = []
    current: list[str] = []
    depth = 0
    for char in str(text or ""):
        if char == "(":
            depth += 1
        elif char == ")" and depth:
            depth -= 1
        if char == "," and depth == 0:
            term = " ".join("".join(current).split())
            if term:
                terms.append(term)
            current = []
        else:
            current.append(char)
    term = " ".join("".join(current).split())
    if term:
        terms.append(term)
    return terms


