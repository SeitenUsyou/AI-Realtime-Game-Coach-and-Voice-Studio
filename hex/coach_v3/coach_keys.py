"""Explicit, per-user Windows Credential Manager store for this coach only.

Never enumerate credentials, return a secret to the UI or mirror the vault into a project.
The public identifiers are random revisions, unrelated to the secret. Each use is bound to the
provider and purpose chosen by the server, even if another page replaces an entry mid-edit.
"""
from __future__ import annotations

import ctypes as C
from ctypes import wintypes as W
import hashlib
import json
import re
import secrets
import threading
import time

SLOTS = ("minimax-admin", "minimax-game", "minimax-chat", "dashscope-game",
         "dashscope-chat", "dashscope-asr")
TARGET = "AI-Game-Coach.Hex/v1/"
KEY = re.compile(r"[A-Za-z0-9_.~+/=-]{12,1536}")
REV = re.compile("[0-9a-f]{24}")
_LOCK = threading.RLock()
GENERIC, LOCAL_MACHINE, NOT_FOUND = 1, 2, 1168
MAX_BLOB = 2560


class Unavailable(Exception):
    """Fixed human-readable messages only."""


class _Credential(C.Structure):
    _fields_ = [("Flags", W.DWORD), ("Type", W.DWORD), ("TargetName", W.LPWSTR),
                ("Comment", W.LPWSTR), ("LastWritten", W.FILETIME), ("CredentialBlobSize", W.DWORD),
                ("CredentialBlob", C.POINTER(C.c_ubyte)), ("Persist", W.DWORD), ("AttributeCount", W.DWORD),
                ("Attributes", C.c_void_p), ("TargetAlias", W.LPWSTR), ("UserName", W.LPWSTR)]


class Windows:
    """One target per service. LOCAL_MACHINE persists only for this Windows user on this PC."""
    def __init__(self):
        self.dll = None

    def _open(self):
        if self.dll is None:
            api = C.WinDLL("advapi32.dll", use_last_error=True, winmode=0x800)
            ptr = C.POINTER(_Credential)
            api.CredReadW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, C.POINTER(ptr)]
            api.CredReadW.restype = W.BOOL
            api.CredWriteW.argtypes = [ptr, W.DWORD]
            api.CredWriteW.restype = W.BOOL
            api.CredDeleteW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD]
            api.CredDeleteW.restype = W.BOOL
            api.CredFree.argtypes = [C.c_void_p]
            api.CredFree.restype = None
            self.dll = api
        return self.dll

    def read(self, name):
        api = self._open()
        ptr = C.POINTER(_Credential)()
        if not api.CredReadW(name, GENERIC, 0, C.byref(ptr)):
            if C.get_last_error() == NOT_FOUND:
                return None
            raise OSError()
        try:
            row = ptr.contents
            size = row.CredentialBlobSize
            if row.Type != GENERIC or row.Persist != LOCAL_MACHINE or not 0 < size <= MAX_BLOB or not row.CredentialBlob:
                raise ValueError()
            return C.string_at(row.CredentialBlob, size)
        finally:
            if ptr.contents.CredentialBlob and 0 < ptr.contents.CredentialBlobSize <= MAX_BLOB:
                C.memset(ptr.contents.CredentialBlob, 0, ptr.contents.CredentialBlobSize)
            api.CredFree(ptr)

    def write(self, name, raw):
        if not 0 < len(raw) <= MAX_BLOB:
            raise ValueError()
        buf = (C.c_ubyte * len(raw)).from_buffer_copy(raw)
        try:
            item = _Credential(Type=GENERIC, TargetName=name, Persist=LOCAL_MACHINE, UserName="LoLCoach",
                               CredentialBlobSize=len(raw), CredentialBlob=buf)
            if not self._open().CredWriteW(C.byref(item), 0):
                raise OSError()
        finally:
            C.memset(buf, 0, len(buf))

    def forget(self, name):
        if not self._open().CredDeleteW(name, GENERIC, 0) and C.get_last_error() != NOT_FOUND:
            raise OSError()


_STORE = Windows()
ERROR = "Windows 凭据管理器不可用。没有改用明文文件。请检查 Windows 账号，或取消自动保存后仅本次填写。"
UPDATED = "这把密钥已在其他页面更改。请刷新页面核对后再试。"


