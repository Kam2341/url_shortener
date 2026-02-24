# URL Shortener with Email Authentication

Простой сервис сокращения ссылок с аутентификацией по email.

## Особенности

- ✉️ Вход только по email (без паролей)
- 🔐 Одноразовые коды подтверждения
- 🔗 Создание коротких ссылок
- 📋 Список всех созданных ссылок

## Технологии

- Python + FastAPI
- SQLite
- JWT для аутентификации
- SMTP (MailHog для тестирования)

## Установка и запуск

1. Клонируйте репозиторий:
```bash
git clone https://github.com/Kam2341/url-shortener.git
cd url-shortener
```
Установите зависимости:

bash
pip install fastapi uvicorn python-jose[cryptography] pydantic[email]
Запустите MailHog (для тестирования email):

bash
# Скачайте с https://github.com/mailhog/MailHog/releases
./MailHog
Запустите приложение:

bash
uvicorn simplem:app --reload
Откройте в браузере:

API: http://localhost:8000/docs

MailHog UI: http://localhost:8025
