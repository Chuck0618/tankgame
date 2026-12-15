"""Policy gates for player-supplied strategy code.

The C++ server applies a coarse text pre-screen when code is saved; this
module is the strict client-side gate: static AST validation plus a
sanitized execution namespace. Strategy code is untrusted data, never a
trusted program.
"""
from __future__ import annotations

import ast
import builtins

ALLOWED_MODULES = {
    "math", "heapq", "itertools", "functools", "random", "statistics",
    "collections", "copy", "json", "time",
}
FORBIDDEN_BUILTINS = {
    "eval", "exec", "compile", "open", "input", "breakpoint",
    "globals", "locals", "vars", "__import__", "exit", "quit", "help",
}
FORBIDDEN_NAMES = FORBIDDEN_BUILTINS | {"__builtins__", "builtins"}


class StrategyPolicyError(ValueError):
    """Raised when player code fails the sandbox policy."""


def validate_strategy_code(code: str) -> None:
    """Raise StrategyPolicyError (or SyntaxError) when code is not allowed."""
    tree = ast.parse(code, filename="<strategy>", mode="exec")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.split(".")[0] not in ALLOWED_MODULES:
                    raise StrategyPolicyError(f"module '{alias.name}' is not allowed")
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] not in ALLOWED_MODULES:
                raise StrategyPolicyError(f"module '{node.module}' is not allowed")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr.endswith("__"):
                raise StrategyPolicyError(f"dunder attribute '{node.attr}' is not allowed")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.name.startswith("__") and node.name.endswith("__"):
                raise StrategyPolicyError(f"dunder definition '{node.name}' is not allowed")
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            raise StrategyPolicyError(f"'{node.id}' is not allowed in strategy code")


def _dunder_guard(func):
    """Block getattr/setattr/delattr access to dunder attributes."""

    def wrapper(obj, name, *args, **kwargs):
        if isinstance(name, str) and name.startswith("__") and name.endswith("__"):
            raise StrategyPolicyError(f"dunder attribute '{name}' is not allowed")
        return func(obj, name, *args, **kwargs)

    return wrapper


SAFE_BUILTINS = {
    name: value for name, value in vars(builtins).items()
    if name not in FORBIDDEN_BUILTINS
}


def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
    """Import hook for allowed modules only (import statements inside strategies)."""
    if level != 0 or name.split(".")[0] not in ALLOWED_MODULES:
        raise StrategyPolicyError(f"module '{name}' is not allowed")
    return builtins.__import__(name, globals, locals, fromlist, level)


SAFE_BUILTINS.update(
    __import__=_safe_import,
    getattr=_dunder_guard(builtins.getattr),
    setattr=_dunder_guard(builtins.setattr),
    delattr=_dunder_guard(builtins.delattr),
)