def _workspace(slot, space):
    if not slot.startswith("dashscope-"):
        return ""
    if type(space) is not str or not re.fullmatch("[a-z0-9][a-z0-9-]{0,61}[a-z0-9]", space.strip()):
        raise Unavailable("请先填写百炼北京的业务空间 ID。")
    return hashlib.sha256(space.strip().encode("ascii")).hexdigest()


def _read(slot):
    if slot not in SLOTS:
        raise ValueError()
    raw = _STORE.read(TARGET + slot)
    if raw is None:
        return {"revision":""}
    row = json.loads(raw.decode("ascii"))
    if (row.get("slot") != slot or not REV.fullmatch(row["revision"]) or
            not KEY.fullmatch(row["key"]) or type(row["binding"]) is not str):
        raise ValueError()
    return row


def manage(data, blocked):
    """Only status, replace and forget. No reveal, no arbitrary target and no cloud calls."""
    try:
        if type(data) is not dict:
            raise ValueError()
        with _LOCK:
            if blocked():
                raise Unavailable("请在局外管理密钥。")
            if data == {"action":"status"}:
                return dict(ok=True, revisions={name:_read(name)["revision"] for name in SLOTS})
            op, slot = data.get("action"), data.get("slot")
            if slot not in SLOTS or op not in ("save","forget"):
                raise ValueError()
            fields = {"action","slot","revision"}
            if set(data) != (fields | {"key","space"} if op == "save" else fields):
                raise ValueError()
            old = _read(slot)
            if old["revision"] != data["revision"]:
                raise Unavailable(UPDATED)
            if op == "save":
                key = data.pop("key")
                if type(key) is not str or not KEY.fullmatch(key):
                    raise Unavailable("请核对密钥格式。原记录未更改。")
                binding = _workspace(slot, data["space"])
                rev = secrets.token_hex(12)
                record = dict(slot=slot, revision=rev, binding=binding, key=key)
                if blocked():
                    raise Unavailable("已进入准备阶段，保存取消。")
                _STORE.write(TARGET + slot, json.dumps(record, separators=(",",":")).encode("ascii"))
                if _read(slot) != record:
                    raise OSError()
                return dict(ok=True, revision=rev, message="已保存到此 Windows 用户的凭据管理器。")
            if not old["revision"] or blocked():
                raise Unavailable("未执行删除，请核对当前状态。")
            _STORE.forget(TARGET + slot)
            if _read(slot)["revision"]:
                raise OSError()
            return dict(ok=True, revision="", message="已忘记本机保存的密钥。平台上的密钥仍然有效。")
    except Unavailable as exc:
        return dict(ok=False, message=str(exc))
    except Exception:
        return dict(ok=False, message=ERROR)


def resolve(data, slot, field="key"):
    """Call only in the corresponding manually authorized operation. Blank is never a saved-key selector."""
    if "stored" not in data:
        return data.get(field, "")
    rev = data.get("stored")
    if (slot not in SLOTS or type(rev) is not str or not REV.fullmatch(rev)
            or data.get(field, "") != ""):
        raise Unavailable("密钥来源有冲突，请重新选择。")
    try:
        with _LOCK:
            row = _read(slot)
            if row["revision"] != rev:
                raise Unavailable(UPDATED)
            if row["binding"] != _workspace(slot, data.get("space","")):
                raise Unavailable("已保存的密钥属于其他业务空间。请核对 ID 或输入当前空间的密钥。")
            return row["key"]
    except Unavailable:
        raise
    except Exception:
        raise Unavailable(ERROR) from None


def voice_slot(model, chat=False):
    if model in ("speech-2.8-hd","speech-2.8-turbo"):
        return "minimax-chat" if chat else "minimax-game"
    if model == "cosyvoice-v3.5-flash":
        return "dashscope-chat" if chat else "dashscope-game"
    raise Unavailable("云端模型未识别，请重新选择。")


