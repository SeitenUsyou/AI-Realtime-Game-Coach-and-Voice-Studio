"""Revoke on role change. Restoration is local and never submits a request."""
from __future__ import annotations

import json
import re
import secrets

SCOPES = ("game", "chat", "bound")
CLOUD_SLOTS = ("minimax-game", "minimax-chat", "dashscope-game", "dashscope-chat")
FAIL = "未能保存云端授权。请检查本机凭据，或取消记住后仅本次启用。"
STALE = "授权与当前角色、密钥或音色不符，请重新核对。"


class ConsentError(Exception):
    pass


class Book:
    """A random local receipt and a matching Windows record are both required.

    There is only one current receipt per purpose, never a list of prior actors.
    No secret, voice ID or conversation data belongs in settings or /api/state.
    The caller serializes writes with the audio mode lock.
    """

    def __init__(self, cfg, keys, cloud, commit):
        self.cfg, self.keys, self.cloud, self.commit = cfg, keys, cloud, commit

    def _name(self, scope):
        if scope not in SCOPES:
            raise ConsentError(STALE)
        return self.keys.TARGET + "speech-consent/v1/" + scope

    def receipts(self):
        data = self.cfg.get("speech_grants")
        if type(data) is not dict:
            return {}
        return {s: r for s, r in data.items() if s in SCOPES and type(r) is dict
                and set(r) == {"slot", "rev"} and r["slot"] in CLOUD_SLOTS
                and type(r["rev"]) is str and self.keys.REV.fullmatch(r["rev"])}

    def status(self):
        receipts = self.receipts()
        return {scope: scope in receipts for scope in SCOPES}

    def clear(self, *scopes):
        index = self.receipts()
        remove = [s for s in scopes if s in index]
        if not remove:
            return True
        self.cfg["speech_grants"] = {s:r for s,r in index.items() if s not in remove}
        # Either half is sufficient to invalidate, including when the vault is unavailable.
        persisted = self.commit() is True
        removed = True
        with self.keys._LOCK:
            for scope in remove:
                try:
                    self.keys._STORE.forget(self._name(scope))
                except Exception:
                    removed = False
        return persisted or removed

    def _profile(self, actor, model, custom):
        if not custom:
            return {}
        result = self.keys.profile(dict(action="lookup-voice", context="chat", actor=actor, model=model),
                                   actor, lambda: False)
        if not result.get("ok"):
            raise ConsentError(STALE)
        return result

    def _check(self, row, scope, actor):
        k = self.keys
        if row["schema"] != 1 or row["scope"] != scope or row["actor"] != actor:
            raise ConsentError(STALE)
        model, preset, slot = row["model"], row["preset"], row["slot"]
        if model not in self.cloud.MODELS or preset not in self.cloud.VOICES:
            raise ConsentError(STALE)
        if slot not in (k.voice_slot(model), k.voice_slot(model, True)) or (
                scope == "game" and slot != k.voice_slot(model)):
            raise ConsentError(STALE)
        if not k.REV.fullmatch(row["stored"]):
            raise ConsentError(STALE)
        custom = model.startswith("cosyvoice-") or preset == "custom"
        if (not custom and row["voice"] != preset) or (
                not model.startswith("cosyvoice-") and row["space"]):
            raise ConsentError(STALE)
        profile = self._profile(actor, model, custom)
        if profile.get("revision", "") != row["profile"]:
            raise ConsentError(STALE)
        if row["profile"] and (row["voice"],row["space"]) != (profile["voice"],profile["space"]):
            raise ConsentError("输入的音色与已绑定音色不同。请先更新绑定或仅本次使用。")
        if scope == "bound" and (not row["profile"] or not k.REV.fullmatch(row["target"])):
            raise ConsentError(STALE)
        return row

    def _read(self, scope, actor):
        receipt = self.receipts().get(scope)
        if not receipt:
            return None
        raw = self.keys._STORE.read(self._name(scope))
        row = json.loads(raw.decode("ascii"))
        if row["rev"] != receipt["rev"] or row["slot"] != receipt["slot"]:
            raise ConsentError(STALE)
        return self._check(row, scope, actor)

    def save(self, scope, actor, data, account, slot, target=""):
        if data.get("remember") is not True:
            if not self.clear(scope):
                raise ConsentError("上次授权未能撤销，请检查本机存储。")
            return False
        if data.get("actor") != actor or not data.get("stored"):
            raise ConsentError("记住授权需使用已保存的普通密钥。可勾选保存密钥，或取消记住后仅本次启用。")
        if (data.get("accept") is not True or data.get("model") != account.model
                or data.get("preset") != account.preset):
            raise ConsentError(STALE)
        if account.preset == "custom" and not account.ali and data.get("acceptFirstUse") is not True:
            raise ConsentError("复刻音色首次收费需单独确认。")
        if (account.voice == account.key or
                re.match(r"(?i)^(sk[-_]|bearer |api[-_]?key|admin[-_]?key)", account.voice)):
            raise ConsentError("请检查音色 ID。")
        k = self.keys
        try:
            with k._LOCK:
                if slot not in CLOUD_SLOTS or k.resolve(data, slot) != account.key:
                    raise ConsentError(STALE)
                profile = self._profile(actor, account.model, account.ali or account.preset == "custom")
                row = dict(schema=1, scope=scope, actor=actor, slot=slot, model=account.model,
                           preset=account.preset, stored=data["stored"], voice=account.voice,
                           space=account.space if account.ali else "", profile=profile.get("revision", ""),
                           rev=secrets.token_hex(12), target=target)
                self._check(row, scope, actor)
                name = self._name(scope)
                raw = json.dumps(row, separators=(",", ":")).encode("ascii")
                k._STORE.write(name, raw)
                if k._STORE.read(name) != raw:
                    raise ConsentError(FAIL)
                index = self.receipts()
                index[scope] = {"rev":row["rev"], "slot":slot}
                self.cfg["speech_grants"] = index
                if self.commit() is not True:
                    self.cfg["speech_grants"] = {s:r for s,r in index.items() if s != scope}
                    k._STORE.forget(name)
                    raise ConsentError(FAIL)
                self.watch(scope, account)
                return True
        except ConsentError:
            raise
        except Exception:
            raise ConsentError(FAIL) from None

    def watch(self, scope, account):
        """A permanent provider rejection invalidates only the exact grant it rejected."""
        receipt = self.receipts().get(scope)
        if not receipt:
            raise ConsentError(STALE)
        def rejected():
            with self.keys._LOCK:
                if self.receipts().get(scope) == receipt:
                    self.clear(scope)
        account.grant = scope
        account.on_denied = rejected

    def restore(self, scope, actor, session):
        # Startup cannot activate a bound conversation, change engine or call a provider.
        if scope not in ("game", "chat") or scope not in self.receipts() or session.account is not None:
            return
        try:
            with self.keys._LOCK:
                row = self._read(scope, actor)
                if scope == "game" and (row["model"], row["preset"]) != (
                        self.cfg["cloud_model"], self.cfg["cloud_voice"]):
                    session.reason = "当前不是已授权的云端模型或音色。"
                    return
                key = self.keys.resolve(dict(stored=row["stored"],space=row["space"]), row["slot"])
                account = self.cloud.Account(dict(cloud_model=row["model"], cloud_voice=row["preset"]),
                                             key, row["voice"], row["space"])
                account.slot = row["slot"]
                self.watch(scope, account)
                session.enable(account)
        except Exception:
            self.clear(scope)
            session.reason = "上次授权无法核对，保持字幕。请在局外重新确认。"

    def choices(self, plan):
        """Only send indices to the client, never trust its cached copy."""
        return sorted(self.sources(plan))

    def sources(self, plan):
        result = {}
        chat = self.cfg.get("chat_voice", {})
        scopes = ["bound"]
        if chat.get("mode") == "cloud":
            scopes.append("chat")
        if (chat.get("mode") == "follow" and self.cfg.get("tts_engine") == "cloud"
                and self.cfg.get("char_id") == plan["actor"]):
            scopes.append("game")
        with self.keys._LOCK:
            for scope in scopes:
                try:
                    row = self._read(scope, plan["actor"])
                    if not row or not row["profile"] or (scope=="bound" and row["target"] != plan["revision"]):
                        continue
                    if scope == "game" and (row["model"],row["preset"]) != (
                            self.cfg["cloud_model"],self.cfg["cloud_voice"]):
                        continue
                    self.keys.resolve(dict(stored=row["stored"],space=row["space"]), row["slot"])
                    for idx, choice in enumerate(plan["voices"]):
                        if (all(row[k] == choice[k] for k in ("model","stored","slot","voice"))
                                and row["profile"] == choice["voice_revision"]):
                            result.setdefault(idx, scope)
                except Exception:
                    continue
        return result
