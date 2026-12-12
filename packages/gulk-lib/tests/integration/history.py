import dataclasses
import functools
from collections.abc import Sequence
from copy import deepcopy
from dataclasses import dataclass
from pprint import pformat
from typing import cast

import msgspec

from gulk_lib.apply_event import apply_event
from gulk_lib.events import GameEvent
from gulk_lib.game_state import GameState


@dataclass
class Step:
    event: GameEvent
    state: GameState


def apply_events(state: GameState, events: Sequence[GameEvent]) -> list[Step]:
    """Apply `events` to `state` in sequence, recording a snapshot of the
    resulting state after each one.

    `apply_event` mutates `state` in place and returns nothing, so each
    snapshot is a deep copy taken right after applying its event -- otherwise
    every recorded step would just alias the same, final, mutated state.
    """
    history: list[Step] = []
    for event in events:
        apply_event(state, event)
        history.append(Step(event, deepcopy(state)))
    return history


# The engine's event and card classes are `msgspec.Struct`s, but `pprint` only
# wraps dataclasses and builtins: it prints a Struct as its one-line `repr`. Left
# alone, that would put each event (e.g. a whole `Deal`) on a single line and
# reformat the golden files. `_for_pprint` swaps every Struct for a dataclass
# proxy with the same class name and fields, so `pprint` wraps it exactly as it
# did when these classes were dataclasses, and the golden files are unchanged.
@functools.cache
def _proxy(cls: type[msgspec.Struct]) -> type:
    """A dataclass with the same name and fields as `cls`, so pprint wraps it
    (pprint only knows how to wrap dataclasses, not Structs)."""
    return dataclasses.make_dataclass(
        cls.__name__, [f.name for f in msgspec.structs.fields(cls)]
    )


def _for_pprint(obj: object) -> object:
    """Recursively replace Structs in `obj` with equivalent dataclass proxies."""
    if isinstance(obj, msgspec.Struct):
        return _proxy(type(obj))(
            *(_for_pprint(getattr(obj, f)) for f in obj.__struct_fields__)
        )
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return dataclasses.replace(
            obj,
            **{
                f.name: _for_pprint(getattr(obj, f.name))
                for f in dataclasses.fields(obj)
                if f.init
            },
        )
    if isinstance(obj, list):
        return [_for_pprint(x) for x in cast("list[object]", obj)]
    if isinstance(obj, tuple):
        return tuple(_for_pprint(x) for x in cast("tuple[object, ...]", obj))
    if isinstance(obj, set):
        return {_for_pprint(x) for x in cast("set[object]", obj)}
    if isinstance(obj, dict):
        items = cast("dict[object, object]", obj).items()
        return {_for_pprint(k): _for_pprint(v) for k, v in items}
    return obj


def format_history(history: list[Step]) -> str:
    return "\n\n".join(
        f"{pformat(_for_pprint(step.event))}\n->\n{pformat(_for_pprint(step.state))}"
        for step in history
    )
