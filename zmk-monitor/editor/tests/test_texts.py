import unittest

from zmkeditor import texts
from zmkeditor.texts import BusError


class ClassifyTest(unittest.TestCase):
    def test_missing_daemon(self) -> None:
        problem = texts.classify(BusError("org.freedesktop.DBus.Error.ServiceUnknown", "no owner"))
        self.assertEqual(problem.status, texts.DAEMON_MISSING)
        self.assertIn("python3 -m zmkmon", problem.text)

    def test_no_reply_is_a_slow_daemon_not_a_missing_one(self) -> None:
        problem = texts.classify(BusError("org.freedesktop.DBus.Error.NoReply", "timed out"))
        self.assertEqual(problem.status, texts.ERROR)
        self.assertIn("did not answer in time", problem.text)

    def test_not_connected(self) -> None:
        problem = texts.classify(BusError(texts.ERROR_NAME, "NOT_CONNECTED: no keyboard is connected"))
        self.assertEqual(problem.status, texts.NOT_CONNECTED)

    def test_device_refused_shows_the_daemon_text(self) -> None:
        problem = texts.classify(BusError(texts.ERROR_NAME, "DEVICE_REFUSED: 7"))
        self.assertEqual(problem.status, texts.ERROR)
        self.assertEqual(problem.text, "The keyboard refused the change: 7")

    def test_other_error_keeps_its_message(self) -> None:
        problem = texts.classify(BusError("org.example.Odd", "something odd"))
        self.assertEqual((problem.status, problem.text), (texts.ERROR, "something odd"))

    def test_status_titles(self) -> None:
        self.assertEqual(texts.status_title(texts.DAEMON_MISSING), "Daemon not running")
        self.assertEqual(texts.status_title(texts.NOT_CONNECTED), "Keyboard not connected")
        self.assertEqual(texts.status_title(texts.READY), "")


if __name__ == "__main__":
    unittest.main()
