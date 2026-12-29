"""Explicit, one-message delivery to one user-pinned session. No conversation discovery."""
from collections import deque
import base64
import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
import weakref
from contextlib import contextmanager
import codex_proxy
import gpt_cli
import claude_cli

AGY={"neon":"gemini-4-neon-high","opus":"claude-opus-5-5-high"}
CODEX={"codex-local","codex-live"}
PROVIDERS=CODEX|set(AGY)|{"claude-code"}
THREAD=re.compile(r'(?i)[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}')
PRIVATE=re.compile(r"(?i)(?:\bsk-[\w-]{8,}|\bBearer +\S+|\b(?:AIza|gh[pso]_)\w+|(?:key|token|password|口令|密码|密钥)\s*[=:：]\s*\S+|[A-Za-z]:\\|PRIVATE KEY)")
BUSY=threading.Lock()
ERR="无法确认是否送达。请先看目标对话，不要重复发送。"
class RelayError(Exception):pass


class NotSent(RelayError):
    """Guaranteed failure before submitting a turn. Never use after turn/start or turn/steer."""

class Occupied(NotSent):
    """Only thread/resume can raise this. turn/start is never retried."""


_owners=weakref.WeakSet()
_held=set()
_retained={}


def _find_retained(target):
    with _owner_lock:
        for owner in _retained.values():
            if owner.target==target and not owner.closed:return owner
    return None


def release_retained(room=None):
    with _owner_lock:
        keys=list(_retained) if room is None else [room]
        owners=[_retained.pop(k) for k in keys if k in _retained]
    for owner in owners:
        owner.close()


def _connection_plan(room,target,action,alive):
    """Preflight one existing ID, or keep its own connection until explicit release or exit."""
    retained=_find_retained(target)
    with _owner_lock:
        if retained and _retained.get(room) is not retained:
            raise NotSent("另一侧已保持此对话，请让局内和局外各用一个 ID。未发送。")
    reserve=action in ("keep-codex","wait-codex")
    owner=retained or (Warm(target) if reserve else None)
    with _target_slot("codex-local",target,owner):
        routes=[]
        if owner:
            try:
                owner.call("codex-local",target,None,alive,checking=routes,wait_writer=action=="wait-codex")
                if not alive() or not owner.server or owner.closed:
                    raise NotSent("检查已取消或连接未能保持，未发送。")
            except Exception:
                if not retained:owner.close()
                raise
            if reserve and not retained:
                with _owner_lock:
                    previous=_retained.get(room)
                    _retained[room]=owner
                    owner.retained=True
                if previous:previous.close()
        else:
            with tempfile.TemporaryDirectory(prefix="coach-setup-",ignore_cleanup_errors=True) as folder:
                codex("codex-local",target,None,folder,alive,setup="verify",routes=routes)
        if not alive():raise NotSent("操作已取消，未发送。")
        path="本机共享服务" if routes==["shared"] else "教练直接连接"
        state="已保持此 ID，直到释放、连接失效或教练退出。" if owner else "可点「连接并保持」供稍后使用。"
        return dict(ok=True,target=target,message="检查通过 · "+path+"。"+state+"未发送消息、图片或设定。")
_owner_lock=threading.Lock()


@contextmanager
def _target_slot(provider,target,current=None):
    """One job per ID. Drop an idle child of this coach only, never its desktop owner."""
    if provider!="codex-local" or not target:
        yield
        return
    with _owner_lock:
        if target in _held:
            raise NotSent("这个对话已有教练请求，未发送。请等当前回复完成。")
        _held.add(target)
        peers=[w for w in _owners if w is not current and w.target==target]
    try:
        for peer in peers:
            with peer.guard:
                if peer.busy:raise NotSent("这个对话正在处理上一次请求，未发送。")
                if peer.server is not None:peer._dispose()
        yield
    finally:
        with _owner_lock:_held.discard(target)


def validate(data,*,card=False):
    provider=data.get("provider")
    dest=data.get("target")
    draft=data.get("text")
    if not isinstance(provider,str) or provider not in PROVIDERS:raise RelayError("请选择对应的登录入口")
    if not isinstance(dest,str) or not THREAD.fullmatch(dest) or dest!=data.get("confirmTarget"):
        raise RelayError("对话 ID 未确认，请核对目标")
    limit=2600 if card and provider!="codex-live" else 600
    if not isinstance(draft,str) or not draft.strip() or len(draft)>limit or PRIVATE.search(draft):
        raise RelayError("角色文件超出范围或包含敏感信息。" if card else "只发 1 至 600 字的文字，请先去掉密钥、私人路径等信息")
    if card and provider=="codex-live":raise RelayError("不向在办任务派发设定。")
    if data.get('confirmed') is not True or draft.strip().startswith("/") or re.search(r"[\x00-\x08\x0b-\x1f\u202a-\u202e\u2066-\u2069]",draft):
        raise RelayError("请确认普通文本消息。此入口不运行命令。")
    if data.get("idle") is not True and provider!="codex-live":
        raise RelayError("请先确认该对话处于空闲状态，忙碌时勿用独立进程恢复对话")
    return provider,dest.lower(),draft.strip()

def clean(text):
    if not isinstance(text,str) or PRIVATE.search(text):return ""
    return text.strip()[:3600]

