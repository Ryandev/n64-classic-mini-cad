"""FEM load case 4 in the gate: the tub's Radxa X4 standoffs under a rear plug
push and the screws' preload.

The model, its supports, loads and limits are `testing/fem_check.py` (`./run fem` runs all 4);
each load case is its own check so the gate runs them side by side and caches each one.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from testing import fem_check  # noqa: E402


def check_all() -> list[tuple[str, bool, str]]:
    """Row FEM_LC4 (`fem_check.lc4`)."""
    return [fem_check.lc4()]


if __name__ == "__main__":
    sys.exit(fem_check.print_rows(check_all()))
