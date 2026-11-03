"""Minimal, dependency-free JSON Schema validator for the frozen output schemas (RD §10 row 2).

An output that "does not validate against the output schema" is ``invalid_json`` for every
unit of the call. The supported subset covers what the Pydantic-generated research schemas
use; a schema with any other *assertion* keyword is rejected at freeze
(``unsupported_keywords``) rather than silently not enforced.

Numbers: instances come from ``json.loads(..., parse_float=Decimal)``, so ``number`` accepts
``int`` and ``Decimal`` (never ``bool``).
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Any

ANNOTATIONS = frozenset(
    {"title", "description", "default", "examples", "$schema", "$id", "$comment", "format"}
)
ASSERTIONS = frozenset(
    {
        "type",
        "properties",
        "required",
        "items",
        "anyOf",
        "oneOf",
        "allOf",
        "enum",
        "const",
        "additionalProperties",
        "$ref",
        "$defs",
        "definitions",
        "minItems",
        "maxItems",
        "minLength",
        "maxLength",
    }
)


def _type_ok(name: str, v: Any) -> bool:
    if name == "null":
        return v is None
    if name == "boolean":
        return isinstance(v, bool)
    if name == "string":
        return isinstance(v, str)
    if name == "integer":
        return (isinstance(v, int) and not isinstance(v, bool)) or (
            isinstance(v, Decimal) and v.is_finite() and v == v.to_integral_value()
        )
    if name == "number":
        return (isinstance(v, (int, Decimal, float)) and not isinstance(v, bool)) and (
            not isinstance(v, Decimal) or v.is_finite()
        )
    if name == "array":
        return isinstance(v, list)
    if name == "object":
        return isinstance(v, dict)
    raise ValueError(f"unsupported JSON Schema type {name!r}")


def _resolve(root: Mapping[str, Any], ref: str) -> Mapping[str, Any]:
    if not ref.startswith("#/"):
        raise ValueError(f"only local $ref is supported: {ref!r}")
    node: Any = root
    for part in ref[2:].split("/"):
        node = node[part.replace("~1", "/").replace("~0", "~")]
    if not isinstance(node, Mapping):
        raise ValueError(f"$ref {ref!r} does not point to a schema")
    return node


def _validate(root: Mapping[str, Any], s: Mapping[str, Any] | bool, v: Any, path: str) -> list[str]:
    if s is True:
        return []
    if s is False:
        return [f"{path}: not allowed"]
    assert isinstance(s, Mapping)
    errs: list[str] = []
    if "$ref" in s:
        errs += _validate(root, _resolve(root, str(s["$ref"])), v, path)
    if "type" in s:
        types = s["type"] if isinstance(s["type"], list) else [s["type"]]
        if not any(_type_ok(str(t), v) for t in types):
            return [*errs, f"{path}: expected {'|'.join(map(str, types))}"]
    if "enum" in s and v not in s["enum"]:
        errs.append(f"{path}: not one of the enumerated values")
    if "const" in s and v != s["const"]:
        errs.append(f"{path}: not the constant value")
    for sub in s.get("allOf", []):
        errs += _validate(root, sub, v, path)
    if "anyOf" in s and not any(not _validate(root, sub, v, path) for sub in s["anyOf"]):
        errs.append(f"{path}: matches none of anyOf")
    if "oneOf" in s and sum(not _validate(root, sub, v, path) for sub in s["oneOf"]) != 1:
        errs.append(f"{path}: must match exactly one of oneOf")
    if isinstance(v, str):
        if "minLength" in s and len(v) < int(s["minLength"]):
            errs.append(f"{path}: shorter than minLength")
        if "maxLength" in s and len(v) > int(s["maxLength"]):
            errs.append(f"{path}: longer than maxLength")
    if isinstance(v, list):
        if "minItems" in s and len(v) < int(s["minItems"]):
            errs.append(f"{path}: fewer than minItems")
        if "maxItems" in s and len(v) > int(s["maxItems"]):
            errs.append(f"{path}: more than maxItems")
        if "items" in s:
            for i, item in enumerate(v):
                errs += _validate(root, s["items"], item, f"{path}[{i}]")
    if isinstance(v, dict):
        props: Mapping[str, Any] = s.get("properties", {})
        for key in s.get("required", []):
            if key not in v:
                errs.append(f"{path}: missing required {key!r}")
        for key, item in v.items():
            if key in props:
                errs += _validate(root, props[key], item, f"{path}.{key}")
            elif "additionalProperties" in s:
                errs += _validate(root, s["additionalProperties"], item, f"{path}.{key}")
    return errs


def validate_instance(schema: Mapping[str, Any], instance: Any) -> list[str]:
    """Violations of ``schema`` by ``instance`` (empty list = valid)."""
    return _validate(schema, schema, instance, "$")


def unsupported_keywords(schema: Any) -> list[str]:
    """Keywords this validator would not enforce (checked at freeze; must be empty)."""
    found: set[str] = set()

    def walk(node: Any, in_props: bool = False) -> None:
        if isinstance(node, list):
            for x in node:
                walk(x)
            return
        if not isinstance(node, Mapping):
            return
        for key, val in node.items():
            if in_props:  # keys of properties/$defs are names, not keywords
                walk(val)
                continue
            if key not in ASSERTIONS and key not in ANNOTATIONS:
                found.add(key)
            walk(val, in_props=key in ("properties", "$defs", "definitions"))

    walk(schema)
    return sorted(found)