def env():
    # Account sign-in is handled by the CLI. Do not fall back to metered API credentials.
    return {k:v for k,v in gpt_cli.child_env().items() if not k.upper().startswith(
        ('ANTHROPIC_','MINIMAX_','DASHSCOPE_','GEMINI_','CLAUDE_CODE_','GOOGLE_API_','GOOGLE_CLOUD_',
         'GOOGLE_GENAI_','GOOGLE_APPLICATION_CREDENTIALS','AZURE_OPENAI_','AWS_','VERTEX_')) and
         not k.upper().endswith(('_API_KEY','_TOKEN','_SECRET','_PASSWORD'))}

def delivered(answer, picture):
    # Structured, locally built coach requests may yield large JSON, ordinary chats never do.
    if picture is None:return outcome(answer)
    if not isinstance(answer,str) or not answer.strip() or len(answer)>64000 or PRIVATE.search(answer):
        raise RelayError("局内对话没有返回可用的答复，请在原对话核对。")
    return dict(ok=True,reply=answer.strip())

def outcome(answer,mode="已收到本次回复"):
    answer=clean(answer)
    return dict(ok=True,reply=answer,message=mode if answer else "目标已接收，回复为空或含敏感标记。请在目标对话查看。")

def start_proxy(exe,cwd):
    return codex_proxy.Proxy(exe,cwd,env())


def _preflight(s,method,params,deadline,alive):
    if not alive():raise NotSent("检查已取消，未发送。")
    try:
        return s.rpc(method,params,deadline,alive)
    except gpt_cli.Cancelled:raise NotSent("检查已取消，未发送。") from None
    except TimeoutError:raise NotSent("已连接 Codex，核对目标超时，未发送。稍后可点「检查对话」。") from None
    except gpt_cli.LoginRequired:raise NotSent("登录状态已变化，未发送。请在账号登录页核对。") from None
    except Exception as e:
        reason=getattr(e,"reason","")
        msg={
            "occupied":"原对话被其他进程占用，未发送。请在持有它的客户端结束该连接，再点「检查对话」。无需删除或重新绑定。",
            "empty":"该对话尚未保存到本机，未发送。可点「新建专用对话」，不用先发一条消息。",
            "missing":"本机找不到指定对话，未发送。请核对 Codex 对话 ID、账号和所在设备。",
            "interface":"当前 Codex 版本不支持这一步，未发送。请检查客户端版本。",
            "permission":"Codex 访问本机对话的权限不足，未发送。请核对当前 Windows 用户及目录访问权限。",
            "revoked":"登录或网络授权已发生变化，未发送。请先在账号登录页检查连接。",
            "busy":"目标仍在工作，未发送。请等原对话完成后再检查。",
        }.get(reason)
        if not msg:
            step={"thread/read":"查找对话","thread/turns/list":"核对对话状态","thread/resume":"以只读方式续接指定对话",
                  "account/read":"核实当前账号","thread/start":"创建本机对话","thread/name/set":"保存新对话"}[method]
            msg="已连接 Codex，但无法"+step+"，未发送。原绑定未改。请用「检查对话」复查。"
        if method=="thread/resume" and reason=="occupied":
            raise Occupied(msg) from None
        raise NotSent(msg) from None


def _readonly(reply,target):
    current=reply.get("thread") or {}
    policy=reply.get("sandbox") or {}
    if (not isinstance(target,str) or not THREAD.fullmatch(target) or current.get("id")!=target
            or current.get("ephemeral") or (current.get("status") or {}).get("type")!="idle"
            or reply.get("modelProvider")!="openai" or current.get("modelProvider","openai")!="openai"
            or reply.get("approvalPolicy")!="never" or policy.get("type")!="readOnly"
            or policy.get("networkAccess",False) is not False):
        raise NotSent("未能以只读权限接入指定空闲对话，未发送。请检查对话状态或新建专用对话。")


def _connect_target(s,target,live,deadline,alive,*,require_empty=False):
    """Review the latest turn status only. Never fall back to another thread or steer an idle one."""
    info=_preflight(s,"thread/read",{"threadId":target,"includeTurns":False},deadline,alive).get("thread") or {}
    if info.get("id")!=target or info.get("ephemeral") or info.get("modelProvider")!="openai":
        raise NotSent("无法确认指定对话、平台或账号，未发送。请检查目标。")
    status=(info.get("status") or {}).get("type")
    if status not in ("idle","active","notLoaded"):raise NotSent("目标状态异常，未发送。")
    if getattr(s,"shared",False) is True and not live and status=="notLoaded":
        raise NotSent("原对话被其他进程占用，未发送。当前共享服务没有加载这个 ID。请在持有它的客户端结束连接，再点「检查对话」。")
    if live and status=="notLoaded":raise NotSent("当前共享服务未打开这个对话，未发送。")
    turns=_preflight(s,"thread/turns/list",{"threadId":target,"limit":1,"sortDirection":"desc","itemsView":"notLoaded"},deadline,alive)
    rows=turns.get("data")
    if not isinstance(rows,list) or len(rows)>1 or (require_empty and rows):
        raise NotSent("本机无法核实对话记录，未发送。请检查目标。")
    head=rows[0] if rows else {}
    if not isinstance(head,dict) or (rows and head.get("status") not in ("completed","failed","interrupted","inProgress")):
        raise NotSent("无法核实对话是否空闲，未发送。")
    active=head.get("status")=="inProgress"
    if active or status=="active":
        if not live or not active or status!="active" or not head.get("id"):
            raise NotSent("目标正在工作或状态不同步，未发送。请等原对话结束。")
        return head["id"]
    if live:raise NotSent("指定对话当前没有在办任务，未发送。需要续聊请用空闲入口。")
    resumed=_preflight(s,"thread/resume",{"threadId":target,"excludeTurns":True,"approvalPolicy":"never",
                                          "modelProvider":"openai","sandbox":"read-only"},deadline,alive)
    _readonly(resumed,target)
    return None


