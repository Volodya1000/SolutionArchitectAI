from dataclasses import fields, is_dataclass


def require_immutable(value: object) -> None:
    if isinstance(value, (list, dict, set, bytearray)):
        raise ValueError("A validated snapshot cannot contain mutable values")
    if isinstance(value, tuple | frozenset):
        for item in value:
            require_immutable(item)
        return
    if not is_dataclass(value) or isinstance(value, type):
        return
    for field in fields(value):
        require_immutable(getattr(value, field.name))
