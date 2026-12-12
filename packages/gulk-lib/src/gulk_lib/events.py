import msgspec

from gulk_lib.cards import Card, CardId
from gulk_lib.game_state import GameConfig
from gulk_lib.player_id import PlayerId


class NewGame(msgspec.Struct, tag_field="type", tag="new_game"):
    game_config: GameConfig


class Deal(msgspec.Struct, tag_field="type", tag="deal"):
    shuffled_deck: list[Card]
    dealer_id: PlayerId
    cards_per_player: int
    deal_trump: bool


class Bid(msgspec.Struct, tag_field="type", tag="bid"):
    player_id: PlayerId
    num_tricks: int


class PlayCard(msgspec.Struct, tag_field="type", tag="play_card"):
    player_id: PlayerId
    card_id: CardId


GameEvent = NewGame | Deal | Bid | PlayCard