def _empty_target(s,room,alive):
    # Naming materializes an empty thread without a first prompt. No filesystem or transcript edits.
    deadline=time.monotonic()+24
    home=Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir())/"AI Game Coach"/"Hex"/"CodexChat"
    try:
        if not home.is_absolute():raise OSError()
        home.mkdir(parents=True,exist_ok=True)
        if home.is_symlink() or not home.is_dir():raise OSError()
    except OSError:raise NotSent("无法创建教练对话目录，未发送。请检查本机目录权限。") from None
    reply=_preflight(s,"thread/start",dict(cwd=str(home),ephemeral=False,sandbox="read-only",
                     approvalPolicy="never",modelProvider="openai"),deadline,alive)
    thread=reply.get("thread") or {}
    target=thread.get("id")
    _readonly(reply,target)
    if thread.get("turns") or thread.get("ephemeral") is not False:
        raise NotSent("未确认新建的是持久化空对话，未发送。")
    title=("海斗 · 局内专用" if room=="match" else "语音教练 · 局外专用")+" · "+target[-6:]
    _preflight(s,"thread/name/set",{"threadId":target,"name":title},deadline,alive)
    return target


# Bound conversations can override a model on their next idle turn. Model discovery
# opens no thread, stores no identity, and sends no prompt. Never steer another task.
_catalog_snapshot=[]
_catalog_lock=threading.Lock()
_MODEL_CODE=re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,93}")
_EFFORTS=("none","minimal","low","medium","high","xhigh")

def model_rows(server,deadline,alive):
    rows={}
    seen=set()
    cursor=None
    for _ in range(10):
        if not alive():raise NotSent("模型读取已取消，未发送。")
        params={"limit":100,"includeHidden":False}
        if cursor:params["cursor"]=cursor
        try:
            page=server.rpc("model/list",params,deadline,alive)
            items=page.get("data")
            if not isinstance(items,list):raise ValueError()
        except Exception:
            raise NotSent("无法读取当前账号的 GPT 模型列表，未发送。请检查登录再刷新列表。") from None
        for raw in items:
            if not isinstance(raw,dict) or raw.get("hidden"):continue
            name=raw.get("model") or raw.get("id")
            if (not isinstance(name,str) or not _MODEL_CODE.fullmatch(name) or PRIVATE.search(name)
                    or name in rows):continue
            supported=raw.get("supportedReasoningEfforts")
            efforts=[]
            if isinstance(supported,list):
                for entry in supported:
                    v=entry.get("reasoningEffort") if isinstance(entry,dict) else entry
                    if v in _EFFORTS and v not in efforts:efforts.append(v)
            modes=raw.get("inputModalities")
            inputs=[v for v in ("text","image") if v in modes] if isinstance(modes,list) else []
            if modes and "text" not in inputs:continue
            effort=raw.get("defaultReasoningEffort")
            rows[name]=dict(model=name,efforts=efforts,default=raw.get("isDefault") is True,
                standard=effort if effort in efforts else "",inputs=inputs)
        cursor=page.get("nextCursor")
        if not cursor:break
        if type(cursor) is not str or cursor in seen:raise NotSent("GPT 模型列表分页异常，未发送。")
        seen.add(cursor)
    else:raise NotSent("GPT 模型列表过长，未发送。")
    if not rows:raise NotSent("当前登录没有返回可选 GPT 模型，原设置已保留。请核对 ChatGPT 登录。")
    return list(rows.values())

def list_gpt_models(alive):
    global _catalog_snapshot
    if not _catalog_lock.acquire(False):raise NotSent("正在读取 GPT 模型，请稍等。")
    try:
        _catalog_snapshot=[]
        with tempfile.TemporaryDirectory(prefix="coach-models-",ignore_cleanup_errors=True) as folder:
            rows=codex("codex-local",None,None,folder,alive,check_only=True,models_only=True)
        if not alive():raise NotSent("读取已取消。")
        _catalog_snapshot=rows
        return rows
    finally:_catalog_lock.release()

def valid_model_choice(choice):
    return (isinstance(choice,dict) and set(choice)=={"model","effort"} and isinstance(choice["model"],str)
        and bool(_MODEL_CODE.fullmatch(choice["model"])) and not PRIVATE.search(choice["model"])
        and choice["effort"] in ("",*_EFFORTS))

def preference(cfg,room):
    choice=cfg.get(room+"_gpt")
    if not choice:return {}
    if not valid_model_choice(choice):raise NotSent("指定对话的模型设置无效，请重新选择。")
    return {"selection":dict(choice)}

