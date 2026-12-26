"""Optional loopback adapter. Run with the separate IndexTTS virtual environment."""
import argparse
import json
import math
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import random
import sys
import tempfile


def reference(root, value, group):
    directory = (root / group).resolve(strict=True)
    path = Path(value).resolve(strict=True)
    if (directory.parent != root or path.parent.parent != directory or
            path.suffix.lower() != ".wav" or not path.is_file() or
            not 0 < path.stat().st_size <= 32_000_000):
        raise ValueError("Invalid reference")
    return str(path)


def parameters(root, data):
    text = data.get("text")
    if not isinstance(text, str) or not 0 < len(text.strip()) <= 2400:
        raise ValueError("Invalid line")
    lang = data.get("lang", "ZH")
    if lang not in ("ZH", "EN"):
        raise ValueError("Invalid language")
    args = dict(text=text, lang=lang, spk_audio_prompt=reference(root, data["spk_audio_prompt"], "voices"))
    if data.get("emo_audio_prompt") and data["emo_audio_prompt"] != data["spk_audio_prompt"]:
        args["emo_audio_prompt"] = reference(root, data["emo_audio_prompt"], "emo_clips")
    for key, low, high in (("emo_alpha", 0, 1), ("duration_factor", .5, 2)):
        num = data.get(key, 1)
        if type(num) not in (int, float) or not math.isfinite(num) or not low <= num <= high:
            raise ValueError("Invalid factor")
        args[key] = num
    seed = data.get("seed")
    if seed is not None and (type(seed) is not int or not 0 <= seed < 2**31):
        raise ValueError("Invalid seed")
    return args, seed


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def allowed(self):
        return (self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"
                and "Origin" not in self.headers and "Sec-Fetch-Site" not in self.headers)

    def reply(self, code, body=b"{}", kind="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.allowed() and self.path == "/health":
            return self.reply(200, b'{"ok":true,"loaded":true,"ckpt_exists":true}')
        self.reply(403)

    def do_POST(self):
        if not self.allowed() or self.path != "/tts" or self.headers.get_content_type() != "application/json":
            return self.reply(403)
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 32000:
                raise ValueError()
            params, seed = parameters(self.server.assets, json.loads(self.rfile.read(size)))
        except (KeyError, TypeError, AttributeError, ValueError, OSError, RuntimeError):
            return self.reply(400)
        try:
            if seed is not None:
                import torch
                import numpy
                random.seed(seed)
                numpy.random.seed(seed)
                torch.manual_seed(seed)
            with tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / "take.wav"
                self.server.model.infer(output_path=str(path), **params)
                wav = path.read_bytes()
        except Exception as exc:
            print("合成失败，请检查参考音格式、显存和模型。 / Rendering failed. Check the reference file and GPU memory.", type(exc).__name__, flush=True)
            return self.reply(500)
        self.reply(200, wav, "audio/wav")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--assets", required=True, type=Path)
    parser.add_argument("--port", default=9886, type=int)
    args = parser.parse_args()
    sys.path.insert(0, str(Path.cwd()))
    with HTTPServer(("127.0.0.1", args.port), Handler) as http:
        http.assets = args.assets.resolve(strict=True)
        print("正在初始化 PyTorch…", flush=True)
        import torch
        if not torch.cuda.is_available():
            raise SystemExit("未找到可用的 NVIDIA 显卡。请检查驱动，或使用工作台的 Windows 语音。 / No usable NVIDIA GPU. Windows voices still work.")
        print("正在加载 IndexTTS 2.5，请等待… / Loading, please wait", flush=True)
        from indextts.infer_v2_5 import IndexTTS2
        http.model = IndexTTS2(cfg_path="checkpoints/config.yaml", model_dir="checkpoints",
                              use_bf16=torch.cuda.is_bf16_supported(), use_cuda_kernel=False,
                              use_deepspeed=False)
        print(f"IndexTTS 2.5 已就绪 / ready · 127.0.0.1:{http.server_port} · 请保留此窗口 / keep this window open", flush=True)
        http.serve_forever()


if __name__ == "__main__":
    main()
