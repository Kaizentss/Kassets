#!/bin/bash
echo "============================================"
echo "  Kassets PirateShip Label Bot - Setup"
echo "============================================"
echo ""

# Check Python
if ! command -v python3 &> /dev/null; then
    echo "ERROR: Python 3 is not installed."
    echo "Install with: brew install python3 (Mac) or sudo apt install python3 (Linux)"
    exit 1
fi

echo "Installing dependencies..."
pip3 install -r requirements.txt

echo ""
echo "============================================"
echo "  Setup complete!"
echo ""
echo "  NEXT STEPS:"
echo "  1. Edit config.json - set your bot_secret"
echo "  2. Run: python3 bot.py"
echo "  3. Log into PirateShip in the browser"
echo "  4. Set the bot URL in Kassets Settings"
echo "============================================"
