"""Fixed, user-triggered official CLI account actions. No credential or profile API."""
from __future__ import annotations
import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
import gpt_cli
import claude_cli
import conversation_link

NAMES={'codex':'ChatGPT / Codex','agy':'Antigravity','claude':'Claude Code'}
LOGIN={'codex':('login',),'agy':('login',),'claude':('auth','login','--claudeai')}
CHECK={'codex':('login','status'),'agy':('login','--status'),'claude':('auth','status','--json')}
_lock=threading.Lock()
_last={}


def cli(kind):
    if kind=='codex':
        raw=gpt_cli.locate()
    elif kind=='claude':
        raw=claude_cli.find_exe()
    else:
        bundled=Path.home()/'AppData/Local/agy/bin/agy.exe'
        raw=str(bundled) if bundled.is_file() else shutil.which('agy.exe')
    if not raw:return ''
    p=Path(raw)
    if (not p.is_absolute() or p.name.lower()!=kind+'.exe' or not p.is_file() or
            str(p).startswith('\\\\') or p.parent.resolve()==Path.cwd().resolve() or
            p.resolve().is_relative_to(Path(__file__).resolve().parents[1])):
        return ''
    return str(p)


def check(kind, exe):
    run=subprocess.run([exe,*CHECK[kind]],stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE,stderr=subprocess.PIPE,cwd=str(Path.home()),
                       timeout=12,creationflags=gpt_cli.NO_WINDOW,env=conversation_link.env())
    raw=run.stdout+b'\n'+run.stderr
    if kind=='codex':
        on=run.returncode==0 and bool(re.search(rb'(?im)^\s*logged in using chatgpt\b',raw))
        # Treat a warning, a mixed response or a failed status command as unknown.
        signed_out=run.returncode==1 and raw.strip().lower()==b'not logged in'
        known=on or signed_out or b'api key' in raw.lower()
    elif kind=='agy':
        on=run.returncode==0
        known=run.returncode in (0,1)
    else:
        body=json.loads(run.stdout.decode('utf-8','replace') or '{}')
        on=(run.returncode==0 and body.get('loggedIn') is True and
            'key' not in str(body.get('authMethod','')).lower())
        known=isinstance(body.get('loggedIn'),bool)
    if not known:return {'ok':False,'message':'无法核实本机状态，请打开官方客户端检查。'}
    text='已检测到客户端登录，服务与回复另行核验。' if on else '尚未确认订阅账号登录，请在官方客户端完成登录。'
    reply=dict(ok=True,signed=on,message=NAMES[kind]+' · '+text)
    if kind=='codex':
        # Only an explicit signed-out signal permits opening a login. Never replace
        # an API key session or an unknown credential state in the shared CLI home.
        reply['can_login']=signed_out
        if not on and not reply['can_login']:
            reply['message']='Codex 使用其他验证方式。未改动本机登录，请先结束正在进行的任务再手动换号。'
    return reply


# When the legacy launcher runs elevated, ask the existing Explorer desktop shell
# to start the login console as the desktop user. No user-provided command text.
_EXPLORER=r"""
$ErrorActionPreference='Stop'
$folder=(New-Object -ComObject Shell.Application).Windows() | Where-Object {
    [IO.Path]::GetFileName($_.FullName) -ieq 'explorer.exe'
} | Select-Object -First 1
if($null -eq $folder){exit 6}
$folder.Document.Application.ShellExecute($env:COACH_SIGN_EXE,$env:COACH_SIGN_ARGS,$env:USERPROFILE,'open',1)
"""


def open_login(kind,exe):
    import ctypes
    env=conversation_link.env()
    # Do not permit any launch command, path or argument from an HTTP request.
    if ctypes.windll.shell32.IsUserAnAdmin():
        env['COACH_SIGN_EXE']=exe
        env['COACH_SIGN_ARGS']=' '.join(LOGIN[kind])
        ps=Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
        check=subprocess.run([str(ps),'-NoProfile','-NonInteractive','-Command',_EXPLORER],
            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
            creationflags=gpt_cli.NO_WINDOW,env=env,cwd=str(Path.home()),timeout=9)
        if check.returncode:
            return dict(ok=False,message='请先打开一个资源管理器窗口再点登录，或复制下方命令到普通终端执行。')
    else:
        subprocess.Popen([exe,*LOGIN[kind]],env=env,cwd=str(Path.home()),
                         creationflags=subprocess.CREATE_NEW_CONSOLE,close_fds=True)
    return dict(ok=True,message='已请求启动官方登录。请在打开的窗口完成，再点「检查登录」。若没有弹窗，请复制命令在普通终端运行。')


def dispatch(data,blocked):
    if not isinstance(data,dict) or set(data)!={'client','action'}:
        return dict(ok=False,message='只支持官方账号入口。')
    kind,action=data['client'],data['action']
    if not isinstance(kind,str) or kind not in NAMES or action not in ('check','signin'):
        return dict(ok=False,message='不支持的登录方式。')
    if blocked() or not _lock.acquire(blocking=False):
        return dict(ok=False,message='请在局外、账号操作完成后再试。')
    try:
        if time.monotonic()-_last.get((kind,action),-100)<(8 if action=='signin' else 1):
            return dict(ok=False,message='操作已提交，请勿重复打开。')
        exe=cli(kind)
        if not exe:
            return dict(ok=False,message='没有找到 '+NAMES[kind]+' 客户端。请先按官方说明安装，或选择对应的网页入口。')
        if blocked():return dict(ok=False,message='已进入准备或游戏阶段，操作取消。')
        _last[(kind,action)]=time.monotonic()
        if action=='check':
            return check(kind,exe)
        if kind=='codex':
            seen=check(kind,exe)
            if seen.get('signed') is True:
                return dict(ok=True,signed=True,message='已登录 ChatGPT，保留当前会话，无需再次登录。')
            if seen.get('can_login') is not True or blocked():
                return dict(ok=False,message='未确认 Codex 处于未登录状态或已进入对局。没有打开登录窗口。')
        return open_login(kind,exe)
    except (OSError,ValueError,AttributeError,TypeError,subprocess.SubprocessError):
        return dict(ok=False,message='无法确认官方客户端的响应。请在终端自行核对，勿提交密码或验证码。')
    finally:
        _lock.release()
