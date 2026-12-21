"""API Key 加密：数据库只存密文，接口只返回掩码。"""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from yitong.config import settings


def _fernet() -> Fernet:
    """把任意长度的主密钥派生成 Fernet 需要的 32 字节 key。"""
    digest = hashlib.sha256(settings.model_key_secret.get_secret_value().encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_secret(plain: str) -> str:
    return _fernet().encrypt(plain.encode()).decode()


def decrypt_secret(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise ValueError("API Key 解密失败，主密钥可能已更换") from exc


def mask_secret(plain: str | None) -> str | None:
    """前端只看到 sk-...abcd 这样的掩码。"""
    if not plain:
        return None
    if len(plain) <= 8:
        return "*" * len(plain)
    return f"{plain[:3]}...{plain[-4:]}"
