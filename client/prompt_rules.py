"""Implement a pure function for negative prompts that splits on top-level commas and preserves commas and weights inside parentheses."""
from __future__ import annotations


def split_negative_terms(text: str) -> list[str]:
    """Split negative prompts on top-level commas while preserving commas inside parentheses for weight semantics."""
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


