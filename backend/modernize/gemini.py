import os
import re

import httpx

from .workspace import WorkspaceError

DEFAULT_MODEL = "gemini-3.1-flash-lite"
API = "https://generativelanguage.googleapis.com/v1beta/models"
SCHEMA_FIELDS = {"type", "enum", "properties", "required", "additionalProperties",
                 "items", "minItems", "maxItems", "anyOf", "minimum", "maximum"}


def configuration():
    model = os.getenv("MODERNIZE_GEMINI_MODEL", DEFAULT_MODEL).strip()
    if not re.fullmatch(r"gemini-[a-z0-9.-]+", model):
        raise WorkspaceError("Set MODERNIZE_GEMINI_MODEL to a Gemini model ID.")
    return model, os.getenv("GEMINI_API_KEY", "").strip()


def status():
    try:
        model, key = configuration()
    except WorkspaceError as exc:
        return {"available": False, "model": DEFAULT_MODEL, "detail": str(exc)}
    return {"available": bool(key), "model": model,
            "detail": "API key configured. Google checks access when you request a plan."
            if key else "Set GEMINI_API_KEY on the backend to use Gemini."}


def response_schema(schema):
    full_schema = schema.model_json_schema()
    definitions = full_schema.get("$defs", {})

    def convert(node):
        if "$ref" in node:
            return convert(definitions[node["$ref"].rsplit("/", 1)[-1]])
        result = {key: value for key, value in node.items() if key in SCHEMA_FIELDS}
        if "properties" in node:
            result["properties"] = {name: convert(value) for name, value in node["properties"].items()}
        if "items" in node:
            result["items"] = convert(node["items"])
        if "anyOf" in node:
            result["anyOf"] = [convert(value) for value in node["anyOf"]]
        return result

    return convert(full_schema)


def error_message(response):
    code = response.status_code
    if code in {400, 401, 403}:
        try:
            details = response.json().get("error", {}).get("details", [])
        except ValueError:
            details = []
        reasons = {item.get("reason") for item in details if isinstance(item, dict)}
        if code in {401, 403} or reasons & {"API_KEY_INVALID", "API_KEY_SERVICE_BLOCKED", "ACCESS_TOKEN_TYPE_UNSUPPORTED"}:
            return "Google rejected the Gemini key or its permissions. Check the backend key and model access in Google AI Studio."
        return "Gemini rejected the request. Check the selected model and try a smaller scope."
    if code == 404:
        return "The configured Gemini model is unavailable to this API key. Pick a model available in Google AI Studio."
    if code == 429:
        return "Google reported a Gemini quota or rate limit. Check usage in Google AI Studio and retry when capacity is available."
    if code >= 500:
        return "Gemini is temporarily unavailable. Try again shortly."
    return "Gemini could not complete the request."


def generate(schema, system_prompt, user_prompt):
    model, key = configuration()
    if not key:
        raise WorkspaceError("Set GEMINI_API_KEY on the backend before generating a Gemini plan.")
    data = {
        "systemInstruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {"maxOutputTokens": 4096, "responseMimeType": "application/json",
                             "responseJsonSchema": response_schema(schema)},
    }
    if model.startswith("gemini-3.1-flash-lite"):
        data["generationConfig"]["thinkingConfig"] = {"thinkingLevel": "MINIMAL"}
    try:
        with httpx.Client(timeout=httpx.Timeout(120, connect=10), trust_env=False) as client:
            response = client.post(f"{API}/{model}:generateContent",
                                   headers={"x-goog-api-key": key}, json=data)
    except httpx.HTTPError:
        raise WorkspaceError("Could not reach Gemini. Check your connection and try again.") from None
    if not response.is_success:
        raise WorkspaceError(error_message(response))
    try:
        candidate = response.json()["candidates"][0]
        if candidate.get("finishReason") not in {None, "STOP"}:
            raise WorkspaceError("Gemini did not finish the response. Try a smaller file or request.")
        text = "".join(part["text"] for part in candidate["content"]["parts"]
                       if "text" in part and not part.get("thought"))
        return schema.model_validate_json(text)
    except WorkspaceError:
        raise
    except (KeyError, IndexError, TypeError, ValueError):
        raise WorkspaceError("Gemini did not return a valid structured response. Try a narrower request.") from None
