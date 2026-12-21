# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Data Quest Consults Ltd
"""Entry point for the packaged desktop app (PyInstaller) and for `python run_dquest.py`."""
from dquest.desktop import main

if __name__ == "__main__":
    main()
