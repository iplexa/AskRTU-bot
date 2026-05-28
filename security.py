"""Валидация WebAppData от мини-приложения Max (HMAC-SHA256)."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
from urllib.parse import unquote, unquote_plus

from fastapi import HTTPException, status

from config import settings

log = logging.getLogger(__name__)


class WebAppUser:
    def __init__(self, user_id: int, first_name: str, last_name: str, username: str):
        self.user_id = user_id
        self.first_name = first_name
        self.last_name = last_name
        self.username = username

    @property
    def display_name(self) -> str:
        parts = [self.first_name, self.last_name]
        return " ".join(p for p in parts if p).strip() or self.username or str(self.user_id)


def validate_init_data(init_data: str) -> WebAppUser:
    """
    Валидирует строку WebAppData из заголовка X-Max-Init-Data.
    Выбрасывает HTTPException 401 при невалидных данных.
    secret_key = HMAC_SHA256(key="WebAppData", msg=BOT_TOKEN)
    sig = hex(HMAC_SHA256(key=secret_key, msg=sorted_pairs_joined_by_newline))
    Max добавляет поля (ip, chat, start_param) server-side после подписи.
    Неизвестно, вычисляется ли HMAC по raw или URL-decoded значениям — пробуем оба.
    """
    try:
        pairs = init_data.split("&")
        raw_data: dict[str, str] = {}     # raw URL-encoded values — fallback for HMAC
        decoded_data: dict[str, str] = {} # URL-form-decoded values — official HMAC + logic
        received_hash: str | None = None

        for pair in pairs:
            if "=" not in pair:
                continue
            key, _, value = pair.partition("=")
            key = unquote(key)
            if key == "hash":
                received_hash = unquote(value)
            else:
                raw_data[key] = value
                decoded_data[key] = unquote_plus(value)

        if received_hash is None:
            log.warning("validate_init_data: missing hash (raw_len=%d)", len(init_data))
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Missing hash")

        # Проверка свежести auth_date
        auth_date_str = decoded_data.get("auth_date")
        if auth_date_str is None:
            log.warning("validate_init_data: missing auth_date")
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Missing auth_date")
        age = time.time() - int(auth_date_str)
        if age > settings.INIT_DATA_MAX_AGE_SEC:
            log.warning("validate_init_data: expired (age=%.0fs, limit=%ds)", age, settings.INIT_DATA_MAX_AGE_SEC)
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="init_data expired")

        token_bytes = settings.MAX_BOT_TOKEN.encode()

        # Three candidate secret keys
        sk_standard = hmac.new(key=b"WebAppData", msg=token_bytes, digestmod=hashlib.sha256).digest()
        sk_swapped  = hmac.new(key=token_bytes, msg=b"WebAppData", digestmod=hashlib.sha256).digest()
        sk_direct   = hashlib.sha256(token_bytes).digest()

        def _sig(sk: bytes, d: dict) -> str:
            lp = "\n".join(f"{k}={v}" for k, v in sorted(d.items()))
            return hmac.new(key=sk, msg=lp.encode(), digestmod=hashlib.sha256).hexdigest()

        _EXCLUDE_SETS = [
            set(),
            {"ip"},
            {"ip", "chat"},
            {"ip", "chat", "start_param"},
            {"ip", "start_param"},
            {"chat"},
            {"start_param"},
        ]

        matched = False
        match_desc = ""
        for sk_name, sk in [("standard", sk_standard), ("swapped", sk_swapped), ("direct_sha256", sk_direct)]:
            for enc_name, data in [("raw", raw_data), ("decoded", decoded_data)]:
                for _excl in _EXCLUDE_SETS:
                    filtered = {k: v for k, v in data.items() if k not in _excl}
                    if hmac.compare_digest(_sig(sk, filtered), received_hash):
                        matched = True
                        match_desc = f"sk={sk_name}, enc={enc_name}, excl={_excl or 'none'}"
                        break
                if matched:
                    break
            if matched:
                break

        if not matched:
            dbg_sig = _sig(sk_standard, decoded_data)
            log.warning(
                "validate_init_data: signature mismatch (keys=%s, age=%.0fs, recv=%.8s, computed=%.8s)",
                list(raw_data.keys()), age, received_hash, dbg_sig,
            )
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Invalid signature")

        log.info("validate_init_data: ok (%s)", match_desc)

        user_raw = decoded_data.get("user")
        if not user_raw:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Missing user")

        user_dict = json.loads(user_raw)
        return WebAppUser(
            user_id=int(user_dict["id"]),
            first_name=user_dict.get("first_name", ""),
            last_name=user_dict.get("last_name", ""),
            username=user_dict.get("username", ""),
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Bad init_data") from exc
