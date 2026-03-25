#!/bin/bash
# VPN Bot Launcher - Start script with venv activation

cd /root/menon_vpn_bot

echo "╔════════════════════════════════════════════════════════════════╗"
echo "║         VPN BOT - ЗАПУСК С ВИРТУАЛЬНЫМ ОКРУЖЕНИЕМ             ║"
echo "╚════════════════════════════════════════════════════════════════╝"

# Активировать виртуальное окружение
source venv/bin/activate

echo ""
echo "📦 Окружение активировано: $VIRTUAL_ENV"
echo ""

# Запустить бота
echo "🚀 Запуск VPN Bot..."
echo "════════════════════════════════════════════════════════════════"
echo ""

python3 -m vpn_bot
