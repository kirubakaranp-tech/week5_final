import os
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv
from jose import ExpiredSignatureError, JWTError, jwt
from passlib.context import CryptContext

load_dotenv()

SECRET_KEY = os.getenv("SECRET_KEY", "")
ALGORITHM = "HS256"
TOKEN_MINUTES = 30
password_context = CryptContext(schemes=["bcrypt"])

USERS = {
    "asha": {"password": password_context.hash("asha@123"), "role": "employee"},
    "ravi": {"password": password_context.hash("ravi@123"), "role": "manager"},
    "meena": {"password": password_context.hash("meena@123"), "role": "hr"},
}


def check_login(username, password):
    user = USERS.get(username)
    if user is None or not password_context.verify(password, user["password"]):
        return None
    return user


def create_access_token(username, role):
    if not SECRET_KEY:
        raise RuntimeError("Set SECRET_KEY in .env")
    expires = datetime.now(timezone.utc) + timedelta(minutes=TOKEN_MINUTES)
    return jwt.encode({"sub": username, "role": role, "exp": expires}, SECRET_KEY, algorithm=ALGORITHM)


def decode_token(token):
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except ExpiredSignatureError:
        raise ValueError("Token expired")
    except JWTError:
        raise ValueError("Invalid token")
