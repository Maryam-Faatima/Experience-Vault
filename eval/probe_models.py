"""Check which models your API keys can really use, and why a JSON request fails.

    python -m eval.probe_models

Prints the Groq and Gemini models your keys can see, then sends one tiny JSON request to the model
configured in .env (GROQ_MODEL / GEMINI_MODEL) and shows the provider's own error text.
"""
import httpx

from app.config import settings


def first(keys: str) -> str:
    return (keys or "").split(",")[0].strip()


def groq():
    key = first(settings.groq_api_key)
    print(f"\n== Groq (configured model: {settings.groq_model})")
    if not key:
        print("no GROQ_API_KEY in .env"); return
    h = {"Authorization": f"Bearer {key}"}
    r = httpx.get("https://api.groq.com/openai/v1/models", headers=h, timeout=30)
    print("models endpoint:", r.status_code)
    if r.status_code == 200:
        ids = sorted(m["id"] for m in r.json().get("data", []))
        print("available:", ", ".join(ids))
    base = {"model": settings.groq_model, "temperature": 0,
            "messages": [{"role": "system", "content": "Reply with a JSON object."},
                         {"role": "user", "content": 'Return {"ok": true} and nothing else.'}]}
    for label, extra in (("with response_format=json_object", {"response_format": {"type": "json_object"}}), ("without response_format", {})):
        r = httpx.post("https://api.groq.com/openai/v1/chat/completions", headers=h, json={**base, **extra}, timeout=60)
        print(f"- {label}: HTTP {r.status_code} {r.text[:300].replace(chr(10), ' ')}")


def gemini():
    key = first(settings.gemini_api_key)
    print(f"\n== Gemini (configured model: {settings.gemini_model})")
    if not key:
        print("no GEMINI_API_KEY in .env"); return
    r = httpx.get("https://generativelanguage.googleapis.com/v1beta/models", params={"key": key, "pageSize": 200}, timeout=30)
    print("models endpoint:", r.status_code)
    if r.status_code == 200:
        names = sorted(m["name"].split("/")[-1] for m in r.json().get("models", [])
                       if "generateContent" in m.get("supportedGenerationMethods", []))
        print("available:", ", ".join(names))
    body = {"contents": [{"role": "user", "parts": [{"text": 'Return {"ok": true} and nothing else.'}]}],
            "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}}
    r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent",
                   params={"key": key}, json=body, timeout=60)
    print(f"- JSON request: HTTP {r.status_code} {r.text[:300].replace(chr(10), ' ')}")


if __name__ == "__main__":
    groq()
    gemini()
