"""Itanium C++ ABI 이름의 간이 디맹글러.

lcov 의 함수 이름(`_ZN9childlock11ManualClock6now_msEv`)을 사람이 읽을 이름
(`childlock::ManualClock::now_ms`)으로 바꾼다. 매개변수 목록은 버린다.
중첩 이름, 생성자/소멸자, 익명 네임스페이스, 자주 쓰는 연산자, std:: 접두어만 다루고
그 밖의 구성(치환 S_, 템플릿 인자 등)을 만나면 None 을 돌려준다 → 호출자가 원래 이름을 쓴다.
"""

from __future__ import annotations

OPERATORS = {
    "nw": "new", "na": "new[]", "dl": "delete", "da": "delete[]", "ps": "+", "ng": "-",
    "ad": "&", "de": "*", "co": "~", "pl": "+", "mi": "-", "ml": "*", "dv": "/", "rm": "%",
    "an": "&", "or": "|", "eo": "^", "aS": "=", "pL": "+=", "mI": "-=", "mL": "*=", "dV": "/=",
    "rM": "%=", "aN": "&=", "oR": "|=", "eO": "^=", "ls": "<<", "rs": ">>", "lS": "<<=",
    "rS": ">>=", "eq": "==", "ne": "!=", "lt": "<", "gt": ">", "le": "<=", "ge": ">=",
    "ss": "<=>", "nt": "!", "aa": "&&", "oo": "||", "pp": "++", "mm": "--", "cm": ",",
    "pm": "->*", "pt": "->", "cl": "()", "ix": "[]",
}


def demangle(name: str) -> str | None:
    if not name.startswith("_Z"):
        return None
    try:
        parts, _ = _name(name, 2)
    except (IndexError, ValueError):
        return None
    return "::".join(parts) if parts else None


def _name(s: str, i: int) -> tuple[list[str], int]:
    if s.startswith("St", i):
        part, i = _unqualified(s, i + 2, [])
        return ["std", part], i
    if s[i] != "N":
        part, i = _unqualified(s, i, [])
        return [part], i
    i += 1
    while s[i] in "rVKRO":  # cv / ref 한정자 (const 멤버 함수 등)
        i += 1
    parts: list[str] = []
    if s.startswith("St", i):
        parts.append("std")
        i += 2
    while s[i] != "E":
        part, i = _unqualified(s, i, parts)
        parts.append(part)
    return parts, i + 1


def _unqualified(s: str, i: int, scope: list[str]) -> tuple[str, int]:
    c = s[i]
    if c.isdigit():
        j = i
        while s[j].isdigit():
            j += 1
        n = int(s[i:j])
        ident = s[j:j + n]
        if len(ident) != n:
            raise ValueError("잘린 식별자")
        return ("(anonymous namespace)" if ident.startswith("_GLOBAL__N") else ident), j + n
    if c == "C" and s[i + 1] in "123459":
        if not scope:
            raise ValueError("클래스 없는 생성자")
        return scope[-1], i + 2
    if c == "D" and s[i + 1] in "0123459":
        if not scope:
            raise ValueError("클래스 없는 소멸자")
        return "~" + scope[-1], i + 2
    op = s[i:i + 2]
    if op in OPERATORS:
        return "operator" + OPERATORS[op], i + 2
    raise ValueError(f"지원하지 않는 구성: {s[i:i + 4]}")
