"""Material worker: one file in, a dry voice and short reference clips out.

Runs in its own Python environment (see setup_prep.py) and reports through JSON lines on standard output.
"""
import argparse
import json
from pathlib import Path
import sys
import wave

import numpy as np

RATE = 44100
LIMIT = 30 * 60


class Problem(Exception):
    pass


def say(**row):
    print(json.dumps(row), flush=True)


def read(path, start=0, limit=LIMIT):
    """Any audio or video file to float32 stereo at 44.1 kHz."""
    import av
    try:
        box = av.open(str(path))
    except av.FFmpegError:
        raise Problem("unreadable")
    with box:
        if not box.streams.audio:
            raise Problem("no_audio")
        stream = box.streams.audio[0]
        whole = float(stream.duration * stream.time_base) if stream.duration else float(box.duration or 0) / 1e6
        want = min(limit, max(0, whole - start)) or limit
        if start:
            if whole and start >= whole:
                raise Problem("range")
            box.seek(int(start * 1e6))
        turn = av.AudioResampler("fltp", "stereo", RATE)
        parts, count, skip = [], 0, None
        try:
            for frame in box.decode(stream):
                if skip is None:
                    skip = max(0, round((start - (frame.time or 0)) * RATE)) if start else 0
                for made in turn.resample(frame):
                    block = made.to_ndarray()
                    drop = min(skip, block.shape[1])
                    skip -= drop
                    parts.append(block[:, drop:])
                    count += block.shape[1] - drop
                if len(parts) % 200 == 0:
                    say(step="read", done=min(count / RATE, want), total=want)
                if count >= limit * RATE:
                    break
        except av.FFmpegError:
            if count < RATE:
                raise Problem("unreadable")  # a damaged end is fine, what was read before it stays
    audio = np.concatenate(parts, 1)[:, :limit * RATE].astype(np.float32) if parts else np.zeros((2, 0), np.float32)
    if audio.shape[1] < RATE or np.abs(audio).max() < 1e-3:
        raise Problem("silent")
    return audio, bool(whole and whole - start > limit + 1)


