"""Decode parenthesized PSF ASCII declarations, values and properties."""

import shlex


def tokens(text: str) -> list:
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


def parse_structures(declarations, body):
    declarations = tokens(declarations)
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
    values = tokens(body)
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
