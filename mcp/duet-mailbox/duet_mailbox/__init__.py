"""Duet mailbox (specs/023-duet-mailbox). Python 3.9, stdlib only: hook.py and duetctl.py import this package."""

VERSION = "1.0.0"
PROTOCOL_VERSION = 1
# The mailbox accepts the current hook protocol and the one before it (FR-032): on the first bump, the previous
# version joins this tuple: a waiter started before an update runs the old hook.py for up to a day.
SUPPORTED_PROTOCOLS = (1,)
