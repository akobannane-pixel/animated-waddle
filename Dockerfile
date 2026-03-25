FROM python:3.11-slim

WORKDIR /app

# 1. Устанавливаем зависимости
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2. Копируем ВЕСЬ проект (включая папку src)
COPY . .

# 3. Добавляем папку src в пути поиска Python
ENV PYTHONPATH=/app/src

# 4. Запускаем бота как модуль (через точку)
CMD ["python", "-m", "vpn_bot.main"]