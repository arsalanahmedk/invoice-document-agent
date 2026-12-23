"""Runtime settings: optional Gemini API key, held in server memory only.

Security rules for the key:
- It lives in this module's memory and nowhere else: never written to
  disk, never stored in the database, never logged, never returned by
  the API except masked (••••last4).
- It is lost on server restart. For a durable key use the
  GEMINI_API_KEY environment variable instead (e.g. on Render).
- There is no auth on the settings endpoints (demo scope): on a public
  deployment anyone could save/clear a key. Self-host for real use.
"""
import os

import httpx

GEMINI_MODEL_URL = ("https://generativelanguage.googleapis.com/v1beta/models/"
                    "gemini-2.5-flash:generateContent")

# The settings-panel key. Memory only, by design. Do not persist or log.
_settings_key = None


def mask_key(key):
    """'••••last4' — the only form of a key the API ever returns."""
    if not key:
        return None
    if len(key) <= 4:
        return "••••"
    return "••••" + key[-4:]


def set_key(key: str) -> None:
    global _settings_key
    _settings_key = key.strip()


def clear_key() -> None:
    """Clear the settings-panel key. An env-var key, if set, still applies."""
    global _settings_key
    _settings_key = None


def get_key():
    """Effective key: settings panel first, then GEMINI_API_KEY env var."""
    if _settings_key:
        return _settings_key
    return os.environ.get("GEMINI_API_KEY") or None


def key_source():
    if _settings_key:
        return "settings"
    if os.environ.get("GEMINI_API_KEY"):
        return "env"
    return None


def mode() -> str:
    return "gemini" if get_key() else "local"


def public_settings(database: str, database_warning=None) -> dict:
    """Settings as the API exposes them — masked key only, never the key."""
    return {
        "mode": mode(),                       # "local" | "gemini"
        "key_masked": mask_key(get_key()),    # "••••last4" | None
        "key_source": key_source(),           # "settings" | "env" | None
        "database": database,                 # "memory" | "postgres"
        "database_warning": database_warning,  # str | None, no credentials
    }


def test_gemini_key(key) -> dict:
    """One tiny Gemini call to check a key. Honest ok/fail, never echoes
    the key (it travels in a header, and error text here is generic)."""
    if not key:
        return {"ok": False,
                "detail": "No Gemini key set — paste one above or set "
                          "GEMINI_API_KEY, then test again."}
    try:
        resp = httpx.post(
            GEMINI_MODEL_URL,
            json={"contents": [{"parts": [{"text": "Reply with the word OK."}]}],
                  "generationConfig": {"maxOutputTokens": 8}},
            headers={"x-goog-api-key": key},
            timeout=20,
        )
    except httpx.HTTPError:
        return {"ok": False,
                "detail": "Could not reach Gemini (network error). "
                          "The key was not verified."}
    if resp.status_code == 200:
        return {"ok": True, "detail": "Key works — Gemini answered the test call."}
    if resp.status_code in (400, 401, 403):
        return {"ok": False,
                "detail": f"Gemini rejected this key (HTTP {resp.status_code}). "
                          "Check the key and try again."}
    return {"ok": False,
            "detail": f"Gemini returned HTTP {resp.status_code}; "
                      "the key was not verified."}
