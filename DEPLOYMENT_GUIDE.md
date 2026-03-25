# 🚀 VPN Bot - Deployment Guide

## ✅ Pre-deployment Checklist

### Окружение
- [x] Python 3.11+ установлен
- [x] VirtualEnv создан (venv/)
- [x] Зависимости установлены (requirements.txt)
- [x] PYTHONPATH настроен (src/)

### Конфигурация
- [x] .env файл существует
- [x] BOT_TOKEN установлен
- [x] ADMIN_IDS настроены
- [x] DATABASE_URL указан
- [x] REDIS_URL доступен

### Код
- [x] Все Python файлы компилируются
- [x] Импорты работают корректно
- [x] Обработчики защищены от ошибок
- [x] Логирование настроено
- [x] БД миграции автоматические

### Инфраструктура
- [x] SQLite БД инициализирована
- [x] Redis подключается
- [x] Telegram API доступен

---

## 🎯 Быстрый старт

### Вариант 1: Используя скрипт
```bash
cd /root/menon_vpn_bot
./run_bot.sh
```

### Вариант 2: Вручную
```bash
cd /root/menon_vpn_bot
source venv/bin/activate
export PYTHONPATH="/root/menon_vpn_bot/src"
python3 -m vpn_bot
```

### Вариант 3: В фоне с systemd
```bash
sudo cp menon_vpn.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable menon_vpn.service
sudo systemctl start menon_vpn.service
```

---

## 📊 Мониторинг

### Проверить логи
```bash
journalctl -u menon_vpn.service -f
```

### Проверить здоровье бота
```bash
# Отправить команду /start боту
# Должно ответить с главным меню
```

### Проверить подписки
```bash
# SELECT COUNT(*) FROM subscriptions WHERE is_active = True;
sqlite3 data/bot.db "SELECT COUNT(*) FROM subscriptions WHERE is_active = 1;"
```

---

## 🔍 Отладка

### Если бот не запускается
1. Проверить .env: `cat .env | grep BOT_TOKEN`
2. Проверить Redis: `redis-cli ping`
3. Проверить синтаксис: `python3 -m py_compile src/**/*.py`

### Если платежи не обрабатываются
1. Проверить логи: `grep "Error in cb_approve_all" *.log`
2. Проверить БД: `sqlite3 data/bot.db "SELECT * FROM payments LIMIT 5;"`

### Если админ не получает уведомления
1. Проверить Redis connection в логах
2. Проверить что ADMIN_IDS настроены: `grep ADMIN_IDS .env`

---

## 📈 Обновление

### После обновления кода
```bash
cd /root/menon_vpn_bot
git pull origin main
source venv/bin/activate
pip install -r requirements.txt --upgrade
systemctl restart menon_vpn.service
```

---

## ⚙️ Оптимизация

### Уменьшить задержку polling
```env
# В .env добавить если нужна высокая отзывчивость:
POLLING_TIMEOUT=30
```

### Масштабирование
```env
# Для увеличения throughput:
WORKER_PROCESSES=4
```

---

## 🛡️ Безопасность

### Защита .env
```bash
chmod 600 /root/menon_vpn_bot/.env
chown bot:bot /root/menon_vpn_bot/.env
```

### Резервная копия БД
```bash
cp data/bot.db data/bot.db.backup.$(date +%Y%m%d)
```

### Ротация логов
```bash
# logrotate config для сервиса
/var/log/vpn_bot/*.log {
    daily
    rotate 7
    compress
    delaycompress
}
```

---

## 📞 Support

- **Ошибка при запуске**: Проверить PYTHONPATH и venv активацию
- **БД locked**: Перезагрузить сервис: `systemctl restart menon_vpn.service`
- **Redis timeout**: Проверить подключение: `redis-cli --latency`