def verify_model(choice,rows,image=False):
    if not valid_model_choice(choice):raise NotSent("GPT 模型或推理档位无效，未发送。")
    row=next((r for r in rows if r["model"]==choice["model"]),None)
    if not row:raise NotSent("当前账号没有这个 GPT 模型，未发送。请刷新模型列表重新选择。")
    if choice["effort"] and choice["effort"] not in row["efforts"]:
        raise NotSent("这个 GPT 模型已不支持所选推理档位，未发送。请重新选择。")
    if image and row["inputs"] and "image" not in row["inputs"]:
        raise NotSent("这个 GPT 模型不能接收图片，未发送。请换支持图片的模型或关闭发图。")
    result={"model":choice["model"]}
    effort=choice["effort"] or row["standard"]
    if effort:result["effort"]=effort
    return result

def selected_model(room,model,effort,*,images=False):
    if room not in ("match","lobby"):raise NotSent("请选择局内或局外 GPT 对话。")
    if model=="" and effort=="":return {}
    choice={"model":model,"effort":effort}
    verify_model(choice,_catalog_snapshot,room=="match" and images)
    return choice


def codex_send(s,target,text,live,alive,*,picture=None,selection=None):
    deadline=time.monotonic()+24
    fields=verify_model(selection,model_rows(s,deadline,alive),bool(picture)) if selection and not live else {}
    active=_connect_target(s,target,live,deadline,alive)
    data={"threadId":target,"input":[{"type":"text","text":text}],"clientUserMessageId":str(uuid.uuid4())}
    if picture:
        data["input"].append({"type":"image","url":"data:image/jpeg;base64,"+picture})
    if not alive():raise NotSent("局面或目标已变化，未发送。")
    if live:
        data['expectedTurnId']=active
        result=s.rpc("turn/steer",data,deadline,alive)
        if result.get("turnId")!=active:raise RelayError(ERR)
        return dict(ok=True,reply="",message="指定在办任务已收到补充指令，结果请在原对话查看。")
    if getattr(s,"shared",False) is True:
        # Only a verified idle, read-only thread. No steering, permissions requests or network access.
        data.update(approvalPolicy="never",sandboxPolicy={"type":"readOnly","networkAccess":False})
        _recheck(s,target,alive,deadline)
    events=deque()
    data.update(fields)
    res=s.rpc("turn/start",data,deadline,alive,events)
    turn=res["turn"]["id"]
    end=time.monotonic()+110
    replies={}
    def take(item):
        if item.get("type")=="agentMessage" and item.get("text") and item.get("phase")!="commentary":
            replies[item.get("id")]=item["text"]
    if res["turn"].get("status")=="completed":
        for item in res['turn'].get("items",[]):take(item)
        return delivered(list(replies.values())[-1] if replies else "",picture)
    while alive():
        event=events.popleft() if events else s.recv(end,alive)
        method=event.get("method")
        params=event.get("params") or {}
        if params.get("threadId")!=target:continue
        if method=="item/completed" and params.get("turnId")==turn:
            take(params.get("item") or {})
        if method=="turn/completed" and (params.get("turn") or {}).get("id")==turn:
            final=params["turn"]
            if final.get("status")!="completed":raise RelayError(ERR)
            for item in final.get("items",[]):take(item)
            return delivered(list(replies.values())[-1] if replies else "",picture)
    raise RelayError(ERR)

def identity(account):
    # A process-local, non-exported comparison. No email or token saved in the ledger.
    name=account.get("email")
    return hash(name.casefold()) if (account.get("type")=="chatgpt" and type(name) is str and name) else None

def auth_stamp():
    # Observe replacement/rotation only. Never open or parse a login file here.
    try:
        st=(Path(os.environ.get("CODEX_HOME") or Path.home()/".codex")/"auth.json").stat()
        return st.st_ino,st.st_mtime_ns,st.st_size
    except (OSError,ValueError):return None

class Warm:
    """Reusable for one user-confirmed idle target in one context only."""
    def __init__(self,target):
        self.target=target
        self.guard=threading.Lock()
        self.closed=False
        self.retained=False
        self.folder=self.server=self.identity=self.exe=None
        self.stamp=auth_stamp()
        self.last=time.monotonic()
        self.busy=False
        with _owner_lock:_owners.add(self)

    def _dispose(self):
        # Only called outside a borrowed turn. The child and temp dir are both our own.
        server,self.server=self.server,None
        folder,self.folder=self.folder,None
        try:
            if server is not None:server.close()
        except OSError:pass
        finally:
            if folder is not None:folder.cleanup()

    def expire(self):
        with self.guard:
            if not self.busy and not self.retained and self.server is not None and time.monotonic()-self.last>=120:
                self._dispose()

    def close(self):
        with self.guard:
            self.closed=True
            if not self.busy:self._dispose()

    def verify(self,exe,account):
        if self.closed or self.stamp!=auth_stamp() or self.exe not in (None,exe) or (
                self.identity is not None and self.identity!=account):
            self.closed=True
            raise RelayError("Codex 账号或登录状态已变，未发送。请重新连接并核对目标。")
        self.exe=exe
        self.identity=account

    def call(self,p,target,text,alive,*,picture=None,checking=None,wait_writer=False,selection=None):
        with self.guard:
            if self.closed or self.busy or p!="codex-local" or target!=self.target:
                raise RelayError("这次专用连接已结束或目标不符，请重新连接。")
            if self.server is not None and ((not self.retained and time.monotonic()-self.last>=120) or self.server.proc.poll() is not None):
                self._dispose()
            if self.folder is None:
                self.folder=tempfile.TemporaryDirectory(prefix="coach-link-",ignore_cleanup_errors=True)
            self.busy=True
        keep=False
        try:
            if checking is not None:
                if text is not None or picture is not None:raise NotSent("检查不接受消息或图片。")
                result=codex(p,target,None,self.folder.name,alive,warm=self,setup="wait" if wait_writer else "verify",routes=checking)
                keep=bool(result==target and self.identity is not None and alive())
            else:
                result=codex(p,target,text,self.folder.name,alive,warm=self,**({} if picture is None else dict(picture=picture)),**({"selection":selection} if selection else {}))
                keep=bool(result.get("ok") and self.identity is not None and (self.retained or self.stamp is not None) and alive())
            return result
        finally:
            with self.guard:
                self.busy=False
                self.last=time.monotonic()
                if not keep or self.closed:self._dispose()

