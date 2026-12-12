"""Local availability checks shared by read-only status and usage collectors."""
import sys


# macOS reports this flag for cloud files that would download on open.
_SF_DATALESS = 0x40000000


def is_dataless(path):
    if sys.platform != "darwin":
        return False
    try:
        return bool(path.stat().st_flags & _SF_DATALESS)
    except (OSError, AttributeError):
        return False