def profile(data, actor, blocked):
    """A role may have one MiniMax ID and one CosyVoice ID. ID metadata stays off /api/state."""
    try:
        if (type(data) is not dict or type(actor) is not str or
                not re.fullmatch("[a-zA-Z0-9_.-]{1,64}",actor) or data.get("actor")!=actor):
            raise Unavailable("当前角色已切换，未读写其他角色的音色。")
        action, model = data.get("action"), data.get("model")
        if action=="chat-model" and data.get("context")=="chat" and set(data)=={"actor","context","action"}:
            with _LOCK:
                if blocked():raise Unavailable("仅在局外加载音色。")
                choices=[]
                for source in ("minimax","cosy35"):
                    raw=_STORE.read(TARGET+"voice/"+source+"/"+actor)
                    if raw:
                        row=json.loads(raw.decode("ascii"))
                        if row["provider"]==source and row["actor"]==actor:
                            voice_slot(row["model"],True)
                            choices.append((int(row["saved"]),row["model"]))
                return dict(ok=True,model=max(choices)[1] if choices else "")
        common = {"action","context","model","actor"}
        if (action not in ("lookup-voice","bind-voice","unbind-voice") or
                data.get("context") not in ("game","chat")):
            raise Unavailable("请从当前角色的音色栏操作。")
        ali = voice_slot(model) == "dashscope-game"
        provider = "cosy35" if ali else "minimax"
        name = TARGET + "voice/" + provider + "/" + actor
        fields = common if action=="lookup-voice" else common | {"revision"}
        if set(data) != (fields | {"voice","space"} if action=="bind-voice" else fields):
            raise Unavailable("请核对音色绑定选项。")
        def checked(row):
            voice, space = row.get("voice"), row.get("space")
            if (type(voice) is not str or not re.fullmatch(
                    r"[A-Za-z0-9_.-]{2,128}" if ali else r"[A-Za-z0-9()_. -]{2,256}",voice)
                    or re.match(r"(?i)^(?:sk[-_]|bearer |api[-_]?key|admin[-_]?key)",voice)
                    or not voice.strip() or type(space) is not str or (not ali and space)):
                raise Unavailable("请只填写音色 ID，不能填写 API Key、网址或本机路径。")
            if ali:
                _workspace("dashscope-game",space)
            return voice, space
        with _LOCK:
            if blocked():raise Unavailable("仅在局外管理角色音色。")
            raw = _STORE.read(name)
            previous = json.loads(raw.decode("ascii")) if raw else {}
            rev = previous.get("revision","")
            if raw and (not REV.fullmatch(rev) or previous["actor"]!=actor or previous["provider"]!=provider):
                raise ValueError()
            if action=="lookup-voice":
                voice, space = checked(previous) if raw else ("","")
                return dict(ok=True,revision=rev,voice=voice,space=space)
            if rev != data["revision"]:
                raise Unavailable("音色绑定已更改，重新打开页面再操作。")
            if action=="unbind-voice":
                if not rev:raise Unavailable("当前角色还没有绑定音色。")
                _STORE.forget(name)
                if _STORE.read(name) is not None:raise OSError()
                return dict(ok=True,revision="",message="已解除本机绑定，未删除平台音色。")
            voice, space = checked(data)
            rev = secrets.token_hex(12)
            # Never persist a key pasted into a voice ID field.
            for slot in SLOTS:
                if _read(slot).get("key")==voice:
                    raise Unavailable("此处只能填写音色 ID。")
            record = dict(actor=actor,provider=provider,voice=voice,space=space,revision=rev,model=model,saved=time.time_ns())
            blob = json.dumps(record,separators=(",",":")).encode("ascii")
            if blocked():raise Unavailable("已进入准备阶段，绑定取消。")
            _STORE.write(name,blob)
            if _STORE.read(name)!=blob:raise OSError()
            return dict(ok=True,revision=rev,message="已绑定，今后选用这个角色的自定义音色时会自动填入。")
    except Unavailable as exc:
        return dict(ok=False,message=str(exc))
    except Exception:
        return dict(ok=False,message="无法读写此 Windows 用户的本机音色绑定。未改用明文文件。")


# One independent conversation for each role and room. No dialog body, authorization or key here.
_WEB={"chatgpt":"https://chatgpt.com/c/","gemini":"https://gemini.google.com/app/","claude":"https://claude.ai/chat/"}
_CLI=("codex-local","codex-live","neon","opus","claude-code")


