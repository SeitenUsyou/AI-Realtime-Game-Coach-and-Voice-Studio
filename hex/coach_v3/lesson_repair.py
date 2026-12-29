"""仅供迁移使用。按同一英雄清理被多次写入的局中快照，旧文件始终只读。"""
from collections import defaultdict
from copy import deepcopy
from datetime import datetime
import re


_AUTO_FIELDS = {"mode", "date", "clock", "kda", "items", "result", "fragment"}
_GAME_IDS = ("gameId", "game_id", "matchId", "match_id")


def _point(row):
    if not isinstance(row, dict):
        return None
    mode = row.get("mode")
    if not isinstance(mode, str) or not mode.strip() or mode.strip().upper() in {"UNKNOWN", "未知"}:
        return None
    dt, clock = row.get("date"), row.get("clock")
    if not isinstance(dt, str) or not isinstance(clock, str):
        return None
    m = re.fullmatch(r"([0-9]{2,3}):([0-5][0-9])", clock)
    if not m or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}", dt):
        return None
    try:
        ended = datetime.strptime(dt, "%Y-%m-%d %H:%M")
    except ValueError:
        return None
    elapsed = int(m[1]) * 60 + int(m[2])
    if elapsed < 60:  # 历史教练只保存时长达到一分钟的记录
        return None
    minute = ended.toordinal() * 86400 + ended.hour * 3600 + ended.minute * 60
    return mode, minute - elapsed, elapsed


def _compact(records, points, remove):
    if len(points) < 2 or points[-1][0] - points[0][0] > 59:
        return  # 必须共享一个可能的开局时刻，避免相邻片段串成一条长链
    order = [i for _, _, i in sorted(points, key=lambda p: p[1])]
    if len({elapsed for _, elapsed, _ in points}) != len(order):
        return
    ids, terminal, automatic = set(), [], []
    previous = None
    for i in order:
        row = records[i]
        for key in _GAME_IDS:
            if row.get(key):
                ids.add(str(row[key]))
        if len(ids) > 1:
            return
        if "kda" in row:
            m = re.fullmatch(r"([0-9]{1,4})/([0-9]{1,4})/([0-9]{1,4})", str(row["kda"]))
            if not m:
                return
            scores = tuple(map(int, m.groups()))
            if previous and any(a > b for a, b in zip(previous, scores)):
                return
            previous = scores
        if row.get("result") in ("胜", "负", "胜利", "失败", "Win", "Lose"):
            terminal.append(i)
        elif row.get("result") not in ("", None):
            return
        elif not any(k not in _AUTO_FIELDS and k not in _GAME_IDS and v for k, v in row.items()):
            # 非空的教训、练习、点评乃至未知附加内容都保留。
            automatic.append(i)

    if terminal == [order[-1]]:
        remove.update(automatic)
    elif not terminal and len(automatic) >= 2:
        remove.update(automatic[:-1])
        records[automatic[-1]]["fragment"] = True


def clean_rows(rows):
    """输入单个英雄的已合并列表，保持剩余行相对次序。不修改传入的记录。"""
    records = deepcopy(list(rows))
    by_mode, remove = defaultdict(list), set()
    for i, row in enumerate(records):
        point = _point(row)
        if point is not None:
            mode, start, elapsed = point
            by_mode[mode].append((start, elapsed, i))
    for points in by_mode.values():
        group = []
        for p in sorted(points):
            # 结束日期只记到分钟。推算的开局时间代表闭区间 [start, start+59]。
            if group and p[0] > group[-1][0] + 59:
                _compact(records, group, remove)
                group = []
            group.append(p)
        _compact(records, group, remove)
    return [row for i, row in enumerate(records) if i not in remove]