def loudness(mono, hop=RATE // 100):
    """dB every 10 ms over a 30 ms window."""
    power = np.concatenate(([0], np.cumsum(mono.astype(np.float64) ** 2)))
    at = np.arange(0, len(mono), hop)
    low, high = np.maximum(at - hop, 0), np.minimum(at + 2 * hop, len(mono))
    return 10 * np.log10((power[high] - power[low]) / (high - low) + 1e-10)


def runs(flags):
    edge = np.flatnonzero(np.diff(np.concatenate(([0], flags.astype(np.int8), [0]))))
    return [list(pair) for pair in zip(edge[::2], edge[1::2])]


def phrases(level):
    """Start and end of continuous speech, in 10 ms steps."""
    talk = level > max(np.percentile(level, 95) - 30, -52)
    found = []
    for start, end in runs(talk):
        if found and start - found[-1][1] < 25:
            found[-1][1] = end
        else:
            found.append([start, end])
    out = []
    for start, end in (row for row in found if row[1] - row[0] >= 15):
        while end - start > 1000:  # nobody pauses for 10 s: cut at the quietest moment
            cut = start + 500 + int(np.argmin(np.convolve(level[start + 500:start + 1000], np.ones(9) / 9, "same")))
            out.append([start, cut])
            start = cut
        out.append([start, end])
    return out


def pieces(level):
    """Join phrases into takes of 3 to 10 seconds. Each take is a list of (start, end) parts, long pauses are left out."""
    out, now, length = [], [], 0
    for start, end in phrases(level):
        gap = start - now[-1][1] if now else 0
        if now and (gap > 300 or length + min(gap, 60) + end - start > 1000):
            out.append((now, length))
            now, length, gap = [], 0, 0
        if now and gap <= 60:
            now[-1][1] = end
        else:
            now.append([start, end])
        length += min(gap, 60) + end - start
    out.append((now, length))
    return [take for take, length in out if length >= 300]


def judge(level, rest, take):
    """How much was removed around the voice (dB against the voice), and a score for the order of the list."""
    voice, other = (np.concatenate([row[start:end] for start, end in take]) for row in (level, rest))
    loud = voice > voice.max() - 30
    amount = lambda db: 10 * np.log10(np.mean(10 ** (db / 10)) + 1e-10)
    removed = amount(other) - amount(voice[loud])
    seconds = len(voice) / 100
    score = min(seconds, 6) / 6 + loud.mean() * .6 - max(0, removed + 12) * .04
    return round(float(removed), 1), float(score)


def tidy(audio):
    """The gain that brings speech to a steady level without clipping."""
    level = loudness(audio)
    speech = level[level > level.max() - 25]
    return min(10 ** ((-20 - 10 * np.log10(np.mean(10 ** (speech / 10)))) / 20), .89 / max(np.abs(audio).max(), 1e-4))


def splice(audio, take):
    """The parts of a take in a row, each with a little silence around it and soft edges."""
    out = []
    for n, (start, end) in enumerate(take):
        part = np.array(audio[max(0, start - (30 if n else 8)) * RATE // 100:(end + (15 if n == len(take) - 1 else 30)) * RATE // 100], np.float32)
        edge = min(RATE // 100, len(part) // 2)
        part[:edge] *= np.linspace(0, 1, edge)
        part[-edge:] *= np.linspace(1, 0, edge)
        out.append(part)
    return np.concatenate(out)


def store(path, audio):
    with wave.open(str(path), "wb") as out:
        out.setparams((1, 2, RATE, 0, "NONE", "none"))
        out.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())


def cut(voice, before, folder, start=0, most=12):
    """Write the best takes, each as cleaned voice and as the original sound for comparison."""
    voice, before = voice.mean(0), before.mean(0)
    level, rest = loudness(voice), loudness(before - voice)
    found = [(*judge(level, rest, take), take) for take in pieces(level)]
    rows = []
    for number, (removed, _, take) in enumerate(sorted(found, key=lambda row: -row[1])[:most], 1):
        clean, raw = splice(voice, take), splice(before, take)
        gain = tidy(clean)
        store(folder / f"clip-{number:02}.wav", clean * gain)
        store(folder / f"clip-{number:02}-original.wav", raw * min(gain, .89 / max(np.abs(raw).max(), 1e-4)))
        rows.append(dict(id=number, at=round(float(start + take[0][0] / 100), 1), seconds=round(len(clean) / RATE, 1), removed=removed))
    store(folder / "voice.wav", voice * tidy(voice))
    return rows


def device():
    import torch
    if torch.cuda.is_available():
        try:  # an old card can be visible and still have no compiled kernels
            torch.ones(8, device="cuda").sum().item()
            return "cuda", torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
        except RuntimeError:
            pass
    return "cpu", torch.float32


def separate(audio, weights, step):
    import torch
    import prep_net
    where, kind = device()
    for place, number in dict.fromkeys(((where, kind), ("cpu", torch.float32))):
        try:
            say(step=step, done=0, total=0, gpu=place == "cuda")
            net = prep_net.load(weights, place, number)
            return prep_net.run(net, audio, place, lambda done, total: say(step=step, done=done, total=total, gpu=place == "cuda"))
        except torch.cuda.OutOfMemoryError:
            net = None
            torch.cuda.empty_cache()
    raise Problem("memory")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--start", type=float, default=0)
    parser.add_argument("--seconds", type=float, default=LIMIT)
    parser.add_argument("--music", action="store_true")
    parser.add_argument("--echo", action="store_true")
    args = parser.parse_args()
    try:
        say(step="read", done=0, total=0)
        audio, cropped = read(args.folder / "source", args.start, int(min(args.seconds, LIMIT)))
        say(step="loaded")
        audio = audio * min(.9 / np.abs(audio).max(), 8)
        voice = audio
        if args.music:
            voice = separate(voice, args.models / "vocals.ckpt", "music")
        if args.echo:
            voice = separate(voice, args.models / "dry.ckpt", "echo")
        say(step="cut", done=0, total=0)
        if np.abs(voice).max() < 3e-3:
            raise Problem("no_voice")
        rows = cut(voice, audio, args.folder, args.start)
        if not rows:
            raise Problem("no_voice")
        say(step="done", clips=rows, seconds=round(audio.shape[1] / RATE, 1), cropped=cropped)
    except Problem as exc:
        say(error=str(exc))
        return 2
    except MemoryError:
        say(error="memory")
        return 2


if __name__ == "__main__":
    sys.exit(main())
