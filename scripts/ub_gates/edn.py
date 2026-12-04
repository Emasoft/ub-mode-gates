"""Reader for the EDN result file the mutation tool writes for one source file."""

import re
from typing import Any, Iterator

Document = dict[str, Any]

_TOKEN = re.compile(
    r"""[\s,]*(?:(?P<open>[{\[])|(?P<close>[}\]])|(?P<string>"(?:[^"\\]|\\.)*")"""
    r"""|(?P<keyword>:[^\s,{}\[\]":\\]+(?=[\s,{}\[\]]|\Z))"""
    r"""|(?P<int>-?\d+(?=[\s,{}\[\]]|\Z))|(?P<end>\Z))"""
)
_ESCAPE = re.compile(r"\\(.)", re.DOTALL)
_ESCAPES = {"n": "\n", "t": "\t", "r": "\r"}
_CLOSER = {"{": "}", "[": "]"}
_DOCUMENT_FIELDS: dict[str, type] = {
    "tested-at": str,
    "source": str,
    "namespace": str,
    "outcomes": dict,
    "forms": list,
}
_FORM_FIELDS: dict[str, type] = {
    "id": str,
    "file": str,
    "line": int,
    "end-line": int,
    "killed": int,
    "survived": int,
    "uncovered": int,
    "sites": int,
}
_COUNTS = ("killed", "survived", "uncovered", "sites")


def _tokens(text: str) -> list[tuple[str, str]]:
    """Split EDN text into (kind, text) tokens, rejecting anything outside the subset."""
    tokens: list[tuple[str, str]] = []
    position = 0
    # finditer ends on its own, so no change to this loop can make it run forever. It skips text
    # that matches nothing, which shows as a match that does not start where the last one ended.
    for match in _TOKEN.finditer(text):
        if match.start() != position:
            raise ValueError(f"unknown token at {position}")
        kind = str(match.lastgroup)
        if kind != "end":  # trailing blanks give two end matches, so they are dropped by kind
            tokens.append((kind, match.group(kind)))
        position = match.end()
    return tokens


def _unescaped(match: re.Match[str]) -> str:
    """Turn one backslash escape into the character it stands for."""
    char = match.group(1)
    return _ESCAPES.get(char, char)


def _string(text: str) -> str:
    """Drop the quotes of a string token and resolve its escapes."""
    return _ESCAPE.sub(_unescaped, text[1:-1])


def _name(text: str) -> str:
    """Drop the colon of a keyword token."""
    return text[1:]


_ATOMS = {"string": _string, "keyword": _name, "int": int}


def _pairs(items: list[Any]) -> dict[Any, Any]:
    """Pair up the items of a map body as keys and values."""
    try:
        pairs = dict(zip(items[::2], items[1::2], strict=True))
    except TypeError as error:
        raise ValueError("map key that cannot be a key") from error
    # Last-wins semantics would erase earlier mutation outcome evidence.
    if len(pairs) != len(items[::2]):
        raise ValueError("duplicate map key")
    return pairs


def _items(closer: str, tokens: Iterator[tuple[str, str]]) -> list[Any]:
    """Read values up to the closing bracket that matches the one just opened."""
    items: list[Any] = []
    for kind, text in tokens:
        if kind == "close":
            if text != closer:
                raise ValueError(f"expected {closer}, found {text}")
            return items
        items.append(_build(kind, text, tokens))
    raise ValueError(f"missing {closer}")


def _build(kind: str, text: str, tokens: Iterator[tuple[str, str]]) -> Any:
    """Read one value that starts with the given token."""
    if kind == "open":
        items = _items(_CLOSER[text], tokens)
        return _pairs(items) if text == "{" else items
    if kind in _ATOMS:
        return _ATOMS[kind](text)
    raise ValueError(f"unexpected {kind}")


def _document(text: str) -> Any:
    """Read the one top-level value of the text."""
    tokens = iter(_tokens(text))
    kind, first = next(tokens, ("end", ""))
    value = _build(kind, first, tokens)
    if list(tokens):
        raise ValueError("text after the top-level value")
    return value


def _need(mapping: object, key: str, kind: type) -> Any:
    """Return mapping[key], which must exist and be of the given type."""
    value = mapping.get(key) if isinstance(mapping, dict) else None
    if not isinstance(value, kind):
        raise ValueError(f"missing or mistyped key: {key}")
    return value


def _shape(raw: object, fields: dict[str, type]) -> Document:
    """Pick the named typed fields of a map, with dashes in names turned into underscores."""
    return {name.replace("-", "_"): _need(raw, name, kind) for name, kind in fields.items()}


def _check_outcomes(outcomes: dict[Any, Any]) -> None:
    """Require every outcome key and status to be a string."""
    if not all(isinstance(item, str) for pair in outcomes.items() for item in pair):
        raise ValueError("outcome key or status that is not a string")


def parse(text: str) -> Document:
    """Parse the EDN result file text into a document of metadata, forms and outcomes."""
    document = _shape(_document(text), _DOCUMENT_FIELDS)
    document["forms"] = [_shape(form, _FORM_FIELDS) for form in document["forms"]]
    _check_outcomes(document["outcomes"])
    return document


def totals(document: Document) -> tuple[int, int, int, int]:
    """Return (killed, survived, uncovered, sites) summed over the forms."""
    return tuple(sum(form[name] for form in document["forms"]) for name in _COUNTS)  # type: ignore[return-value]


def _balanced(form: Document) -> bool:
    """True when the form's killed, survived and uncovered counts add up to its sites."""
    return form["killed"] + form["survived"] + form["uncovered"] == form["sites"]


def consistent(document: Document) -> bool:
    """True when every form's counts add up to its sites."""
    return all(_balanced(form) for form in document["forms"])