def _recheck(s,target,alive,deadline):
    # A shared conversation can become busy between resume and submit.
    meta=_preflight(s,"thread/read",{"threadId":target,"includeTurns":False},deadline,alive).get("thread") or {}
    if (meta.get("id")!=target or meta.get("modelProvider")!="openai" or meta.get("ephemeral") is not False
            or (meta.get("status") or {}).get("type")!="idle"):
        raise NotSent("目标已变化或正在工作，未发送。")
    reply=_preflight(s,"account/read",{"refreshToken":False},deadline,alive)
    if (not alive() or identity(reply.get("account") or {})!=s.coach_identity
            or s.coach_identity is None or s.coach_stamp!=auth_stamp()):
        raise NotSent("账号或对局已变化，未发送。")


def _writer_pause(alive,deadline):
    # Bounded user-initiated preflight. Never poll files, kill a process or queue a chat.
    next_try=min(deadline,time.monotonic()+4)
    while alive():
        remaining=next_try-time.monotonic()
        if remaining<=0:return time.monotonic()<deadline
        time.sleep(min(.18,remaining))
    return False


def _wait_writer(s,target,alive,stamp):
    limit=time.monotonic()+120
    expected=getattr(s,"identity",None)
    while True:
        if not alive():raise NotSent("接回已取消，未发送。")
        if time.monotonic()>=limit:raise NotSent("原对话仍被占用，已停止等待。绑定保留，未发送。")
        if not expected or auth_stamp()!=stamp:
            raise NotSent("账号状态改变，已停止等待，未发送。")
        attempt=min(limit,time.monotonic()+15)
        current=_preflight(s,"account/read",{"refreshToken":False},attempt,alive).get("account") or {}
        if identity(current)!=expected or auth_stamp()!=stamp:
            raise NotSent("账号已变，已停止等待，未发送。")
        try:
            _connect_target(s,target,False,attempt,alive)
        except Occupied:
            if getattr(s,"shared",False) is True:raise
            if _writer_pause(alive,limit):continue
            if not alive():raise NotSent("接回已取消，未发送。") from None
            raise NotSent("原对话仍被占用，已停止等待。请在原客户端结束该连接。绑定保留，未发送。") from None
        if not alive():raise NotSent("接回已取消，未发送。")
        current=_preflight(s,"account/read",{"refreshToken":False},attempt,alive).get("account") or {}
        if not alive() or identity(current)!=expected or stamp!=auth_stamp():
            raise NotSent("账号或对局状态已变化，未发送。")
        return


def _attach_owner(exe,folder,expected,stamp,alive):
    if expected is None or stamp!=auth_stamp() or not alive():
        raise NotSent("原对话被占用，当前账号或对局无法核实，未发送。")
    shared=None
    try:
        shared=start_proxy(exe,folder)
        shared.coach_identity=None
        shared.coach_stamp=stamp
        shared.report_login=lambda acc:setattr(shared,"coach_identity",identity(acc))
        if not alive():raise NotSent("检查已取消，未发送。")
        shared.open(time.monotonic()+5,alive,catalog=False)
        if (not alive() or shared.coach_identity!=expected or stamp!=auth_stamp()
                or getattr(shared,"shared",False) is not True):
            raise NotSent("原对话被占用，共享服务的账号不一致或状态已变化，未发送。")
        shared.identity=expected
        return shared
    except Exception as exc:
        if shared is not None:
            try:shared.close()
            except OSError:pass
        if isinstance(exc,NotSent):raise
        raise NotSent("原对话被其他进程占用，未发送。本机共享服务没有响应。可在局外点「等待接回」，让原客户端正常释放。无需删除或换 ID。") from None


