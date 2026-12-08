from core.ai_client import key_present


def ai_key(request):
    """`no_ai_key` is True when there is no usable Gemini key (Demo Mode, AD-10.3). Never the key itself."""
    return {"no_ai_key": not key_present()}
