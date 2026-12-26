"""Kleine überprüfbare Anwendungen belegter Distanzformeln."""

import re
from decimal import Decimal

from app.services.web_evidence_service import normalize


_VALUE = r"-?\d{1,8}(?:\.\d{1,6})?"
_VECTOR = re.compile(rf"\b([A-Za-z])\s*=\s*\(({_VALUE}(?:\s*[,;]\s*{_VALUE}){{1,7}})\)")
_FORMULA = re.compile(
    r"(?:square root of (?:the )?sum of (?:the )?squared differences|"
    r"quadratwurzel (?:aus )?der summe (?:der )?quadriert\w* differenz\w*|"
    r"(?:sqrt|√)\s*\(\s*\([^()]{1,24}-[^()]{1,24}\)\s*(?:\^2|²)"
    r"(?:\s*\+\s*\([^()]{1,24}-[^()]{1,24}\)\s*(?:\^2|²))+\s*\))",
    re.I,
)


def euclidean_steps(question: str, quotes: str, language: str) -> str | None:
    """Setzt genau zwei benannte Vektoren in eine belegte euklidische Formel ein."""
    normalized = normalize(quotes)
    if not re.search(r"\b(?:euclid\w*|euklid\w*)\b", normalized, re.I):
        return None
    formula_text = re.sub(r"\\(?:left|right)|\$", "", normalized)
    formula_text = re.sub(r"\{(\d+)\}", r"\1", formula_text)
    formula_text = formula_text.replace(r"\sqrt", "sqrt").replace("{", "(").replace("}", ")")
    formula = _FORMULA.search(formula_text)
    if not formula or re.search(
        r"\b(?:not|nicht|weighted|gewichtet\w*|mean|mittelwert)\b",
        formula_text[max(0, formula.start() - 70):formula.end()], re.I,
    ):
        return None
    vectors = _VECTOR.findall(normalize(question))
    if len(vectors) != 2 or vectors[0][0] == vectors[1][0]:
        return None
    a, b = ([Decimal(value.strip()) for value in re.split("[,;]", values)] for _, values in vectors)
    if len(a) != len(b):
        return None
    squares = [(right - left) ** 2 for left, right in zip(a, b)]
    total = sum(squares)
    distance = total.sqrt()

    def number(value):
        return format(value.normalize(), "f").replace("-", "−")

    substitution = " + ".join(f"({number(y)} − ({number(x)}))²" if x < 0
                              else f"({number(y)} − {number(x)})²" for x, y in zip(a, b))
    expanded = " + ".join(number(value) for value in squares)
    names = ", ".join(name for name, _ in vectors)
    prefix = "Berechnung mit deinen Werten" if language == "de" else "Calculation with your values"
    end = f" = {number(distance)}" if distance * distance == total else f" ≈ {number(round(distance, 6))}"
    return f"{prefix}\n\nd({names}) = √({substitution}) = √({expanded}) = √({number(total)}){end}"
