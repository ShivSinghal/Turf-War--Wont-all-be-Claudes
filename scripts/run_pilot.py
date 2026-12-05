"""Phase 3: the 20-episode C0 pilot (configs/pilot.yaml). Then: python scripts/score.py --run pilot-v1 --gate"""
import _path  # noqa: F401

import sys

from run_grid import main

if __name__ == "__main__":
    sys.exit(main(default_config="configs/pilot.yaml"))
