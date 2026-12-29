"""Short-lived, single-attempt challenges shared across API processes."""

import base64
import math
import re
import secrets
from io import BytesIO

from fastapi import HTTPException
from PIL import Image, ImageDraw, ImageFont
from redis import RedisError

from app.auth.schemas import CaptchaView
from app.auth.security import digest

ALPHABET = "34679ACDEFHJKMNPRTUVWXY"
TTL = 180
ISSUE_LIMIT = 30
_RNG = secrets.SystemRandom()


def _new_code():
    return "".join(secrets.choice(ALPHABET) for _ in range(5))


def _render(code: str) -> str:
    width, height = 320, 108
    canvas = Image.new("RGB", (width, height), "#edf6ff")
    draw = ImageDraw.Draw(canvas)
    draw.ellipse((-80, 35, 180, 165), fill="#dcedff")
    draw.ellipse((155, -85, 380, 63), fill="#e0f6ff")
    for _ in range(90):
        x, y = _RNG.randrange(width), _RNG.randrange(height)
        radius = _RNG.choice((1, 1, 2, 3))
        draw.ellipse(
            (x, y, x + radius, y + radius),
            fill=_RNG.choice(("#619deb", "#94a5ff", "#40bed1", "#98caff")),
        )

    def wave(color, weight):
        phase, period = _RNG.uniform(0, math.tau), _RNG.uniform(32, 60)
        offset, amplitude = _RNG.randint(36, 72), _RNG.randint(14, 29)
        draw.line(
            [(x, offset + amplitude * math.sin(x / period + phase)) for x in range(width)],
            fill=color,
            width=weight,
        )

    wave("#85c7ed", 3)
    wave("#adc4ff", 4)
    for index, char in enumerate(code):
        glyph = Image.new("RGBA", (92, 92))
        font = ImageFont.load_default(size=_RNG.randint(64, 72))
        color = _RNG.choice(("#104ea8", "#2059d3", "#174181", "#067298", "#344cb6"))
        ImageDraw.Draw(glyph).text(
            (46, 44), char, font=font, fill=color, stroke_width=2, anchor="mm"
        )
        glyph = glyph.rotate(_RNG.randint(-17, 17), resample=Image.Resampling.BICUBIC)
        canvas.paste(glyph, (index * 59 - 4 + _RNG.randint(-3, 3), _RNG.randint(1, 15)), glyph)
    wave("#569ee0", 2)
    output = BytesIO()
    canvas.save(output, "PNG")
    return "data:image/png;base64," + base64.b64encode(output.getvalue()).decode("ascii")


def issue_captcha(request) -> CaptchaView:
    state = request.app.state
    client = state.auth_redis
    if client is None:
        raise HTTPException(503)
    address = request.client.host if request.client else "unknown"
    prefix = state.auth_rate_prefix + "captcha:"
    try:
        count = client.eval(
            "local n=redis.call('INCR',KEYS[1]); "
            "if n==1 then redis.call('EXPIRE',KEYS[1],60) end; return n",
            1,
            prefix + "ip:" + digest(address),
        )
        if count > ISSUE_LIMIT:
            raise HTTPException(429)
        challenge = secrets.token_hex(16)
        code = _new_code()
        image = _render(code)
        saved = client.eval(
            "return redis.call('SET',KEYS[1],ARGV[1],'EX',ARGV[2],'NX')",
            1,
            prefix + "id:" + challenge,
            digest(challenge + code),
            TTL,
        )
        if not saved:
            raise HTTPException(503)
    except RedisError:
        raise HTTPException(503) from None
    return CaptchaView(challenge_id=challenge, image=image, expires_in=TTL)


def consume_captcha(request, challenge: str, code: str) -> bool:
    state = request.app.state
    if not re.fullmatch(r"[a-f0-9]{32}", challenge):
        return False
    if state.auth_redis is None:
        raise HTTPException(503)
    try:
        saved = state.auth_redis.eval(
            "return redis.call('GETDEL',KEYS[1])",
            1,
            state.auth_rate_prefix + "captcha:id:" + challenge,
        )
    except RedisError:
        raise HTTPException(503) from None
    if not saved or len(code) != 5 or not code.isascii():
        return False
    expected = digest(challenge + code.upper())
    return secrets.compare_digest(
        saved, expected.encode() if isinstance(saved, bytes) else expected
    )
