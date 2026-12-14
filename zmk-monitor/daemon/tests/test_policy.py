import unittest

from zmkmon.hostlink import CommandOp
from zmkmon.policy import AutoGameLayer, Inputs, LayerCommand

GAME = 3  # the adjust layer of the fake keymap
ACT = CommandOp.ACTIVATE
DEACT = CommandOp.DEACTIVATE


def inputs(
    *,
    focus: bool = False,
    enabled: bool = True,
    game: int | None = GAME,
    connected: bool = True,
    hostlink: bool = True,
    active: set[int] | None = None,
) -> Inputs:
    return Inputs(
        focus_game=focus,
        enabled=enabled,
        game_layer=game,
        connected=connected,
        hostlink=hostlink,
        active_ids=frozenset(active) if active is not None else None,
    )


def activate(layer: int = GAME) -> LayerCommand:
    return LayerCommand(ACT, layer)


def deactivate(layer: int = GAME) -> LayerCommand:
    return LayerCommand(DEACT, layer)


class AutoGameLayerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.auto = AutoGameLayer()

    def test_game_focus_activates_the_game_layer(self) -> None:
        self.assertEqual(self.auto.evaluate(inputs(focus=True, active=set())), [activate()])
        self.assertTrue(self.auto.auto_activated)

    def test_layer_already_active_in_the_feed_is_not_sent_again(self) -> None:
        self.assertEqual(self.auto.evaluate(inputs(focus=True, active={GAME})), [])
        self.assertTrue(self.auto.auto_activated)

    def test_unknown_feed_value_still_activates(self) -> None:
        self.assertEqual(self.auto.evaluate(inputs(focus=True, active=None)), [activate()])

    def test_leaving_the_game_deactivates_the_layer(self) -> None:
        self.auto.evaluate(inputs(focus=True, active=set()))
        self.assertEqual(self.auto.evaluate(inputs(focus=False, active={GAME})), [deactivate()])
        self.assertFalse(self.auto.auto_activated)

    def test_repeated_evaluation_with_the_same_inputs_sends_nothing(self) -> None:
        self.auto.evaluate(inputs(focus=True, active=set()))
        self.assertEqual(self.auto.evaluate(inputs(focus=True, active=set())), [])
        self.assertEqual(self.auto.evaluate(inputs(focus=True, active={GAME})), [])

    def test_alt_tab_game_browser_game_switches_the_layer_each_time(self) -> None:
        self.assertEqual(self.auto.evaluate(inputs(focus=True, active=set())), [activate()])
        self.assertEqual(self.auto.evaluate(inputs(focus=False, active={GAME})), [deactivate()])
        self.assertEqual(self.auto.evaluate(inputs(focus=True, active=set())), [activate()])

    def test_feed_lag_does_not_stop_the_release(self) -> None:
        # The feed has not shown the activation yet when the focus leaves the game.
        self.assertEqual(self.auto.evaluate(inputs(focus=True, active=set())), [activate()])
        self.assertEqual(self.auto.evaluate(inputs(focus=False, active=set())), [deactivate()])
        self.assertFalse(self.auto.auto_activated)

    def test_plain_focus_never_touches_a_layer_the_user_turned_on(self) -> None:
        self.assertEqual(self.auto.evaluate(inputs(focus=False, active={GAME})), [])
        self.assertEqual(self.auto.evaluate(inputs(focus=False, active=set())), [])
        self.assertFalse(self.auto.auto_activated)

    def test_game_focus_takes_over_a_layer_the_feed_already_shows(self) -> None:
        self.assertEqual(self.auto.evaluate(inputs(focus=True, active={GAME})), [])
        self.assertEqual(self.auto.evaluate(inputs(focus=False, active={GAME})), [deactivate()])

    def test_switch_off_while_auto_activated_deactivates(self) -> None:
        self.auto.evaluate(inputs(focus=True, active=set()))
        self.assertEqual(self.auto.evaluate(inputs(focus=True, enabled=False, active={GAME})), [deactivate()])
        self.assertEqual(self.auto.evaluate(inputs(focus=True, enabled=False, active=set())), [])

    def test_switch_off_without_auto_activation_sends_nothing(self) -> None:
        self.assertEqual(self.auto.evaluate(inputs(focus=False, enabled=False, active={GAME})), [])

    def test_switch_off_with_game_focus_sends_nothing(self) -> None:
        self.assertEqual(self.auto.evaluate(inputs(focus=True, enabled=False, active=set())), [])
        self.assertFalse(self.auto.auto_activated)

    def test_switch_on_while_game_has_focus_activates(self) -> None:
        self.assertEqual(self.auto.evaluate(inputs(focus=True, enabled=False, active=set())), [])
        self.assertEqual(self.auto.evaluate(inputs(focus=True, enabled=True, active=set())), [activate()])

    def test_disconnected_keyboard_gets_no_command(self) -> None:
        self.assertEqual(self.auto.evaluate(inputs(focus=True, connected=False)), [])
        self.assertFalse(self.auto.auto_activated)

    def test_reconnect_with_game_focus_activates_again(self) -> None:
        self.auto.evaluate(inputs(focus=True, active=set()))
        self.assertEqual(self.auto.evaluate(inputs(focus=True, connected=False)), [])
        self.assertEqual(self.auto.evaluate(inputs(focus=True, active=set())), [activate()])

    def test_reconnect_keeps_a_layer_the_keyboard_still_has(self) -> None:
        self.auto.evaluate(inputs(focus=True, active=set()))
        self.assertEqual(self.auto.evaluate(inputs(focus=True, connected=False)), [])
        self.assertEqual(self.auto.evaluate(inputs(focus=True, active={GAME})), [])

    def test_reconnect_with_browser_focus_releases_the_layer(self) -> None:
        self.auto.evaluate(inputs(focus=True, active=set()))
        self.assertEqual(self.auto.evaluate(inputs(focus=False, connected=False)), [])
        self.assertTrue(self.auto.auto_activated, "the release waits for the link")
        self.assertEqual(self.auto.evaluate(inputs(focus=False, active={GAME})), [deactivate()])
        self.assertFalse(self.auto.auto_activated)

    def test_missing_hostlink_sends_nothing(self) -> None:
        self.assertEqual(self.auto.evaluate(inputs(focus=True, hostlink=False)), [])
        self.assertEqual(self.auto.evaluate(inputs(focus=True, hostlink=True, active=set())), [activate()])

    def test_game_layer_change_while_active_moves_the_layer(self) -> None:
        self.auto.evaluate(inputs(focus=True, active=set()))
        self.assertEqual(
            self.auto.evaluate(inputs(focus=True, game=1, active={GAME})),
            [deactivate(GAME), activate(1)],
        )
        self.assertTrue(self.auto.auto_activated)

    def test_game_layer_change_without_game_focus_sends_nothing(self) -> None:
        self.assertEqual(self.auto.evaluate(inputs(focus=False, game=1, active={GAME})), [])

    def test_no_game_layer_means_no_activation(self) -> None:
        self.assertEqual(self.auto.evaluate(inputs(focus=True, game=None, active=set())), [])
        self.assertFalse(self.auto.auto_activated)

    def test_unknown_game_layer_keeps_the_layer_while_the_game_has_focus(self) -> None:
        # After a reconnect the keymap is not read yet: the game layer is None, not missing.
        self.auto.evaluate(inputs(focus=True, active=set()))
        self.assertEqual(self.auto.evaluate(inputs(focus=True, game=None, active={GAME})), [])
        self.assertTrue(self.auto.auto_activated)
        self.assertEqual(self.auto.evaluate(inputs(focus=True, active={GAME})), [])

    def test_unknown_game_layer_is_released_when_the_focus_leaves(self) -> None:
        self.auto.evaluate(inputs(focus=True, active=set()))
        self.assertEqual(self.auto.evaluate(inputs(focus=True, game=None, active={GAME})), [])
        self.assertEqual(self.auto.evaluate(inputs(focus=False, game=None, active={GAME})), [deactivate()])
        self.assertFalse(self.auto.auto_activated)

    def test_game_layer_removed_from_the_keymap_is_released_when_the_focus_leaves(self) -> None:
        self.auto.evaluate(inputs(focus=True, active=set()))
        self.assertEqual(self.auto.evaluate(inputs(focus=False, game=None, active={GAME})), [deactivate()])

    def test_layer_id_that_the_command_cannot_carry_is_never_sent(self) -> None:
        self.assertEqual(self.auto.evaluate(inputs(focus=True, game=300, active=set())), [])
        self.assertFalse(self.auto.auto_activated)

    def test_layer_id_255_is_the_largest_sent(self) -> None:
        self.assertEqual(self.auto.evaluate(inputs(focus=True, game=255, active=set())), [activate(255)])


if __name__ == "__main__":
    unittest.main()
