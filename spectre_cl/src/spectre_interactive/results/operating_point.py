"""Decode the requested device records without applying MOS field policy."""

import re


def device_records(path, requested):
    text = path.read_text(encoding="utf-8")
    if "\nTYPE\n" not in text or "\nVALUE\n" not in text or not text.rstrip().endswith("END"):
        raise ValueError(f"Expected complete PSFASCII TYPE/VALUE/END sections: {path}")
    types_text, values_text = text.split("\nTYPE\n", 1)[1].split("\nVALUE\n", 1)
    parts = re.split(r'(?m)^"([^"\n]+)" STRUCT\(', types_text)
    types = {}
    for index in range(1, len(parts), 2):
        name = parts[index]
        fields = re.findall(r'(?m)^"([^"\n]+)" (?:FLOAT|INT|STRING)\b', parts[index+1])
        if name in types or len(fields) != len(set(fields)):
            raise ValueError("Duplicate operating-point schema or fields: "+name)
        types[name] = fields
    result = {}
    for match in re.finditer(r'(?ms)^"([^"\n]+)" "([^"\n]+)" \(\s*\n(.*?)^\) PROP\(', values_text):
        name, kind, body = match.groups()
        if name not in requested:
            continue
        if name in result:
            raise ValueError(f"Duplicate operating-point device: {name}")
        if kind not in types:
            raise ValueError(f"Unknown operating-point struct: {kind}")
        values = [line.strip() for line in body.splitlines() if line.strip()]
        if len(values) != len(types[kind]):
            raise ValueError(f"Operating-point field count mismatch: {name}")
        result[name] = dict(zip(types[kind], values))
    return result
