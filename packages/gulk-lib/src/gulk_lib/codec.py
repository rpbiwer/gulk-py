"""JSON wire format for `GameEvent` and `GameState`.

`msgspec` handles the structure (tagged `Card`/`GameEvent` unions, plain dataclasses).
On top of that, suited cards are rewritten so the wire uses `S/H/D/C` suit letters and
string ranks (`"2"`..`"10"`, `"J"`, `"Q"`, `"K"`, `"A"`). This is done as an explicit
pass over `msgspec.to_builtins()` output, because `enc_hook`/`dec_hook` don't fire for
natively supported `int`/`str` values.
"""

from typing import cast

import msgspec

from gulk_lib.cards import RANKS, SUITS, CardSuit, Rank
from gulk_lib.events import GameEvent
from gulk_lib.game_state import GameState

_SUIT_TO_WIRE: dict[CardSuit, str] = {"♠": "S", "♥": "H", "♦": "D", "♣": "C"}
_SUIT_FROM_WIRE: dict[str, CardSuit] = {v: k for k, v in _SUIT_TO_WIRE.items()}
_RANK_FROM_WIRE: dict[str, Rank] = {str(rank): rank for rank in RANKS}

if set(_SUIT_TO_WIRE) != set(SUITS):  # pragma: no cover
    msg = "codec suit table is out of sync with cards.SUITS"
    raise AssertionError(msg)

_SUITED_TAG = "suited"


def _to_wire(node: object) -> object:
    # `to_builtins` keeps tuples (e.g. trick entries) as tuples.
    if isinstance(node, (list, tuple)):
        return [_to_wire(item) for item in cast("list[object]", node)]
    if isinstance(node, dict):
        node = {k: _to_wire(v) for k, v in cast("dict[str, object]", node).items()}
        if node.get("kind") == _SUITED_TAG:
            node["suit"] = _SUIT_TO_WIRE[cast("CardSuit", node["suit"])]
            node["rank"] = str(node["rank"])
        return node
    return node


def _from_wire(node: object) -> object:
    if isinstance(node, list):
        return [_from_wire(item) for item in cast("list[object]", node)]
    if isinstance(node, dict):
        node = {k: _from_wire(v) for k, v in cast("dict[str, object]", node).items()}
        if node.get("kind") == _SUITED_TAG:
            suit, rank = node.get("suit"), node.get("rank")
            if not isinstance(suit, str) or suit not in _SUIT_FROM_WIRE:
                msg = f"Invalid suit {suit!r}"
                raise msgspec.ValidationError(msg)
            if not isinstance(rank, str) or rank not in _RANK_FROM_WIRE:
                msg = f"Invalid rank {rank!r}"
                raise msgspec.ValidationError(msg)
            node["suit"] = _SUIT_FROM_WIRE[suit]
            node["rank"] = _RANK_FROM_WIRE[rank]
        return node
    return node


def _encode(value: object) -> bytes:
    return msgspec.json.encode(_to_wire(msgspec.to_builtins(value)))


def _decode[T](data: bytes | str, type_: type[T]) -> T:
    return msgspec.convert(_from_wire(msgspec.json.decode(data)), type_)


def encode_event(event: GameEvent) -> bytes:
    return _encode(event)


def decode_event(data: bytes | str) -> GameEvent:
    return _decode(data, cast("type[GameEvent]", GameEvent))


def encode_state(state: GameState) -> bytes:
    return _encode(state)


def decode_state(data: bytes | str) -> GameState:
    return _decode(data, GameState)
