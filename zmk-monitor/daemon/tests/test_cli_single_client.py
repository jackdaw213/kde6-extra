import io
import unittest
from contextlib import redirect_stderr
from unittest import mock

from zmkmon import __main__ as cli


class SingleClientTest(unittest.TestCase):
    """The keyboard link takes one Studio client: dump and backup must not run beside the service."""

    def test_dump_refuses_while_the_service_runs_and_never_opens_bluez(self) -> None:
        with mock.patch.object(cli, "service_is_running", return_value=True), \
                mock.patch.object(cli, "BlueZMonitor") as bluez, self.assertLogs("zmkmon", "ERROR") as logs:
            code = cli.main(["dump"])
        self.assertEqual(code, 1)
        bluez.assert_not_called()
        self.assertIn("systemctl --user stop zmk-monitor", logs.output[0])

    def test_backup_refuses_while_the_service_runs(self) -> None:
        with mock.patch.object(cli, "service_is_running", return_value=True), \
                mock.patch.object(cli, "BlueZMonitor") as bluez, redirect_stderr(io.StringIO()):
            code = cli.main(["backup", "/nonexistent/x.json"])
        self.assertEqual(code, 1)
        bluez.assert_not_called()
