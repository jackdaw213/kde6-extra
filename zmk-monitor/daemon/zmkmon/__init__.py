"""zmkmond: talks to a ZMK keyboard over BlueZ and offers a session D-Bus API."""

import logging

__version__ = "0.1.0"

# Library code logs to the "zmkmon" logger. __main__ configures the output.
logging.getLogger(__name__).addHandler(logging.NullHandler())
