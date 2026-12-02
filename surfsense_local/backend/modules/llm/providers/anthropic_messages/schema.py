"""A JSON schema as the Messages API's structured output accepts it.

The API refuses an object schema that leaves `additionalProperties` open.
Studio's schemas are written for llama.cpp's grammar, which does not care, so
the closed form is added here and the caller's schema is left as it was.
"""


def for_messages(schema: dict) -> dict:
    """A copy of `schema` with every object closed to unlisted properties."""
    return _closed(schema)


def _closed(node: object) -> object:
    if isinstance(node, list):
        return [_closed(item) for item in node]
    if not isinstance(node, dict):
        return node
    closed = {key: _closed(value) for key, value in node.items()}
    if _is_object(closed) and "additionalProperties" not in closed:
        closed["additionalProperties"] = False
    return closed


def _is_object(node: dict) -> bool:
    kind = node.get("type")
    return kind == "object" or (isinstance(kind, list) and "object" in kind)
