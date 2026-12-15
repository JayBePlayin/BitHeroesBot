"""Every call to the game client fits the real client. The other tests use stand-ins that accept any arguments, so a wrong
call would pass them and fail only in the middle of a session."""

import ast
import glob
import inspect
import os

from bitbot.game.client import GameClient

SOURCE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bitbot")


def calls_to_the_client():
    """(where, method name, count of positional arguments, names of the others) of each `client.method(...)`."""
    for path in glob.glob(os.path.join(SOURCE, "**", "*.py"), recursive=True):
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        own = "self" if os.path.basename(path) == "client.py" else None
        for call in ast.walk(tree):
            if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)):
                continue
            owner = call.func.value
            name = owner.attr if isinstance(owner, ast.Attribute) else owner.id if isinstance(owner, ast.Name) else None
            if name not in ("client", own) or name is None:
                continue
            if any(isinstance(a, ast.Starred) for a in call.args) or any(k.arg is None for k in call.keywords):
                continue
            yield f"{os.path.basename(path)}:{call.lineno}", call.func.attr, len(call.args), [k.arg for k in call.keywords]


def test_every_call_to_the_client_fits_it():
    wrong, checked = [], 0
    for where, method, positional, named in calls_to_the_client():
        function = getattr(GameClient, method, None)
        if not inspect.isfunction(function):
            continue
        checked += 1
        try:
            inspect.signature(function).bind(None, *[None] * positional, **dict.fromkeys(named))
        except TypeError as error:
            wrong.append(f"{where} {method}: {error}")
    assert checked > 100
    assert wrong == []
