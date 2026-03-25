#!/usr/bin/env python3
"""
VPN Bot Main Launcher - Fixed path handling
"""
import sys
from pathlib import Path

# Add src directory to path
src_path = Path(__file__).parent / "src"
sys.path.insert(0, str(src_path))

# Now import and run
from vpn_bot.main import main

if __name__ == "__main__":
    main()
