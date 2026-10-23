"""Permite `python -m torvis`, que es además la ruta del re-arranque con CUDA."""
import sys

from .cli import main

sys.exit(main())
