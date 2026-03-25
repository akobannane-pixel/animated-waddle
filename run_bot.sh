#!/bin/bash
# Quick bot launcher script

set -e

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

# Activate venv
if [ ! -d "venv" ]; then
    echo "🔧 Creating virtual environment..."
    python3 -m venv venv
    source venv/bin/activate
    pip install -q -r requirements.txt
else
    source venv/bin/activate
fi

echo "🤖 Starting VPN Bot..."
export PYTHONPATH="$PROJECT_DIR/src"
python3 -m vpn_bot
