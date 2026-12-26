"""Fixed loopback services only. No caller-selected URLs or proxy redirects."""
import http.client
import json

from .review import facts, normalize_review, prompt


def local(port, path, body=None, *, timeout=2, binary=False):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        payload = None if body is None else json.dumps(body, ensure_ascii=False).encode()
        connection.request("POST" if payload else "GET", path, payload, {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError(f"本机端口 {port} 返回 HTTP {response.status}")
        limit = 32_000_000 if binary else 2_000_000
        raw = response.read(limit + 1)
        if len(raw) > limit:
            raise ValueError("本机服务响应过大")
        if binary:
            return raw
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("本机服务格式不匹配")
        return data
    except (OSError, http.client.HTTPException, json.JSONDecodeError) as exc:
        raise ValueError(f"未连接本机服务 {port}，请检查它是否已启动") from exc
    finally:
        connection.close()


def online(port):
    try:
        health = local(port, "/api/health" if port == 9884 else "/health", timeout=.55)
        if port == 9884:
            return health.get("ok") is True and health.get("app") == "LoL 副屏教练 v3"
        return all(health.get(k) is True for k in ("ok", "loaded", "ckpt_exists"))
    except ValueError:
        return False


def lobby():
    if not online(9884):
        raise ValueError("请先打开本机副屏教练")
    state = local(9884, "/api/state")
    if state.get("live") or state.get("lcu", {}).get("phase") in ("InProgress", "GameStart", "Reconnect"):
        raise ValueError("对局中优先使用教练播报，请在局外操作")
    return state


def from_coach():
    state = lobby()
    recap = state.get("recap") or {}
    if not recap.get("facts"):
        raise ValueError("暂时没有已结束的对局。可手动导入历史复盘")
    row = facts(recap["facts"])
    result = {"match": row}
    if (recap.get("ai") or {}).get("voice"):
        result["review"] = normalize_review(recap["ai"], row, "副屏教练 AI")
        result["_source_keys"] = state.get("cfg", {}).get("keys")
    return result


def set_coach_voice(voice, speed, strength):
    state = lobby()
    if state.get("voice", {}).get("speaking"):
        raise ValueError("请等待教练播报结束")
    char, preset = voice.split("/")
    updates = dict(char_id=char, preset=preset, speed_factor=speed, emotion_alpha=strength)
    if not local(9884, "/api/cfg", {"updates": updates}).get("ok"):
        raise ValueError("教练未能保存设置")
    saved = local(9884, "/api/state").get("cfg", {})
    if not all(saved.get(k) == v for k, v in updates.items()):
        raise ValueError("未能确认设置已同步，请检查教练端")
    return {"ok": True}


def ollama(row, model, lang="zh"):
    response = local(11434, "/api/chat", {
        "model": model, "stream": False, "format": "json",
        "messages": [{"role": "user", "content": prompt(row, lang)}],
    }, timeout=100)
    try:
        candidate = json.loads(response["message"]["content"])
    except (TypeError, KeyError, json.JSONDecodeError) as exc:
        raise ValueError("本地模型未返回可读的 JSON，请重试或改用本地规则") from exc
    return normalize_review(candidate, row, "Ollama", lang)