def codex(provider,target,text,folder,alive,*,check_only=False,warm=None,picture=None,setup="",account=None,routes=None,selection=None,models_only=False):
    live=provider=="codex-live"
    stamp=auth_stamp()
    start=time.monotonic()
    deadline=start+gpt_cli.CONNECT_TIMEOUT
    stage="查找 Codex"
    began=start
    phases={"查找 Codex":"locate","检查登录":"login","服务启动":"initialize","账号核验":"account"}
    timing={name:0 for name in phases.values()}
    def progress(step):
        nonlocal stage,began
        if stage==step:return
        now=time.monotonic()
        if stage in phases:timing[phases[stage]]+=max(0,round((now-began)*1000))
        stage,began=step,now
    s=None
    try:
        try:
            if not alive():raise gpt_cli.Cancelled()
            exe=gpt_cli.locate(deadline)
            if not exe:raise RelayError("未找到本机 Codex，未发送。")
            progress("检查登录")
            if not gpt_cli.chatgpt_login(exe,deadline):
                raise RelayError("未核实 ChatGPT 登录。请到设置的账号登录页先检查，未发送。")
            if not alive():raise gpt_cli.Cancelled()
            if gpt_cli.coach_memory.headroom()["pause"]:
                raise RelayError("系统可用内存过低，暂未启动 Codex，未发送。")
            progress("服务启动")
            if warm is not None and warm.server is not None:
                s=warm.server
                progress("账号核验")
                warm.verify(exe,warm.identity)
                current=s.rpc("account/read",{"refreshToken":False},deadline,alive).get("account") or {}
                warm.verify(exe,identity(current))
            else:
                s=start_proxy(exe,folder) if live else gpt_cli.Server(exe,folder)
                s.on_progress=progress
                if warm is not None:warm.server=s
                def record(acc):
                    s.identity=identity(acc)
                    if account is not None:account.append(s.identity)
                s.report_login=record
                # An idle continuation needs the account, not a model picker. Allow for cold start.
                s.open(deadline,alive,catalog=False)
                if warm is not None:warm.verify(exe,getattr(s,"identity",None))
            if not alive():raise gpt_cli.Cancelled()
        except RelayError as e:raise NotSent(str(e)) from None
        except (TimeoutError,subprocess.TimeoutExpired):
            elapsed=max(0.,time.monotonic()-began)
            hint=("尚未读取对话。请点「检查服务」查看各阶段耗时，无需更换 ID。" if stage=="服务启动" else
                  "请在「账号登录」检查本机状态。" if stage in ("查找 Codex","检查登录") else
                  "请先点「检查服务」核实连接，暂时无需重复登录。")
            raise NotSent(f"Codex {stage}超时（该步 {elapsed:.1f} 秒，总预算 {int(gpt_cli.CONNECT_TIMEOUT)} 秒），未发送。"+hint) from None
        except gpt_cli.Cancelled:
            raise NotSent("已停止检查，未发送。") from None
        except gpt_cli.LoginRequired:
            raise NotSent("Codex 未能核实 ChatGPT 身份，未发送。请先在账号登录页检查当前账号。") from None
        except Exception:
            raise NotSent("无法连接当前共享服务。未发送，请复制草稿到原对话。" if live else
                             "Codex "+stage+"中断，未发送。请先点「检查服务」核实服务状态。") from None
        if models_only:
            if target is not None or text is not None or not check_only or live or setup or warm is not None or picture is not None:raise NotSent("只允许读取模型列表。")
            return model_rows(s,deadline,alive)
        if check_only:
            progress("完成")
            return dict(ok=True,seconds=round(time.monotonic()-start,1),timing=timing,
                        message="ChatGPT 登录和 Codex 服务正常。未打开对话，未发送消息。")
        if setup:
            if live or provider!="codex-local" or text is not None or (warm is not None and setup not in ("verify","wait")) or picture is not None:
                raise NotSent("对话检查不接受消息或其他平台，未发送。")
            if setup in ("match","lobby"):
                return _empty_target(s,setup,alive)
            if setup=="wait" and (warm is None or warm.target!=target):raise NotSent("请确认同一个专用对话，未发送。")
            if setup not in ("verify","reopen","wait"):raise NotSent("不支持该检查，未发送。")
        def perform():
            if setup:
                if setup=="wait":_wait_writer(s,target,alive,stamp)
                else:_connect_target(s,target,False,time.monotonic()+24,alive,require_empty=setup=="reopen")
                if routes is not None:routes.append("shared" if getattr(s,"shared",False) is True else "direct")
                return target
            return codex_send(s,target,text,live,alive,**({} if picture is None else dict(picture=picture)),**({"selection":selection} if selection else {}))
        try:
            return perform()
        except Occupied:
            if live or setup in ("reopen","wait") or provider!="codex-local" or getattr(s,"shared",False) is True:raise
            expected=getattr(s,"identity",None)
            old,s=s,None
            if warm is not None:warm.server=None
            try:old.close()
            except OSError:pass
            s=_attach_owner(exe,folder,expected,stamp,alive)
            if warm is not None:
                warm.server=s
                warm.verify(exe,expected)
            return perform()
    finally:
        if s is not None and warm is None:
            try:s.close()
            except OSError:pass


