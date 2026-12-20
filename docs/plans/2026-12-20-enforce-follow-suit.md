# Plan: enforce follow-suit in `apply_event` (issue #3)

## Context

`apply_event`'s `PlayCard` branch (`packages/gulk-lib/src/gulk_lib/apply_event.py:68`) has a standing TODO. Any card in hand is accepted, so follow-suit is not enforced. Issue #2 is done and added `get_legal_cards(hand, current_trick)` in `gulk_lib/legal_actions.py`. This change wires that function in and removes the duplicate `legal_cards` from `scripts/random_game.py`.

Decisions already settled in the issue thread:
- Illegal plays raise a **real exception**, not a bare `assert`. Asserts are stripped under `python -O`, and the future `gulk-server` must catch this error and turn it into a wire error. @ryb73 confirmed this on 2026-12-19.
- `test_random_game` has no random-play loop. It replays a hardcoded event list, so the "update the integration test's loop" bullet only needs a check that the golden file still passes.

## Changes

### 1. New `packages/gulk-lib/src/gulk_lib/errors.py`
- Add `class IllegalMoveError(ValueError)` with a short docstring. It signals an event that is well-formed but illegal in the current state (for now, only a follow-suit violation).
- It subclasses `ValueError`, matching existing lib usage in `determine_trick_winner.py` and `legal_actions.py`. `gulk-server` can catch `IllegalMoveError` specifically.
- The name ends in `Error` to satisfy ruff's N818.
- Only follow-suit uses it for now. The existing "card not in hand", bid and config checks stay as `assert`, so the existing `pytest.raises(AssertionError)` tests are untouched. Converting those is out of scope.

### 2. `apply_event.py` (`PlayCard` branch)
- Delete the TODO and its `noqa`.
- Keep the existing lookup and the "card not in hand" assert first. Then add:
  ```python
  if card not in get_legal_cards(hand, current_trick):
      msg = f"{player_id} must follow suit; card {card_id} is not a legal play"
      raise IllegalMoveError(msg)
  ```
- Do this check **before** `hand.remove(card)` and `current_trick.append(...)`, so a rejected play leaves state unmutated. The server can then recover without a rollback.
- Compare with `card not in legal`, which relies on card equality. Cards are msgspec Structs with unique ids, so this is fine. If you prefer, compare ids: `card.id not in {c.id for c in legal}`.
- Imports: `from gulk_lib.errors import IllegalMoveError` and `from gulk_lib.legal_actions import get_legal_cards`. `legal_actions` does not import `apply_event`, so there is no cycle.

### 3. `scripts/random_game.py`
- Delete the local `legal_cards` (lines 53-73) and its `TODO(ryan)` comment.
- Add `from gulk_lib.legal_actions import get_legal_cards`. Change the call at line 156 to `get_legal_cards(hand, state.hand_state.current_trick)`.
- Remove the now-unused imports: `from gulk_lib.cards import Card, Joker, SuitedCard` and `Trick` from the `game_state` import.
- Behavior note: with `--jokers 0` the lists are identical and in the same order. Seeded `rng.choice` output is therefore unchanged. With jokers, the shared function always allows Jokers (a deliberate rule from #2), so seeded output may differ from before. This is expected.

### 4. Tests (`packages/gulk-lib/tests/test_apply_event.py`)
Add `PlayCard` tests next to the existing ones. Build hands explicitly with `SuitedCard` and `Joker` rather than relying on `build_deck` ordering. Import `IllegalMoveError`.
- Raises `IllegalMoveError` when the player holds the led suit but plays another suit. Also assert that the hand and `current_trick` are unchanged afterwards.
- Allows an off-suit card when the player is void in the led suit.
- Allows a Joker when the player holds the led suit.
- Allows any card when the led card is a Joker.
- Allows any card when leading (empty trick). The existing tests already cover this, so no new test is needed.

The existing play-card tests use all-clubs decks, so they should pass unchanged.

## Verification
From `packages/gulk-lib`:
- `make test`. In particular, confirm `tests/integration/test_integration.py::test_random_game` passes **unchanged**, with no snapshot update, as the issue requires. Also confirm the existing `test_apply_event.py` tests pass.
- `make coverage` and `make check` (lint, types). The new branch is covered by the new tests. Raise `COVERAGE_MIN` if coverage improved.
- From the repo root, run `uv run python scripts/random_game.py --seed 1` and `--jokers 2 --seed 1`. Both should finish a full game without `IllegalMoveError`. This confirms the generator and the enforced rule agree.

## Out of scope
- `gulk-server` validation and error translation (a later step).
- Converting other `apply_event` asserts to real exceptions.
- Changing `docs/plans/playable-ui.md`. Its `get_legal_cards(state, player)` signature differs from the implemented `(hand, current_trick)`. That is a doc nit and could be mentioned in the PR.