def _destination(row):
    p,t,a=(row.get(k) for k in ("provider","target","alias"))
    if (not all(type(x) is str for x in (p,t,a)) or len(a)>35 or
            re.search(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069]",a) or
            re.search(r"(?i)(?:sk[-_]|bearer\s|api[-_]?key|admin[-_]?key|ghp_|AIza|[a-z]:\\)",a+" "+t)):
        raise Unavailable("只保存有效的对话 ID 和简短备注，请勿粘贴密钥。")
    if p in _WEB:
        if not re.fullmatch(re.escape(_WEB[p])+r"[A-Za-z0-9_-]{5,128}",t):raise ValueError()
    elif p not in _CLI or not re.fullmatch(r"[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}",t,re.ASCII):
        raise ValueError()
    return dict(provider=p,target=t,alias=a)


def _family(provider):
    if provider in ("neon","opus"):return "agy"
    if provider in ("codex-live","codex-local"):return "codex"
    return provider

_ROOM_ROLES=("gpt","gemini","claude","grok","deepseek","kimi","qwen")

def _room_conflict(fields, match, actor):
    # Inspect only the coach's known slots. No session enumeration or provider access.
    for game in (not match,match):
        if game and fields["provider"] not in _CLI:continue
        prefix=TARGET+("game-conversation/" if game else "conversation/")
        for name in _ROOM_ROLES:
            if game==match and name==actor:continue
            raw=_STORE.read(prefix+name)
            if not raw:continue
            other=_destination(json.loads(raw.decode("ascii")))
            if fields["target"]!=other["target"] or _family(fields["provider"])!=_family(other["provider"]):continue
            if game!=match:
                return "该对话已用于"+("局内" if game else "局外")+"。请为局内和局外选两条不同的对话。"
            return "该对话已绑定给另一角色。请换一条对话，或先解除原角色的本机绑定。"
    return ""


def conversation(data,actor,blocked,*,match=False):
    try:
        if (type(actor) is not str or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,64}",actor)
                or data.get("actor")!=actor):
            raise Unavailable("角色已切换，请重新打开指定对话。")
        action=data["action"]
        keys={"action","actor"}
        if action!="lookup-target":keys.add("revision")
        if action=="bind-target":keys.update(("alias","provider","target"))
        if action not in ("lookup-target","bind-target","unbind-target") or set(data)!=keys:raise ValueError()
        name=TARGET+("game-conversation/" if match else "conversation/")+actor
        with _LOCK:
            if blocked():raise Unavailable("请在局外管理对话绑定。")
            raw=_STORE.read(name)
            row=json.loads(raw.decode("ascii")) if raw else {}
            rev=row.get("revision","")
            if raw and (row.get("actor")!=actor or not REV.fullmatch(rev)):raise ValueError()
            if action=="lookup-target":
                result=dict(ok=True,revision=rev)
                if raw:
                    fields=_destination(row)
                    result.update(fields)
                    conflict=_room_conflict(fields,match,actor)
                    if conflict:result["conflict"]=conflict
                return result
            if rev!=data["revision"]:
                raise Unavailable("另一窗口已更改该角色的绑定，请重新打开后核对。")
            if action=="unbind-target":
                if not raw:raise Unavailable("这个角色没有绑定对话。")
                _STORE.forget(name)
                if _STORE.read(name) is not None:raise OSError()
                return dict(ok=True,revision="",message="已解除本机绑定，原对话保留。")
            fields=_destination(data)
            if match and fields["provider"] not in ("codex-local","neon","opus","claude-code"):raise ValueError()
            conflict=_room_conflict(fields,match,actor)
            if conflict:raise Unavailable(conflict)
            for k in SLOTS:
                secret=_read(k).get("key")
                if secret and (secret in fields["alias"] or secret in fields["target"]):
                    raise Unavailable("请移除密钥后再保存。")
            if raw and _destination(row)==fields:return dict(ok=True,revision=rev)
            rev=secrets.token_hex(12)
            blob=json.dumps(dict(actor=actor,revision=rev,**fields),separators=(",",":")).encode("ascii")
            if blocked():raise Unavailable("进入准备阶段，未绑定。")
            _STORE.write(name,blob)
            if _STORE.read(name)!=blob:raise OSError()
            return dict(ok=True,revision=rev)
    except Unavailable as exc:
        return dict(ok=False,message=str(exc))
    except Exception:
        return dict(ok=False,message="未能核实对话绑定。请检查目标格式和本机凭据管理器。")