def prepare_session(data,alive):
    """Explicitly check one idle ID or create one blank conversation. Never post or replace a binding."""
    if (type(data) is not dict or set(data)!={"action","provider","target","room","confirmed"}
            or data["provider"]!="codex-local" or data["confirmed"] is not True
            or data["action"] not in ("new-codex","check-codex","keep-codex","wait-codex","release-codex") or data["room"] not in ("match","lobby")):
        raise NotSent("请只选择 Codex 空闲入口和本次操作。")
    create=data["action"]=="new-codex"
    release=data["action"]=="release-codex"
    dest=data["target"]
    if not isinstance(dest,str) or (dest!="" if create or release else not THREAD.fullmatch(dest)):
        raise NotSent("请核对专用对话 ID。")
    if not alive() or not BUSY.acquire(False):raise NotSent("请在局外等待当前操作结束，未发送。")
    try:
        if release:
            release_retained(data["room"])
            return dict(ok=True,message="教练保留的连接已释放。原对话和本机绑定均保留。")
        if not create:return _connection_plan(data["room"],dest.lower(),data["action"],alive)
        account=[]
        routes=[]
        def run(setup,target):
            with tempfile.TemporaryDirectory(prefix="coach-setup-",ignore_cleanup_errors=True) as folder:
                return codex("codex-local",target,None,folder,alive,setup=setup,account=account,routes=routes)
        target=dest.lower()
        if create:
            target=run(data["room"],None)
            if not alive():raise NotSent("已停止检查，原绑定未更改。未发送。")
        # A separate child (and DB) checks durability and proves that the first writer released it.
        with _target_slot("codex-local",target):run("reopen" if create else "verify",target)
        if not alive() or (create and (len(account)!=2 or account[0] is None or account[0]!=account[1])):
            raise NotSent("目标或账号状态已变化，未替换绑定，未发送。请先核对登录。")
        msg=("空对话已新建并重新连接，未发送设定。" if create else
             "检查通过，当前可以只读续接。未发送消息、图片或设定。")
        if routes==["shared"]:msg="检查通过，已通过本机共享服务接回原对话。未发送消息、图片或设定。"
        return dict(ok=True,target=target,message=msg)
    except RelayError:raise
    except Exception:raise NotSent("无法确认对话可用，未发送。原绑定不变，请检查连接。") from None
    finally:BUSY.release()


def probe(data,alive):
    if (type(data) is not dict or set(data)!={"action","provider"} or data.get("action")!="probe"
            or data.get("provider") not in ("codex-local","codex-live")):
        raise RelayError("请只选择要检查的 Codex 入口。")
    if not BUSY.acquire(False):raise RelayError("请先等当前对话返回。")
    try:
        with tempfile.TemporaryDirectory(prefix="coach-probe-",ignore_cleanup_errors=True) as folder:
            return codex(data["provider"],None,None,folder,alive,check_only=True)
    finally:
        BUSY.release()

def agy_send(exe,provider,target,text,folder,alive,*,picture=None):
    if picture:raise RelayError("此入口仅支持文字。")
    cmd=[exe,"--conversation",target,"--model",AGY[provider],"--mode","plan","--sandbox",
         "--disable-slash-commands","--input-format","stream-json","--output-format","stream-json",
         "--settings",'{"toolPermission":"request-review"}']
    q=queue.Queue(maxsize=12)
    with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                          cwd=str(folder),env=env(),creationflags=gpt_cli.NO_WINDOW) as proc:
        def read():
            try:
                for row in proc.stdout:
                    if len(row)>2_000_000:break
                    try:event=json.loads(row)
                    except Exception:continue
                    if isinstance(event,dict) and event.get("event") in ("init","result","permission_request"):
                        q.put(event,timeout=1)
            finally:
                try:q.put_nowait(None)
                except queue.Full:pass
        reader=threading.Thread(target=read,daemon=True);reader.start()
        sent=False
        deadline=time.monotonic()+22
        try:
            while alive() and time.monotonic()<deadline:
                try:v=q.get(timeout=.12)
                except queue.Empty:continue
                if not v:break
                if v.get("event")=="init" and not sent:
                    if v.get("conversation_id")!=target:raise RelayError("Antigravity 没有恢复指定会话，未发出。")
                    details=v.get("init") or {}
                    if (not isinstance(details,dict) or details.get("model")!=AGY[provider]
                            or details.get("permission_mode","request-review")!="request-review"):
                        raise RelayError("Antigravity 返回的模型或审批模式与所选不符，未发出。请在原窗口核对。")
                    if not alive():break
                    body={"event":"user","message":{"content":text}}
                    proc.stdin.write((json.dumps(body,ensure_ascii=False)+"\n").encode())
                    proc.stdin.flush()
                    sent=True;deadline=time.monotonic()+115
                elif v.get("event")=="permission_request":
                    raise RelayError("此入口不会代批工具请求，请回原对话处理。")
                elif v.get("event")=="result" and sent:
                    answer=v.get("result") or {}
                    if answer.get("conversation_id")!=target or answer.get("status")!="SUCCESS":raise RelayError(ERR)
                    return delivered(answer.get("response"),picture)
            raise RelayError(ERR if sent else "未能在发送前确认目标。请检查 Antigravity 登录、会话 ID、模型和版本。")
        finally:
            try:proc.stdin.close()
            except OSError:pass
            try:proc.wait(timeout=1)
            except subprocess.TimeoutExpired:proc.terminate()
            reader.join(.25)

