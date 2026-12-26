"""Run alongside python run.py --feed frame.json. Writes fictional events only."""
import json
from pathlib import Path
import time

frames = [(86, 2, 1, False, True), (79, 3, 3, True, False), (56, 1, 3, True, False),
          (23, 2, 3, True, False), (68, 3, 2, False, False)]
target = Path("frame.json")
if target.exists():
    raise SystemExit("frame.json exists. Run this demo in an empty directory.")
try:
    for i in range(120):
        hp, allies, enemies, combat, unspent = frames[(i // 8) % len(frames)]
        row = dict(clock=f"{8+i//60:02}:{i%60:02}", hp=hp, allies=allies, enemies=enemies,
                   combat=combat, unspent=unspent, level=9+i//40)
        tmp = target.with_suffix(".json.part")
        with tmp.open("x", encoding="utf8") as handle:
            json.dump(row, handle)
        tmp.replace(target)
        time.sleep(1)
finally:
    print("Demo ended. The last frame is still available in frame.json.")
