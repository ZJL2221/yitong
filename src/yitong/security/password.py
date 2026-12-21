"""密码哈希与强度校验：只存哈希，不存明文。"""

import re

from pwdlib import PasswordHash

# 最常见的弱密码，命中后直接拒绝；不追求完整字典，拦住最明显的即可
COMMON_PASSWORDS = {
    "password",
    "password1",
    "password123",
    "12345678",
    "123456789",
    "1234567890",
    "qwerty123",
    "qwertyuiop",
    "admin123",
    "admin123456",
    "11111111",
    "88888888",
    "abc12345",
    "a123456789",
    "1qaz2wsx",
    "iloveyou",
    "woaini1314",
    "letmein",
    "welcome",
    "monkey",
    "dragon",
}

password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    """把明文密码变成 Argon2 哈希。"""
    return password_hash.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """比对明文密码和数据库里的哈希。"""
    return password_hash.verify(plain_password, hashed_password)


def password_problem(password: str, email: str | None = None) -> str | None:
    """返回不合格原因；合格返回 None。文案直接给前端展示。"""
    if len(password) < 8:
        return "密码至少 8 位"
    lowered = password.lower()
    if lowered in COMMON_PASSWORDS:
        return "密码过于常见，请换一个"
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "密码需要同时包含字母和数字"
    if email and lowered == email.split("@")[0].lower():
        return "密码不能与邮箱相同"
    return None
