"""Mel-Band RoFormer for inference, written for this project in plain PyTorch.

Architecture: Wang, Lu, Won, "Mel-Band RoFormer for Music Source Separation" (arXiv 2310.01809). Layer names follow
the MIT-licensed code by Phil Wang (lucidrains/BS-RoFormer) and Roman Solovyev, so published weights load unchanged.
"""
import math

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

RATE, FFT, HOP, BANDS, DIM, HEADS, HEAD, DEPTH = 44100, 2048, 441, 60, 384, 8, 64, 6
CHUNK = 8 * RATE


def mel_bands():
    """True where a Slaney mel band covers an FFT bin."""
    top = lambda hz: hz * 3 / 200 if hz < 1000 else 15 + math.log(hz / 1000) * 27 / math.log(6.4)
    mels = np.linspace(0, top(RATE / 2), BANDS + 2)
    edges = np.where(mels < 15, mels * 200 / 3, 1000 * np.exp((mels - 15) * math.log(6.4) / 27))
    bins = np.linspace(0, RATE / 2, FFT // 2 + 1)
    slopes = edges[:, None] - bins
    width = np.diff(edges)
    weight = np.minimum(-slopes[:-2] / width[:-1, None], slopes[2:] / width[1:, None])
    cover = weight > 0
    cover[0, 0] = cover[-1, -1] = True
    return torch.from_numpy(cover)


class Norm(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.scale, self.gamma = dim ** .5, nn.Parameter(torch.ones(dim))

    def forward(self, x):
        return F.normalize(x, dim=-1) * self.scale * self.gamma


class Rotary(nn.Module):
    def __init__(self):
        super().__init__()
        self.freqs = nn.Parameter(1 / 10000 ** (torch.arange(0, HEAD, 2).float() / HEAD), requires_grad=False)

    def forward(self, x):
        angle = torch.arange(x.shape[-2], device=x.device, dtype=torch.float32)[:, None] * self.freqs.float()
        cos, sin = angle.cos().repeat_interleave(2, -1).to(x.dtype), angle.sin().repeat_interleave(2, -1).to(x.dtype)
        turned = torch.stack((-x[..., 1::2], x[..., ::2]), -1).flatten(-2)
        return x * cos + turned * sin


class Attention(nn.Module):
    def __init__(self, rotary):
        super().__init__()
        self.rotary_embed, self.norm = rotary, Norm(DIM)
        self.to_qkv, self.to_gates = nn.Linear(DIM, HEADS * HEAD * 3, bias=False), nn.Linear(DIM, HEADS)
        self.to_out = nn.Sequential(nn.Linear(HEADS * HEAD, DIM, bias=False))

    def forward(self, x):
        x = self.norm(x)
        q, k, v = self.to_qkv(x).unflatten(-1, (3, HEADS, HEAD)).permute(2, 0, 3, 1, 4)
        out = F.scaled_dot_product_attention(self.rotary_embed(q), self.rotary_embed(k), v)
        return self.to_out((out * self.to_gates(x).mT[..., None].sigmoid()).transpose(1, 2).flatten(-2))


class FeedForward(nn.Module):
    def __init__(self):
        super().__init__()
        self.net = nn.Sequential(Norm(DIM), nn.Linear(DIM, DIM * 4), nn.GELU(), nn.Identity(), nn.Linear(DIM * 4, DIM))

    def forward(self, x):
        return self.net(x)


class Block(nn.Module):
    def __init__(self, rotary):
        super().__init__()
        self.layers, self.norm = nn.ModuleList([nn.ModuleList([Attention(rotary), FeedForward()])]), Norm(DIM)

    def forward(self, x):
        for attend, feed in self.layers:
            x = x + attend(x)
            x = x + feed(x)
        return self.norm(x)


class BandSplit(nn.Module):
    def __init__(self, sizes):
        super().__init__()
        self.sizes = sizes
        self.to_features = nn.ModuleList(nn.Sequential(Norm(n), nn.Linear(n, DIM)) for n in sizes)

    def forward(self, x):
        return torch.stack([layer(part) for part, layer in zip(x.split(self.sizes, -1), self.to_features)], -2)


class Mask(nn.Module):
    def __init__(self, sizes):
        super().__init__()
        wide = DIM * 4
        self.to_freqs = nn.ModuleList(nn.Sequential(nn.Sequential(
            nn.Linear(DIM, wide), nn.Tanh(), nn.Linear(wide, wide), nn.Tanh(), nn.Linear(wide, n * 2)), nn.GLU(-1)) for n in sizes)

    def forward(self, x):
        return torch.cat([layer(part) for part, layer in zip(x.unbind(-2), self.to_freqs)], -1)


class Separator(nn.Module):
    """Stereo in, one stereo stem out: (batch, 2, samples)."""
    def __init__(self):
        super().__init__()
        cover = mel_bands()
        index = torch.arange(cover.shape[1]).expand_as(cover)[cover]
        self.register_buffer("index", (index[:, None] * 2 + torch.arange(2)).flatten(), persistent=False)
        self.register_buffer("share", cover.sum(0).repeat_interleave(2)[:, None], persistent=False)
        self.register_buffer("window", torch.hann_window(FFT), persistent=False)
        sizes = [4 * n for n in cover.sum(1).tolist()]
        time, freq = Rotary(), Rotary()
        self.layers = nn.ModuleList(nn.ModuleList([Block(time), Block(freq)]) for _ in range(DEPTH))
        self.band_split, self.mask_estimators = BandSplit(sizes), nn.ModuleList([Mask(sizes)])

    def forward(self, audio):
        batch = audio.shape[0]
        spec = torch.stft(audio.flatten(0, 1), FFT, HOP, window=self.window, return_complex=True)
        spec = spec.unflatten(0, (batch, 2)).transpose(1, 2).flatten(1, 2)  # frequency and channel interleaved
        with torch.autocast(audio.device.type, dtype=self.kind, enabled=self.kind != torch.float32):
            x = torch.view_as_real(spec[:, self.index]).transpose(1, 2).flatten(-2)
            x = self.band_split(x)
            for along_time, along_freq in self.layers:
                x = along_time(x.transpose(1, 2).flatten(0, 1)).unflatten(0, (batch, BANDS)).transpose(1, 2)
                x = along_freq(x.flatten(0, 1)).unflatten(0, (batch, -1))
            mask = self.mask_estimators[0](x)
        mask = torch.view_as_complex(mask.float().unflatten(-1, (-1, 2)).contiguous()).transpose(1, 2)
        total = torch.zeros_like(spec).index_add_(1, self.index, mask)
        spec = (spec * total / self.share).unflatten(1, (-1, 2)).transpose(1, 2).flatten(0, 1)
        spec[:, 0] = 0
        return torch.istft(spec, FFT, HOP, window=self.window, length=audio.shape[-1]).unflatten(0, (batch, 2))

    kind = torch.float32


def load(path, device, kind=torch.float32):
    weights = torch.load(path, map_location="cpu", weights_only=True, mmap=True)
    weights = weights.get("state_dict", weights)
    net = Separator()
    net.load_state_dict(weights, assign=True)
    net.kind = kind
    return net.eval().to(device)


@torch.inference_mode()
def run(net, audio, device, progress=lambda done, total: None):
    """audio: float32 array (2, samples). Overlapping windows, faded into each other. Less overlap where it is slow."""
    step, length = (4 if device == "cuda" else 6) * RATE, audio.shape[1]
    border = CHUNK - step
    padded = np.pad(audio, ((0, 0), (border, border + CHUNK)))
    fade = torch.hann_window(CHUNK + 2)[1:-1].numpy()
    out, weight = np.zeros_like(padded), np.zeros(padded.shape[1], np.float32)
    starts = range(0, length + border, step)
    for n, at in enumerate(starts):
        piece = padded[:, at:at + CHUNK]
        if np.abs(piece).max() > 1e-5:
            made = net(torch.from_numpy(piece).to(device)[None])[0].float().cpu().numpy()
            out[:, at:at + CHUNK] += made * fade
        weight[at:at + CHUNK] += fade
        progress(n + 1, len(starts))
    return (out / np.maximum(weight, 1e-6))[:, border:border + length]
