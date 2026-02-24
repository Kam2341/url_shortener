from fastapi import FastAPI, HTTPException, Depends, BackgroundTasks
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import sqlite3
import secrets
from datetime import datetime, timedelta
import jwt
from pydantic import BaseModel, EmailStr
import random
import string
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

# Конфигурация
SECRET_KEY = "simple-secret-key-123"
ALGORITHM = "HS256"

# SMTP настройки
SMTP_HOST = "localhost"
SMTP_PORT = 1025
SMTP_SENDER = "noreply@shortener.local"

# Модели данных
class EmailRequest(BaseModel):
    email: EmailStr

class VerifyCode(BaseModel):
    email: EmailStr
    code: str

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"

class ShortenRequest(BaseModel):
    url: str

class ShortenResponse(BaseModel):
    short_url: str
    original_url: str

# Безопасность
security = HTTPBearer(auto_error=False)

# Инициализация БД
def init_db():
    conn = sqlite3.connect('urls.db')
    c = conn.cursor()
    
    c.execute("DROP TABLE IF EXISTS users")
    c.execute("DROP TABLE IF EXISTS links")
    
    # Таблица пользователей - только email и код
    c.execute('''CREATE TABLE users
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  email TEXT UNIQUE,
                  verification_code TEXT,
                  code_expires TIMESTAMP,
                  created_at TIMESTAMP)''')
    
    c.execute('''CREATE TABLE links
                 (id INTEGER PRIMARY KEY AUTOINCREMENT,
                  short_code TEXT UNIQUE,
                  original_url TEXT,
                  user_id INTEGER,
                  created_at TIMESTAMP)''')
    
    conn.commit()
    conn.close()

def generate_short_code():
    return secrets.token_hex(3)

def generate_code():
    """Генерирует 6-значный код"""
    return ''.join(random.choices(string.digits, k=6))

def send_code_email(email: str, code: str):
    """Отправка кода на email"""
    try:
        msg = MIMEMultipart()
        msg['From'] = SMTP_SENDER
        msg['To'] = email
        msg['Subject'] = "Код для входа"
        
        body = f"""
        <html>
        <body>
            <h2>Ваш код для входа</h2>
            <h1 style="font-size: 48px; color: #4CAF50; letter-spacing: 5px;">{code}</h1>
            <p>Код действителен 15 минут</p>
        </body>
        </html>
        """
        
        msg.attach(MIMEText(body, 'html'))
        
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.send_message(msg)
        
        print(f"✅ Код {code} отправлен на {email}")
        return True
        
    except Exception as e:
        print(f"❌ Ошибка отправки: {e}")
        return False

app = FastAPI(title="URL Shortener - Login with Email", version="1.0")

@app.on_event("startup")
def startup():
    init_db()
    print("База данных инициализирована!")

# Функция для создания токена
def create_token(email: str):
    token = jwt.encode(
        {
            "email": email, 
            "exp": datetime.utcnow() + timedelta(hours=24)
        },
        SECRET_KEY, 
        algorithm=ALGORITHM
    )
    return token

# Функция для получения текущего пользователя
async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    if not credentials:
        raise HTTPException(
            status_code=401,
            detail="Не предоставлен токен авторизации"
        )
    
    token = credentials.credentials
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email = payload.get("email")
        if not email:
            raise HTTPException(status_code=401, detail="Неверный токен")
        return email
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Токен истек")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Неверный токен")

# ЗАПРОС КОДА
@app.post("/request-code")
async def request_code(request: EmailRequest, background_tasks: BackgroundTasks):
    """
    ШАГ 1: Запрос кода на email
    - Введите email
    - Получите код на почту
    """
    print(f"Запрос кода для: {request.email}")
    
    conn = sqlite3.connect('urls.db')
    c = conn.cursor()
    
    # Генерируем код
    code = generate_code()
    expires = datetime.now() + timedelta(minutes=15)
    
    # Создаем или обновляем пользователя
    c.execute("""INSERT INTO users (email, verification_code, code_expires, created_at)
                 VALUES (?, ?, ?, ?)
                 ON CONFLICT(email) DO UPDATE SET
                 verification_code = excluded.verification_code,
                 code_expires = excluded.code_expires""",
              (request.email, code, expires, datetime.now()))
    
    conn.commit()
    conn.close()
    
    # Отправляем код
    background_tasks.add_task(send_code_email, request.email, code)
    
    return {
        "message": "Код отправлен на email",
        "email": request.email,
        "next_step": "POST /verify-code с кодом из письма"
    }

