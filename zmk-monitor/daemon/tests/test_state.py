import json
import unittest

from zmkmon.state import StateBoard

from .fakes import FakeScheduler


class StateBoardTest(unittest.TestCase):
    def setUp(self) -> None:
        self.scheduler = FakeScheduler()
        self.signals: list[str] = []
        self.board = StateBoard(self.scheduler, on_change=self.signals.append, wait_timeout=20.0)

    def test_first_update_sets_seq_to_one(self) -> None:
        self.assertTrue(self.board.update({"connected": False}))
        self.assertEqual(self.board.seq, 1)
        self.assertEqual(json.loads(self.board.current_text()), {"seq": 1, "connected": False})
        self.assertEqual(len(self.signals), 1)

    def test_unchanged_body_does_not_bump_seq_or_signal(self) -> None:
        self.board.update({"connected": True})
        self.assertFalse(self.board.update({"connected": True}))
        self.assertEqual(self.board.seq, 1)
        self.assertEqual(len(self.signals), 1)

    def test_wait_with_older_seq_replies_at_once(self) -> None:
        self.board.update({"connected": True})
        self.board.update({"connected": False})
        replies: list[str] = []
        self.board.wait(1, replies.append)
        self.assertEqual(len(replies), 1)
        self.assertEqual(json.loads(replies[0])["seq"], 2)
        self.assertEqual(self.scheduler.live_delays(), [])

    def test_wait_at_current_seq_is_answered_by_the_next_change(self) -> None:
        self.board.update({"connected": True})
        replies: list[str] = []
        self.board.wait(1, replies.append)
        self.assertEqual(replies, [])
        self.assertEqual(self.scheduler.live_delays(), [20.0])
        self.board.update({"connected": False})
        self.assertEqual(len(replies), 1)
        self.assertEqual(json.loads(replies[0]), {"seq": 2, "connected": False})
        self.assertEqual(self.scheduler.live_delays(), [])

    def test_timeout_replies_with_the_unchanged_state(self) -> None:
        self.board.update({"connected": True})
        replies: list[str] = []
        self.board.wait(1, replies.append)
        self.scheduler.fire_all()
        self.assertEqual(json.loads(replies[0]), {"seq": 1, "connected": True})
        self.board.update({"connected": False})
        self.assertEqual(len(replies), 1)  # answered once only

    def test_every_waiter_is_answered_once(self) -> None:
        self.board.update({"n": 0})
        first: list[str] = []
        second: list[str] = []
        self.board.wait(1, first.append)
        self.board.wait(1, second.append)
        self.board.update({"n": 1})
        self.board.update({"n": 2})
        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 1)
        self.assertEqual(json.loads(first[0])["seq"], 2)

    def test_seq_argument_ahead_of_the_daemon_waits_for_a_change(self) -> None:
        self.board.update({"n": 0})
        replies: list[str] = []
        self.board.wait(50, replies.append)
        self.assertEqual(replies, [])
        self.board.update({"n": 1})
        self.assertEqual(len(replies), 1)

    def test_a_failing_reply_does_not_stop_the_others(self) -> None:
        self.board.update({"n": 0})

        def broken(_: str) -> None:
            raise RuntimeError("client went away")

        good: list[str] = []
        self.board.wait(1, broken)
        self.board.wait(1, good.append)
        self.board.update({"n": 1})
        self.assertEqual(len(good), 1)


if __name__ == "__main__":
    unittest.main()
