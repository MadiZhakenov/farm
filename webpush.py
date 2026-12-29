"""Уведомления на телефон и ПК с дашборда (Web Push, ключи VAPID) — юзер 29.12: «получил ответ от клода — пришло увед».

Бесплатно и без аккаунтов: устройство само даёт адрес у своего производителя (Apple, Google, Microsoft, Mozilla), мы шлём туда
сообщение, зашифрованное ключом этого устройства (RFC 8291, aes128gcm) — прочитать его по дороге нельзя — и подписанное нашим
ключом VAPID (RFC 8292). Проверка шифрования — числами из самого стандарта: python webpush.py --selftest

Ключ и устройства: output/_work/webpush.json (в git не попадает; закрытый ключ никуда не выводить и не менять: сменится —
все устройства придётся подписывать заново).
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import queue
import struct
import sys
import threading
import time
import urllib.parse
from pathlib import Path

import requests
from cryptography.hazmat.primitives import hashes, hmac, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

STORE = Path(__file__).resolve().parent / "output" / "_work" / "webpush.json"
LOCK = threading.RLock()
_S: dict = {"d": None}
Q: queue.Queue = queue.Queue()
# куда вообще можно слать: только службы уведомлений (адрес присылает браузер — чужой хост не пройдёт)
HOSTS = (".push.apple.com", "fcm.googleapis.com", ".notify.windows.com", ".push.services.mozilla.com")
SUB = "https://example.com"                                # «контакт» в подписи: личные данные чужим службам не даём
MAX_BODY = 3000                                            # предел служб — 4096 байт вместе с шифром

b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()
unb64 = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _load() -> dict:
    with LOCK:
        if _S["d"] is None:
            try:
                _S["d"] = json.loads(STORE.read_text(encoding="utf-8"))
            except FileNotFoundError:
                k = ec.generate_private_key(ec.SECP256R1())
                _S["d"] = {"priv": b64(k.private_numbers().private_value.to_bytes(32, "big")), "pub": b64(_raw(k.public_key())), "subs": []}
                _save()
        return _S["d"]


def _save() -> None:
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(_S["d"], ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, STORE)


def _raw(pub) -> bytes:
    return pub.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def _key(raw: bytes):
    return ec.derive_private_key(int.from_bytes(raw, "big"), ec.SECP256R1())


def _hmac(key: bytes, data: bytes) -> bytes:
    h = hmac.HMAC(key, hashes.SHA256())
    h.update(data)
    return h.finalize()


def encrypt(plain: bytes, ua_pub: bytes, auth: bytes, eph=None, salt: bytes | None = None) -> bytes:
    """Тело уведомления для одного устройства (RFC 8291 + RFC 8188, одна запись)."""
    eph = eph or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    as_pub = _raw(eph.public_key())
    secret = eph.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub))
    ikm = _hmac(_hmac(auth, secret), b"WebPush: info\0" + ua_pub + as_pub + b"\1")
    prk = _hmac(salt, ikm)
    cek = _hmac(prk, b"Content-Encoding: aes128gcm\0\1")[:16]
    nonce = _hmac(prk, b"Content-Encoding: nonce\0\1")[:12]
    return salt + struct.pack(">IB", 4096, len(as_pub)) + as_pub + AESGCM(cek).encrypt(nonce, plain + b"\2", None)


def vapid(endpoint: str, now: float | None = None) -> str:
    """Подпись «это шлёт наш сервер» для одной службы (JWT ES256)."""
    d = _load()
    u = urllib.parse.urlsplit(endpoint)
    j = lambda o: b64(json.dumps(o, separators=(",", ":")).encode())
    head = j({"typ": "JWT", "alg": "ES256"}) + "." + j({"aud": f"{u.scheme}://{u.netloc}", "exp": int((now or time.time()) + 12 * 3600), "sub": SUB})
    r, s = decode_dss_signature(_key(unb64(d["priv"])).sign(head.encode(), ec.ECDSA(hashes.SHA256())))
    return f"vapid t={head}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}, k={d['pub']}"


# ---------------------------------------------------------------- устройства
def sub_id(endpoint: str) -> str:
    return hashlib.sha256(endpoint.encode()).hexdigest()[:12]


def allowed(endpoint: str) -> bool:
    u = urllib.parse.urlsplit(endpoint)
    h = (u.hostname or "").lower()
    return u.scheme == "https" and u.port in (None, 443) and any(h == x.lstrip(".") or (x[0] == "." and h.endswith(x)) for x in HOSTS)


def subscribe(sub: dict, name: str, old: str = "") -> dict:
    try:
        ep, k = str(sub["endpoint"]), sub["keys"]
        p, a = unb64(str(k["p256dh"])), unb64(str(k["auth"]))
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), p)
        assert len(a) == 16 and len(ep) < 2000
    except Exception:  # noqa: BLE001
        return {"ok": False, "msg": "браузер прислал непонятную подписку"}
    if not allowed(ep):
        return {"ok": False, "msg": "незнакомая служба уведомлений: " + (urllib.parse.urlsplit(ep).hostname or "?")}
    with LOCK:
        d = _load()
        i = sub_id(ep)
        prev = next((s for s in d["subs"] if s["id"] == i), None)
        d["subs"] = [s for s in d["subs"] if s["id"] not in (i, sub_id(old) if old else "")]
        if len(d["subs"]) >= 20:
            return {"ok": False, "msg": "слишком много устройств — убери лишние"}
        d["subs"].append(dict(id=i, endpoint=ep, p256dh=b64(p), auth=b64(a), name=name[:60] or "устройство", t=(prev or {}).get("t") or time.time(),
                              ok=(prev or {}).get("ok"), err=""))
        _save()
    return {"ok": True, "id": i, "new": prev is None}


def unsubscribe(i: str) -> dict:
    with LOCK:
        d = _load()
        n = len(d["subs"])
        d["subs"] = [s for s in d["subs"] if s["id"] != i]
        _save()
        return {"ok": len(d["subs"]) < n}


def devices() -> list[dict]:
    return [{k: s.get(k) for k in ("id", "name", "t", "ok", "err")} for s in _load()["subs"]]


def public_key() -> str:
    return _load()["pub"]


# ---------------------------------------------------------------- отправка
def deliver(s: dict, msg: dict, ttl: int = 6 * 3600) -> tuple[bool, str]:
    """Одно уведомление одному устройству. Устройство отписалось (404/410) → забываем его."""
    m = dict(msg)
    while len(json.dumps(m, ensure_ascii=False).encode()) > MAX_BODY and m.get("b"):
        m["b"] = m["b"][: max(0, len(m["b"]) * 3 // 4 - 1)]
    body = encrypt(json.dumps(m, ensure_ascii=False).encode(), unb64(s["p256dh"]), unb64(s["auth"]))
    hd = {"Authorization": vapid(s["endpoint"]), "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": str(ttl),
          "Urgency": "high"}
    err = ""
    for n in range(3):
        try:
            r = requests.post(s["endpoint"], data=body, headers=hd, timeout=15, allow_redirects=False)
        except requests.RequestException as e:
            err = f"нет связи со службой уведомлений ({type(e).__name__})"
        else:
            if r.status_code < 300:
                err = ""
                break
            err = f"служба ответила {r.status_code}: {r.text[:120]}"
            if r.status_code in (404, 410):
                unsubscribe(s["id"])
                return False, "устройство отписалось"
            if r.status_code < 500 and r.status_code != 429:
                break
        time.sleep(2 * (n + 1))
    with LOCK:
        for x in _load()["subs"]:
            if x["id"] == s["id"]:
                if err:
                    x["err"] = err
                else:
                    x.update(ok=time.time(), err="")
        _save()
    return not err, err


def send(msg: dict) -> int:
    """Всем устройствам, в фоне. Возвращает, скольким."""
    subs = list(_load()["subs"])
    for s in subs:
        Q.put((s, msg))
    return len(subs)


def test(i: str, msg: dict) -> dict:
    s = next((x for x in _load()["subs"] if x["id"] == i), None)
    if not s:
        return {"ok": False, "msg": "это устройство не подписано"}
    ok, err = deliver(s, msg)
    return {"ok": ok, "msg": err}


def loop() -> None:
    while True:
        s, msg = Q.get()
        try:
            deliver(s, msg)
        except Exception as e:  # noqa: BLE001 — одно устройство не должно останавливать остальные
            with LOCK:
                for x in _load()["subs"]:
                    if x["id"] == s["id"]:
                        x["err"] = f"{type(e).__name__}: {e}"[:160]


def selftest() -> bool:
    """Числа из приложения A стандарта RFC 8291: наше шифрование обязано дать ровно их."""
    got = encrypt(unb64("V2hlbiBJIGdyb3cgdXAsIEkgd2FudCB0byBiZSBhIHdhdGVybWVsb24"),
                  unb64("BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"), unb64("BTBZMqHH6r4Tts7J_aSIgg"),
                  _key(unb64("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw")), unb64("DGv6ra1nlYgDCS1FRnbzlw"))
    want = unb64("DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A8")
    return got == want + unb64("8pfeW0KbunFT06SuDKoJH9Ql87S1QUrdirN6GcG7sFz1y1sqLgVi1VhjVkHsUoEsbI_0LpXMuGvnzQ")


if __name__ == "__main__":
    ok = selftest()
    print("шифрование по стандарту:", "совпало" if ok else "НЕ СОВПАЛО")
    raise SystemExit(0 if ok else 1)