# ПРОВЕРКА КОДА И ПОЛУЧЕНИЕ ТОКЕНА
@app.post("/verify-code", response_model=TokenResponse)
async def verify_code(request: VerifyCode):
    """
    ШАГ 2: Проверка кода и получение токена
    - Введите email и код из письма
    - Получите токен для доступа к API
    """
    print(f"Проверка кода для: {request.email}")
    
    conn = sqlite3.connect('urls.db')
    c = conn.cursor()
    
    # Проверяем код
    c.execute("""SELECT id FROM users 
                 WHERE email = ? AND verification_code = ? 
                 AND code_expires > ?""",
              (request.email, request.code, datetime.now()))
    
    user = c.fetchone()
    
    if not user:
        conn.close()
        raise HTTPException(status_code=400, detail="Неверный или просроченный код")
    
    # Очищаем код (одноразовое использование)
    c.execute("UPDATE users SET verification_code = NULL WHERE email = ?",
              (request.email,))
    
    conn.commit()
    conn.close()
    
    # Создаем токен
    token = create_token(request.email)
    
    print(f"✅ Успешный вход: {request.email}")
    
    return {
        "access_token": token,
        "token_type": "bearer",
        "message": "Вход выполнен успешно!"
    }

# ПОВТОРНАЯ ОТПРАВКА КОДА
@app.post("/resend-code")
async def resend_code(request: EmailRequest, background_tasks: BackgroundTasks):
    """
    Повторная отправка кода
    """
    conn = sqlite3.connect('urls.db')
    c = conn.cursor()
    
    # Проверяем существование пользователя
    c.execute("SELECT id FROM users WHERE email = ?", (request.email,))
    if not c.fetchone():
        conn.close()
        raise HTTPException(status_code=404, detail="Email не найден")
    
    # Генерируем новый код
    code = generate_code()
    expires = datetime.now() + timedelta(minutes=15)
    
    c.execute("UPDATE users SET verification_code = ?, code_expires = ? WHERE email = ?",
              (code, expires, request.email))
    
    conn.commit()
    conn.close()
    
    # Отправляем новый код
    background_tasks.add_task(send_code_email, request.email, code)
    
    return {"message": "Новый код отправлен на email"}

# СОЗДАНИЕ ССЫЛКИ
@app.post("/shorten", response_model=ShortenResponse)
async def shorten(request: ShortenRequest, email: str = Depends(get_current_user)):
    """
    Создание короткой ссылки
    """
    print(f"Пользователь {email} создает ссылку: {request.url}")
    
    if not (request.url.startswith("http://") or request.url.startswith("https://")):
        raise HTTPException(status_code=400, detail="URL должен начинаться с http:// или https://")
    
    conn = sqlite3.connect('urls.db')
    c = conn.cursor()
    
    # Получаем ID пользователя
    c.execute("SELECT id FROM users WHERE email = ?", (email,))
    result = c.fetchone()
    if not result:
        conn.close()
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    
    user_id = result[0]
    
    # Создаем короткую ссылку
    short_code = generate_short_code()
    c.execute("INSERT INTO links (short_code, original_url, user_id, created_at) VALUES (?, ?, ?, ?)",
              (short_code, request.url, user_id, datetime.now()))
    conn.commit()
    conn.close()
    
    return {
        "short_url": f"http://localhost:8000/{short_code}",
        "original_url": request.url
    }

# ПОЛУЧЕНИЕ ССЫЛОК
@app.get("/my-links")
async def get_my_links(email: str = Depends(get_current_user)):
    """
    Получение всех ссылок пользователя
    """
    conn = sqlite3.connect('urls.db')
    c = conn.cursor()
    
    c.execute("""SELECT l.short_code, l.original_url, l.created_at 
                 FROM links l
                 JOIN users u ON l.user_id = u.id
                 WHERE u.email = ?
                 ORDER BY l.created_at DESC""", (email,))
    
    links = []
    for row in c.fetchall():
        links.append({
            "short_url": f"http://localhost:8000/{row[0]}",
            "original_url": row[1],
            "created_at": row[2]
        })
    
    conn.close()
    return {"links": links}

# РЕДИРЕКТ
@app.get("/{short_code}")
async def redirect_to_url(short_code: str):
    conn = sqlite3.connect('urls.db')
    c = conn.cursor()
    c.execute("SELECT original_url FROM links WHERE short_code = ?", (short_code,))
    result = c.fetchone()
    conn.close()
    
    if not result:
        raise HTTPException(status_code=404, detail="Ссылка не найдена")
    
    from fastapi.responses import RedirectResponse
    return RedirectResponse(result[0])