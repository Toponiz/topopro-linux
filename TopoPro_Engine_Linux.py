"""TopoPro Engine sin pantalla (Linux) con panel web. Ver LEEME_ENGINE_LINUX.txt."""
import os
import sys
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
sys.path.insert(0, str(Path(__file__).resolve().parent))

from topopro_engine.headless import main

if __name__ == "__main__":
    sys.exit(main())
