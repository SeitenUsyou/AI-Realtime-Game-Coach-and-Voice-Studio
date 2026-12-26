"""Opt-in portable IndexTTS 2.5 bootstrap for Windows x64. No system pip."""
from hashlib import sha256
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from zipfile import ZipFile

UV = ("https://files.pythonhosted.org/packages/cf/e4/d0704c116ada58e8450890e2defaaf2f07e8d264cf94669210e0823fbcb2/uv-0.13.10-py3-none-win_amd64.whl",
      "d87b9cf8165f2b3cc596e856b5bf794da9cfad6d1b110ca9d87eed42a15b3684")
COMMIT = "d9e41aac89fd00b3d71497fddb287b7f24613712"
SOURCE = ("https://codeload.github.com/index-tts/index-tts/zip/" + COMMIT,
          "86c3bb36566d706017bf99c6f19d45a4092b21ebff9fcac51fe198a42fedd0a4")
REVISION = "c39ce5ba981572cb187443877ff559dfb246ce63"


def fetch(spec, path):
    url, digest = spec
    if path.exists() and sha256(path.read_bytes()).hexdigest() == digest:
        return
    part = path.with_suffix(".part")
    with urllib.request.urlopen(url, timeout=90) as response, part.open("wb") as out:
        shutil.copyfileobj(response, out)
    if sha256(part.read_bytes()).hexdigest() != digest:
        raise ValueError("下载文件校验失败，已停止。请确认网络后重试。 / Checksum mismatch, stopped. Check the connection and retry.")
    part.replace(path)


def bootstrap(store):
    store.mkdir(parents=True, exist_ok=True)
    uv = store / "uv.exe"
    wheel, source = store / "uv.whl", store / "source.zip"
    fetch(UV, wheel)
    with ZipFile(wheel) as archive:
        exe = next(name for name in archive.namelist() if name.endswith("/uv.exe"))
        with archive.open(exe) as src, uv.open("wb") as out:
            shutil.copyfileobj(src, out)
    project = store / ("index-tts-" + COMMIT)
    if not project.exists():
        fetch(SOURCE, source)
        with tempfile.TemporaryDirectory(dir=store) as tmp:
            with ZipFile(source) as archive:
                archive.extractall(tmp)
            (Path(tmp) / project.name).rename(project)
    return uv, project


def manage(root, install):
    if os.name != "nt":
        raise SystemExit("自动安装仅支持 Windows x64。 / Windows x64 only.")
    if getattr(sys, "frozen", False):
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    root = root.resolve()
    store = root / "runtime"
    project = store / ("index-tts-" + COMMIT)
    python = project / ".venv/Scripts/python.exe"
    env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1",
               UV_CACHE_DIR=str(store / "cache"), UV_PYTHON_BIN_DIR=str(store / "bin"), UV_PYTHON_INSTALL_DIR=str(store / "python"),
               NUMBA_CACHE_DIR=str(store / "numba"),
               HF_HOME=str(store / "hf"), HF_HUB_DISABLE_TELEMETRY="1", UV_LINK_MODE="copy")
    for key in ("VIRTUAL_ENV", "PYTHONHOME", "PYTHONPATH", "UV_PROJECT_ENVIRONMENT"):
        env.pop(key, None)

    def run(*args):
        subprocess.run(args, cwd=project, env=env, check=True)

    try:
        if install:
            print("仅自定义角色需要此项。安装目录 / Only needed for character voices. Folder:", store)
            print("将联网下载 uv、Python、IndexTTS 代码、依赖和模型。建议预留 40 GB，首次安装可能很久。")
            print("请先阅读安装指南中的模型许可。仅用自己有权使用的录音。")
            print("Downloads uv, Python, IndexTTS, its dependencies and models. Keep 40 GB free. This can take long.")
            print("Read the model license in the guide first. Use only recordings you have the right to use.")
            print("磁盘剩余 / Free space:", shutil.disk_usage(root).free // 2**30, "GB")
            smi = Path(os.environ["SystemRoot"]) / "System32/nvidia-smi.exe"
            if not smi.exists() or subprocess.run([smi, "--query-gpu=name,memory.total", "--format=csv"]).returncode:
                raise ValueError("未识别 NVIDIA 驱动。请检查显卡和驱动，或用 01 直接体验。 / No NVIDIA driver found. 01 still works without it.")
            if input("同意安装请输 Y 并回车。直接回车取消 / Type Y to install, Enter to cancel > ").strip().lower() != "y":
                return
            print("1/4　下载并校验安装工具和官方代码 / Tools and source code", flush=True)
            uv, project = bootstrap(store)
            print("2/4　创建独立 Python 3.11 环境并安装依赖 / Python and dependencies", flush=True)
            sync = (uv, "sync", "--frozen", "--no-dev", "--managed-python", "--python", "3.11")
            try:
                run(*sync)
            except subprocess.CalledProcessError:
                # Windows can refuse the minor-version directory link after unpacking Python.
                if python.exists() or not any((store / "python").glob("cpython-3.11.*/python.exe")):
                    raise
                print("已下载独立 Python，正在重试环境创建。 / Retrying the environment.", flush=True)
                run(*sync)
            run(python, "-c", "import torch; print(torch.__version__); "
                "raise SystemExit(0 if torch.cuda.is_available() else 'CUDA 不可用，请检查 NVIDIA 驱动。')")
            print("3/4　下载 IndexTTS 2.5 模型 / Voice model", flush=True)
            run(python, "-c", "from huggingface_hub import snapshot_download; "
                f"snapshot_download('IndexTeam/IndexTTS-2.5', revision='{REVISION}', local_dir='checkpoints')")
            print("4/4　准备辅助模型和推理模块 / Helper models", flush=True)
            run(python, "-c", "from indextts.utils.model_download import ensure_models_available; "
                "ensure_models_available('checkpoints'); from indextts.infer_v2_5 import IndexTTS2")
            print("安装完成。双击 03 启动语音引擎。 / Installation complete. Open 03 to start the voice engine.")
        else:
            if not python.exists() or not (project / "checkpoints/config.yaml").is_file():
                raise ValueError("还没有安装完成，请先运行 02。 / Not installed yet. Run 02 first.")
            print("正在加载模型。看到「已就绪」后再打开工作台。 / Loading. Open 01 when it says ready.", flush=True)
            run(python, "-u", Path(__file__).with_name("index_server.py"), "--assets", root)
    except (ValueError, OSError, subprocess.CalledProcessError, EOFError) as exc:
        print("操作未完成。 / Not finished.", exc)
        raise SystemExit("请查看新手指南中的排查步骤。修复后可重跑原步骤，基础版仍能使用。 / See the guide, then run the same step again. 01 still works.")
