from copy import deepcopy
from random import Random

import msgspec
import pytest
from inline_snapshot import snapshot

from gulk_lib.apply_event import apply_event
from gulk_lib.build_deck import build_deck
from gulk_lib.cards import CardId, Joker, SuitedCard
from gulk_lib.codec import decode_event, decode_state, encode_event, encode_state
from gulk_lib.events import GameEvent, NewGame
from gulk_lib.game_config import GameConfig, Player
from gulk_lib.game_state import GameState
from gulk_lib.player_id import PlayerId
from gulk_lib.shuffle_deck import shuffle_deck
from tests.factories import make_bid, make_deal, make_play_card, make_player


def _players() -> list[Player]:
    return [make_player(1), make_player(2), make_player(3), make_player(4)]


@pytest.mark.parametrize(
    "event",
    [
        NewGame(GameConfig(_players(), jokers=2)),
        make_deal(build_deck(2), dealer_id=1, cards_per_player=3, deal_trump=True),
        make_bid(player_id=2, num_tricks=0),
        make_play_card(player_id=3, card_id=17),
    ],
)
def test_event_round_trip(event: GameEvent):
    assert decode_event(encode_event(event)) == event


def test_full_deck_round_trip():
    deck = build_deck(1)
    event = make_deal(deck, dealer_id=1, cards_per_player=13, deal_trump=False)
    decoded = decode_event(encode_event(event))
    assert decoded == event
    assert len([c for c in deck if isinstance(c, SuitedCard)]) == 52
    assert any(isinstance(c, Joker) for c in deck)


def test_deal_wire_shape():
    deck = [
        SuitedCard(CardId(0), 10, "♠"),
        SuitedCard(CardId(1), "Q", "♥"),
        SuitedCard(CardId(2), 2, "♦"),
        SuitedCard(CardId(3), "A", "♣"),
        Joker(CardId(4)),
    ]
    event = make_deal(deck, dealer_id=1, cards_per_player=2, deal_trump=True)
    assert encode_event(event) == snapshot(
        b'{"type":"deal","shuffled_deck":[{"kind":"suited","id":0,"rank":"10","suit":"S"},{"kind":"suited","id":1,"rank":"Q","suit":"H"},{"kind":"suited","id":2,"rank":"2","suit":"D"},{"kind":"suited","id":3,"rank":"A","suit":"C"},{"kind":"joker","id":4}],"dealer_id":"1","cards_per_player":2,"deal_trump":true}'
    )


def test_bid_wire_shape():
    assert encode_event(make_bid(player_id=2, num_tricks=3)) == snapshot(
        b'{"type":"bid","player_id":"2","num_tricks":3}'
    )


def test_play_card_wire_shape():
    assert encode_event(make_play_card(player_id=2, card_id=5)) == snapshot(
        b'{"type":"play_card","player_id":"2","card_id":5}'
    )


def test_player_ids_resembling_suits_and_ranks_are_untouched():
    names = ["S", "H", "A", "10"]
    event = NewGame(GameConfig([Player(PlayerId(n), n) for n in names], jokers=0))
    encoded = encode_event(event)
    assert decode_event(encoded) == event
    assert encoded == snapshot(
        b'{"type":"new_game","game_config":{"players":[{"id":"S","name":"S"},{"id":"H","name":"H"},{"id":"A","name":"A"},{"id":"10","name":"10"}],"jokers":0}}'
    )


def _states() -> list[GameState]:
    """Snapshots of a game's state at various points, built by applying events."""
    rng = Random(835975093)  # noqa: S311
    states = [GameState()]
    state = GameState()

    def step(*events: GameEvent):
        for event in events:
            apply_event(state, event)
        states.append(deepcopy(state))

    step(NewGame(GameConfig(_players(), jokers=0)))
    step(
        make_deal(
            shuffle_deck(build_deck(0), rng),
            dealer_id=1,
            cards_per_player=1,
            deal_trump=True,
        ),
        make_bid(player_id=2, num_tricks=1),
        make_bid(player_id=3, num_tricks=1),
    )
    step(
        make_bid(player_id=4, num_tricks=0),
        make_bid(player_id=1, num_tricks=1),
        make_play_card(player_id=2, card_id=34),
        make_play_card(player_id=3, card_id=40),
        make_play_card(player_id=4, card_id=31),
        make_play_card(player_id=1, card_id=11),
    )
    step(
        make_deal(
            shuffle_deck(build_deck(0), rng),
            dealer_id=2,
            cards_per_player=2,
            deal_trump=True,
        ),
        make_bid(player_id=3, num_tricks=1),
        make_bid(player_id=4, num_tricks=0),
        make_bid(player_id=1, num_tricks=1),
        make_bid(player_id=2, num_tricks=1),
        make_play_card(player_id=3, card_id=30),
        make_play_card(player_id=4, card_id=45),
        make_play_card(player_id=1, card_id=34),
        make_play_card(player_id=2, card_id=40),
        make_play_card(player_id=1, card_id=1),
    )
    return states


def test_state_round_trip():
    states = _states()
    # Sanity-check that the interesting shapes are covered.
    after_first_hand, mid_hand = states[3], states[4]
    assert after_first_hand.hand_state is None
    assert after_first_hand.scores
    assert mid_hand.hand_state is not None
    assert mid_hand.hand_state.trump is not None
    assert mid_hand.hand_state.current_trick
    assert mid_hand.hand_state.finished_tricks
    assert mid_hand.hand_state.player_bids

    for state in states:
        assert decode_state(encode_state(state)) == state


@pytest.mark.parametrize(
    "data",
    [
        # Unknown event tag: "nope" isn't one of the GameEvent `type` values.
        b'{"type":"nope","player_id":"2","num_tricks":3}',
        # Unknown suit letter: only S/H/D/C are valid.
        b'{"type":"deal","shuffled_deck":[{"kind":"suited","id":0,"rank":"10","suit":"X"}],"dealer_id":"1","cards_per_player":1,"deal_trump":true}',
        # Out-of-range rank: "11" isn't one of "2".."10", "J", "Q", "K", "A".
        b'{"type":"deal","shuffled_deck":[{"kind":"suited","id":0,"rank":"11","suit":"S"}],"dealer_id":"1","cards_per_player":1,"deal_trump":true}',
        # Wrong type: the wire format requires string ranks ("10", not 10).
        b'{"type":"deal","shuffled_deck":[{"kind":"suited","id":0,"rank":10,"suit":"S"}],"dealer_id":"1","cards_per_player":1,"deal_trump":true}',
    ],
)
def test_decode_rejects_invalid_input(data: bytes):
    with pytest.raises(msgspec.ValidationError):
        decode_event(data)
