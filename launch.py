"""Start a loopback-only copy with its own hourly invoice check."""

import os
import sys
from pathlib import Path
from threading import Thread

from alembic import command
from alembic.config import Config
from streamlit.web.cli import main

from clinic_hours import scheduler

if __name__ == "__main__":
    os.chdir(Path(__file__).resolve().parent)
    os.umask(0o077)
    command.upgrade(Config("alembic.ini"), "head")
    Thread(target=scheduler.run, daemon=True).start()
    sys.argv = ["streamlit", "run", "app.py", "--server.address=127.0.0.1", "--server.headless=false"]
    main()
