"""Auto game layer: the state machine that turns focus changes into layer commands.

Pure code. evaluate() gets the current inputs and returns the commands to send. The caller sends them.

The switch owns only the layer it turned on (auto_activated). It never turns off a layer that
the user turned on. Transitions:
- A new "wanted" state (focus is a game, switch on, keyboard connected, hostlink up, game layer known)
  activates the game layer. "Wanted" is an edge: it starts, the game layer changes, or the keyboard
  connects again. The layer is not sent again while the feed already lists it as active.
- Leaving the wanted state (focus leaves the game, switch off, keyboard gone, game layer changed)
  deactivates the layer that the switch turned on. Without a keyboard link, the release waits.
- While a game has focus and the keymap does not name the game layer yet (game layer None), the
  layer that the switch turned on is kept. The keymap is read again after each reconnect.
"""

from dataclasses import dataclass

from .hostlink import MAX_COMMAND_LAYER, CommandOp


@dataclass(frozen=True)
class Inputs:
    focus_game: bool
    enabled: bool
    game_layer: int | None
    connected: bool
    hostlink: bool
    active_ids: frozenset[int] | None = None  # None: the feed has not sent a value yet


@dataclass(frozen=True)
class LayerCommand:
    op: CommandOp
    layer_id: int


class AutoGameLayer:
    def __init__(self) -> None:
        self.auto_activated = False
        self._layer: int | None = None  # the layer that the switch turned on
        self._was_wanted = False
        self._was_game_layer: int | None = None

    def evaluate(self, inputs: Inputs) -> list[LayerCommand]:
        game = _usable_layer(inputs.game_layer)
        can_send = inputs.connected and inputs.hostlink
        wanted = can_send and inputs.focus_game and inputs.enabled and game is not None
        edge = not self._was_wanted or game != self._was_game_layer
        self._was_wanted = wanted
        self._was_game_layer = game

        # The game layer is unknown until the keymap is read (after a reconnect). While a game
        # has focus, the held layer stays on until the keymap names the game layer again.
        pending = can_send and inputs.focus_game and inputs.enabled and inputs.game_layer is None
        held = self.auto_activated and ((wanted and self._layer == game) or pending)
        commands: list[LayerCommand] = []
        if self.auto_activated and self._layer is not None and not held and can_send:
            commands.append(LayerCommand(CommandOp.DEACTIVATE, self._layer))
            self.auto_activated = False
            self._layer = None

        if wanted and edge and game is not None:
            if inputs.active_ids is None or game not in inputs.active_ids:
                commands.append(LayerCommand(CommandOp.ACTIVATE, game))
            self.auto_activated = True
            self._layer = game
        return commands


def _usable_layer(layer_id: int | None) -> int | None:
    """A layer id the COMMAND frame can carry. Other ids are never sent."""
    if layer_id is None or not 0 <= layer_id <= MAX_COMMAND_LAYER:
        return None
    return layer_id