def claude_send(exe,target,text,folder,alive,*,picture=None):
    # Use only an explicitly logged-in, non-API Claude Code profile. CLI handles its own OAuth.
    child=env()
    check=subprocess.run([exe,"auth","status","--json"],cwd=str(folder),env=child,stdin=subprocess.DEVNULL,
                         capture_output=True,timeout=8,creationflags=gpt_cli.NO_WINDOW)
    try:account=json.loads(check.stdout)
    except (ValueError,TypeError):account={}
    if (check.returncode or account.get("loggedIn") is not True or
        str(account.get("authMethod","")).lower() not in ("claude.ai","claudeai","oauth")):
        raise RelayError("需要 Claude Code 的订阅登录。不会使用 API Key。")
    if not alive():raise RelayError("已取消，未发送")
    fmt="stream-json" if picture else "text"
    cmd=[exe,"-p","--resume",target,"--input-format",fmt,"--output-format",("stream-json" if picture else "json"),
         "--tools","","--safe-mode","--strict-mcp-config","--disable-slash-commands","--permission-mode","dontAsk"]
    if picture:cmd.append("--verbose")
    with subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,env=child,
                          cwd=str(folder),creationflags=gpt_cli.NO_WINDOW) as proc:
        end=time.monotonic()+120;data=text.encode()
        if picture:
            parts=[dict(type="image",source=dict(type="base64",media_type="image/jpeg",data=picture)),
                   dict(type="text",text=text)]
            data=(json.dumps(dict(type="user",message=dict(role="user",content=parts)),ensure_ascii=False)+"\n").encode()
        try:
            while alive() and time.monotonic()<end:
                try:raw,_=proc.communicate(data,timeout=.25);break
                except subprocess.TimeoutExpired:data=None
            else:raise RelayError(ERR)
        finally:
            if proc.poll() is None:proc.terminate()
    if picture:
        replies=[]
        for line in raw.splitlines():
            if not line.strip():continue
            event=json.loads(line)
            if not isinstance(event,dict) or event.get("session_id",target)!=target:raise RelayError(ERR)
            if event.get("type")=="result":replies.append(event)
        if len(replies)!=1:raise RelayError(ERR)
        result=replies[0]
    else:result=json.loads(raw)
    if result.get("is_error") or result.get("session_id")!=target:raise RelayError(ERR)
    return delivered(result.get("result"),picture)

def send(data,alive,warm=None,*,card=False,selection=None):
    try:p,target,text=validate(data,card=card)
    except RelayError as exc:raise NotSent(str(exc)) from None
    return _deliver(p,target,text,alive,warm,selection=selection)

DETAIL=threading.Lock()

def send_game(p,target,text,image,alive,warm=None,*,detail=False,selection=None):
    """Internal use only. No caller-supplied file names or web/API payload passthrough."""
    if p not in ("codex-local","neon","opus","claude-code") or not THREAD.fullmatch(target):
        raise RelayError("局内对话目标无效。")
    if (not isinstance(text,str) or not 1<=len(text)<=120000 or PRIVATE.search(text)
            or text.lstrip().startswith("/") or not isinstance(image,str) or len(image)>6600000):
        raise RelayError("局内战术文本或画面超出范围，未发送。")
    if image:
        if p in AGY:raise RelayError("此入口未验证图片支持，未发送。")
        try:raw=base64.b64decode(image,validate=True)
        except ValueError:raise RelayError("局内图片编码无效。") from None
        if not raw.startswith(b"\xff\xd8") or not raw.endswith(b"\xff\xd9") or len(raw)>4900000:
            raise RelayError("局内图片无效。")
    if detail and (image or warm):raise RelayError("详细分析只能发文字。")
    return _deliver(p,target,text,alive,warm,picture=image,detail=detail,selection=selection)

def _deliver(p,target,text,alive,warm,*,picture=None,detail=False,selection=None):
    if not alive():raise NotSent("对话或对局状态已经变化，未发送。")
    extra={} if picture is None else dict(picture=picture)
    if selection and p=="codex-local":extra["selection"]=dict(selection)
    gate=DETAIL if detail else BUSY
    if not gate.acquire(False):raise NotSent("请先等当前对话返回，未发送。")
    try:
        if warm is not None or p in CODEX:
            if warm is not None and (p!="codex-local" or target!=warm.target or warm.closed):
                raise NotSent("连接或目标已变化，未发送。")
            if p=="codex-local":warm=_find_retained(target) or warm
            with _target_slot(p,target,warm):
                if warm is not None:return warm.call(p,target,text,alive,**extra)
                with tempfile.TemporaryDirectory(prefix="coach-request-",ignore_cleanup_errors=True) as folder:
                    return codex(p,target,text,folder,alive,**extra)
        with tempfile.TemporaryDirectory(prefix="coach-request-",ignore_cleanup_errors=True) as folder:
            if p in AGY:
                exe=shutil.which("agy.exe")
                if not exe:raise RelayError("请在本机安装或登录 Antigravity CLI")
                return agy_send(exe,p,target,text,folder,alive,**extra)
            exe=claude_cli.find_exe()
            if not exe:raise RelayError("本机未找到 Claude Code。Claude 网页和 Antigravity 是独立入口。")
            return claude_send(exe,target,text,folder,alive,**extra)
    except RelayError:raise
    except Exception:raise RelayError(ERR) from None
    finally:gate.release()
