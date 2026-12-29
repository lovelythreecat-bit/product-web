"""Alipay OpenAPI v2, direct merchant, public key mode."""

import base64
import json
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from urllib.parse import parse_qsl, urlencode

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from app.payments.schemas import AlipayConfig

CHINA = timezone(timedelta(hours=8))
GATEWAYS = {
    "sandbox": "https://openapi-sandbox.dl.alipaydev.com/gateway.do",
    "production": "https://openapi.alipay.com/gateway.do",
}


def canonical(params: dict[str, str]) -> bytes:
    return "&".join(f"{k}={v}" for k, v in sorted(params.items()) if v).encode()


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate fields")
    return result


@lru_cache(maxsize=1)
def _load_keys(private, public):
    # Avoid re-parsing the same RSA key on every callback. A key change is a cache miss.
    return (
        serialization.load_pem_private_key(private.get_secret_value().encode("ascii"), None),
        serialization.load_pem_public_key(public.get_secret_value().encode("ascii")),
    )


class Alipay:
    def __init__(self, config: AlipayConfig):
        self.config = config
        self.gateway = GATEWAYS[config.environment]
        self.key, self.public = _load_keys(config.private_key, config.alipay_public_key)
        if (
            not isinstance(self.key, rsa.RSAPrivateKey)
            or not isinstance(self.public, rsa.RSAPublicKey)
            or min(self.key.key_size, self.public.key_size) < 2048
            or self.key.public_key() == self.public
        ):
            raise ValueError("Check application private key and Alipay public key")

    def _params(self, method: str, business: dict, **extra) -> dict:
        fields = {
            "app_id": self.config.app_id,
            "method": method,
            "charset": "utf-8",
            "format": "JSON",
            "sign_type": "RSA2",
            "version": "1.0",
            "timestamp": datetime.now(CHINA).strftime("%Y-%m-%d %H:%M:%S"),
            "biz_content": json.dumps(business, ensure_ascii=False, separators=(",", ":")),
            **extra,
        }
        signature = self.key.sign(canonical(fields), padding.PKCS1v15(), hashes.SHA256())
        return {**fields, "sign": base64.b64encode(signature).decode()}

    def checkout(self, order) -> str:
        base = self.config.origin + "/api/v1/payments/alipay"
        fields = self._params(
            "alipay.trade.page.pay",
            {
                "out_trade_no": order.order_no,
                "product_code": "FAST_INSTANT_TRADE_PAY",
                "total_amount": f"{order.amount_fen // 100}.{order.amount_fen % 100:02d}",
                "subject": f"创作平台充值 {order.credits} 积分",
                "seller_id": self.config.seller_id,
                "timeout_express": "30m",
            },
            notify_url=base + "/notify",
            return_url=base + "/return",
        )
        return self.gateway + "?" + urlencode(fields)

    def _verify(self, content: bytes, signature: str):
        if not isinstance(signature, str):
            raise ValueError("Missing signature")
        self.public.verify(
            base64.b64decode(signature, validate=True), content, padding.PKCS1v15(), hashes.SHA256()
        )

    def notification(self, body: bytes) -> dict:
        fields = unique_fields(
            parse_qsl(
                body.decode(),
                keep_blank_values=True,
                strict_parsing=True,
                errors="strict",
                max_num_fields=128,
            )
        )
        if fields.pop("sign_type", None) != "RSA2":
            raise ValueError("Signature type")
        signature = fields.pop("sign", None)
        self._verify(canonical(fields), signature)
        if (
            fields.get("app_id") != self.config.app_id
            or fields.get("seller_id") != self.config.seller_id
            or fields.get("notify_type") != "trade_status_sync"
        ):
            raise ValueError("Unexpected merchant or notification type")
        return fields

    def query(self, number: str) -> dict:
        fields = self._params("alipay.trade.query", {"out_trade_no": number})
        # Alipay chooses its form/response encoding from the URL before reading the body.
        url = self.gateway + "?" + urlencode({"charset": fields.pop("charset")})
        response = httpx.post(url, data=fields, timeout=5, trust_env=False)
        response.raise_for_status()
        # Alipay signs the exact JSON value including whitespace and escape sequences.
        raw = response.content.decode("utf-8")
        envelope = json.loads(raw, object_pairs_hook=unique_fields)
        start = re.match(r'^\s*\{\s*"alipay_trade_query_response"\s*:\s*(?=\{)', raw)
        if not start:
            raise ValueError("Missing query response")
        result, end = json.JSONDecoder().raw_decode(raw, start.end())
        self._verify(raw[start.end() : end].encode(), envelope.get("sign"))
        if result.get("code") == "40004" and result.get("sub_code") == "ACQ.TRADE_NOT_EXIST":
            return {}
        if result.get("code") != "10000" or result.get("out_trade_no") != number:
            raise ValueError("Unexpected query response")
        return result
