"""Isolated disposable data: never seed the user's default .local directory."""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["FILE_NEST_DATA"] = tempfile.mkdtemp(prefix="file-nest-e2e-")

import uvicorn
from file_nest.app import create_app

uvicorn.run(create_app(), host="127.0.0.1", port=8766, access_log=False)
