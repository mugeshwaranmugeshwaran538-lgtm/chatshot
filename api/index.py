"""Vercel Serverless entrypoint for ChatShot."""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Ensure project root is importable on Vercel
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

os.environ.setdefault("FLASK_ENV", "production")

from app import create_app

app = create_app()
