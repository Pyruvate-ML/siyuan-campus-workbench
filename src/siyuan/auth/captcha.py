"""验证码 / 风控识别（REQ-008，NFR-13：识别即停止，不绕过、不重试）。"""

from __future__ import annotations

CAPTCHA_MARKERS = ("验证码", "captcha", "verifyCode", "滑动验证", "二次验证")


def detect_captcha(html: str | None) -> bool:
    if not html:
        return False
    lowered = html.lower()
    return any(marker.lower() in lowered for marker in CAPTCHA_MARKERS)
