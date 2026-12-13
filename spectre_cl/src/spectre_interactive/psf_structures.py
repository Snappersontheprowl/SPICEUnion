"""Strict PSFASCII STRUCT reader with bounded request-local parsing caches."""

from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from pathlib import Path
import shlex


PARSER_VERSION = 1
_ACTIVE_CACHE = ContextVar("psf_structure_cache", default=None)


class StructureCache:
    def __init__(self, max_entries=128, max_payload_chars=8*1024*1024):
        if max_entries <= 0 or max_payload_chars <= 0:
            raise ValueError("cache bounds must be positive")
        self.max_entries, self.max_payload_chars = max_entries, max_payload_chars
        self._entries, self._chars = OrderedDict(), 0
        self.requests = self.hits = self.misses = self.evictions = self.oversized = 0
        self.peak_entries = self.peak_payload_chars = 0

    def read(self, declarations, body):
        self.requests += 1
        key = (PARSER_VERSION, declarations, body)
        entry = self._entries.pop(key, None)
        if entry is not None:
            self.hits += 1
            self._entries[key] = entry
            return deepcopy(entry[0])
        self.misses += 1
        result = _parse_structures(declarations, body)
        size = len(declarations)+len(body)
        if size > self.max_payload_chars:
            self.oversized += 1
            return result
        while self._entries and (len(self._entries) >= self.max_entries or self._chars+size > self.max_payload_chars):
            _, (_, removed) = self._entries.popitem(last=False)
            self._chars -= removed
            self.evictions += 1
        self._entries[key] = (result, size)
        self._chars += size
        self.peak_entries = max(self.peak_entries, len(self._entries))
        self.peak_payload_chars = max(self.peak_payload_chars, self._chars)
        return deepcopy(result)

    def stats(self):
        return {"requests": self.requests, "hits": self.hits, "misses": self.misses,
                "evictions": self.evictions, "oversized": self.oversized, "entries": len(self._entries),
                "payload_chars": self._chars, "peak_entries": self.peak_entries,
                "peak_payload_chars": self.peak_payload_chars, "max_entries": self.max_entries,
                "max_payload_chars": self.max_payload_chars}

    def clear(self):
        self._entries.clear()
        self._chars = 0


@contextmanager
def structure_cache(max_entries=128, max_payload_chars=8*1024*1024):
    cache = StructureCache(max_entries, max_payload_chars)
    token = _ACTIVE_CACHE.set(cache)
    try:
        yield cache
    finally:
        _ACTIVE_CACHE.reset(token)
        cache.clear()


def _tree(text: str) -> list:
    lexer = shlex.shlex(text, posix=True, punctuation_chars="()")
    lexer.whitespace_split = True
    lexer.commenters = ""
    root, stack = [], []
    node = root
    for token in lexer:
        if token and set(token) <= {"(", ")"}:
            for char in token:
                if char == "(":
                    child = []
                    node.append(child)
                    stack.append(node)
                    node = child
                elif stack:
                    node = stack.pop()
                else:
                    raise ValueError("unbalanced PSF parentheses")
        else:
            node.append(token)
    if stack:
        raise ValueError("incomplete PSF parentheses")
    return root


def read_structures(path: Path) -> dict:
    header, body = path.read_text().split("\nVALUE\n")
    declarations = header.split("\nTYPE\n")[1]
    cache = _ACTIVE_CACHE.get()
    return cache.read(declarations, body) if cache is not None else _parse_structures(declarations, body)


def _parse_structures(declarations, body):
    declarations = _tree(declarations)
    schemas = {}
    for i, token in enumerate(declarations):
        if token == "STRUCT":
            fields = declarations[i+1]
            if not isinstance(fields, list):
                raise ValueError("invalid STRUCT declaration")
            labels = [fields[j-1] for j, value in enumerate(fields) if value in ("FLOAT", "INT", "STRING")]
            if len(labels) != len(set(labels)):
                raise ValueError("duplicate STRUCT fields")
            name = declarations[i-1]
            if name in schemas:
                raise ValueError("duplicate STRUCT type")
            schemas[name] = labels
    values = _tree(body)
    if not values or values[-1] != "END" or values.count("END") != 1:
        raise ValueError("incomplete PSF values")
    result, i = {}, 0
    while i < len(values)-1:
        name, kind, numbers = values[i:i+3]
        if kind not in schemas or not isinstance(numbers, list) or len(numbers) != len(schemas[kind]):
            raise ValueError("invalid STRUCT record")
        if name in result:
            raise ValueError("duplicate STRUCT record")
        record = {"type": kind, "values": dict(zip(schemas[kind], numbers)), "properties": {}}
        i += 3
        if i < len(values)-1 and values[i] == "PROP":
            properties = values[i+1]
            if not isinstance(properties, list) or len(properties) % 2:
                raise ValueError("invalid STRUCT properties")
            record["properties"] = dict(zip(properties[::2], properties[1::2]))
            i += 2
        result[name] = record
    return result
