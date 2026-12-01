"""
节日日期表：远程拉取、解析与本地缓存。
Copyright (c) 2026 Lisselde_E <Lisselde.E@outlook.com>.
Licensed under the GNU General Public License v3.0.
"""
import json
import os
import re
import ssl
import threading
import urllib.request
from datetime import date, datetime
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import QObject, Signal

from config import Config

# 单个日期表文件的体积上限，防止异常响应把内存撑满
_MAX_BYTES = 64 * 1024
# 单个节日区间的最大天数，超出视为脏数据丢弃
_MAX_SPAN_DAYS = 62

_HEADER_RE = re.compile(r'^#\s*(\d{4})\s*$')
_SECTION_RE = re.compile(r'^---\s*(.+?)\s*---$')
_ENTRY_RE = re.compile(
    r'^-\s*([a-z_]+)\s*:\s*(\d{4}-\d{2}-\d{2})'
    r'(?:\s*[~-]\s*(\d{4}-\d{2}-\d{2}))?\s*$')

Span = Tuple[date, date]
Schedule = Dict[str, List[Span]]

_cache: Optional[Schedule] = None
_attempted_years = set()


# ---------------------------------------------------------------- 解析


def _parse_date(text: str) -> Optional[date]:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def parse_year(text: str, year: int) -> Optional[Schedule]:
    """解析一年的日期表；结构非法或没有任何有效条目时返回 None。

    节日的地区归属由程序内的注册表决定，文件里的 --- china --- 只是分组，
    不参与判断，避免远程文件把节日挪到另一个地区。
    """
    if not text or len(text.encode('utf-8', 'ignore')) > _MAX_BYTES:
        return None

    from ui.festival import FESTIVALS  # 延迟导入，避免模块加载顺序问题

    header_seen = False
    schedule: Schedule = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        header = _HEADER_RE.match(line)
        if header:
            if header_seen or int(header.group(1)) != year:
                return None
            header_seen = True
            continue
        if _SECTION_RE.match(line):
            continue
        entry = _ENTRY_RE.match(line)
        if not entry:
            continue

        key = entry.group(1)
        start = _parse_date(entry.group(2))
        end = _parse_date(entry.group(3)) if entry.group(3) else start
        if key not in FESTIVALS or start is None or end is None:
            continue
        if start > end or (end - start).days > _MAX_SPAN_DAYS:
            continue
        if not all(abs(day.year - year) <= 1 for day in (start, end)):
            continue
        schedule.setdefault(key, []).append((start, end))

    if not header_seen or not schedule:
        return None
    return schedule


# ---------------------------------------------------------------- 缓存


def _cache_path():
    return Config.get_real_appdata() / "festival.json"


def _read_cache() -> dict:
    path = _cache_path()
    try:
        with open(path, 'r', encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_cache(data: dict):
    """原子写：先写临时文件再替换，失败时不动旧文件。"""
    path = _cache_path()
    tmp = path.with_suffix('.tmp')
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except OSError:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _merge_year(year: int, schedule: Schedule):
    data = _read_cache()
    years = data.get("years")
    if not isinstance(years, dict):
        years = {}
    years[str(year)] = {
        key: [[start.isoformat(), end.isoformat()] for start, end in spans]
        for key, spans in schedule.items()
    }
    today_year = date.today().year
    # 只保留今年及前后一年，避免缓存无限增长
    years = {y: v for y, v in years.items()
             if y.isdigit() and abs(int(y) - today_year) <= 1}
    _write_cache({
        "schema": 1,
        "updated": datetime.now().isoformat(timespec='seconds'),
        "years": years,
    })

    # 落盘失败（目录只读、磁盘满）时本次会话仍然可用，只是下次启动要重拉
    global _cache
    merged = dict(_cache or {})
    for key, spans in schedule.items():
        merged[key] = list(spans)
    _cache = merged


def invalidate():
    """丢弃内存缓存，下次读取时重新读盘。"""
    global _cache
    _cache = None


def has_year(year: int) -> bool:
    """缓存里是否已有该年份的合法数据（有则启动时不必再联网）。"""
    data = _read_cache()
    years = data.get("years")
    if not isinstance(years, dict):
        return False
    entry = years.get(str(year))
    return isinstance(entry, dict) and bool(entry)


def get_schedule() -> Schedule:
    """读取缓存并展开为 {节日 key: [(start, end), ...]}；无数据返回空字典。"""
    global _cache
    if _cache is not None:
        return _cache

    data = _read_cache()
    years = data.get("years")
    merged: Schedule = {}
    if isinstance(years, dict):
        for entry in years.values():
            if not isinstance(entry, dict):
                continue
            for key, spans in entry.items():
                if not isinstance(spans, list):
                    continue
                for span in spans:
                    try:
                        start = _parse_date(span[0])
                        end = _parse_date(span[1])
                    except (TypeError, IndexError, ValueError):
                        continue
                    if start and end and start <= end:
                        merged.setdefault(key, []).append((start, end))
    _cache = merged
    return merged


# ---------------------------------------------------------------- 拉取


def _download(year: int) -> Optional[str]:
    url = Config.FESTIVAL_URL.format(year=year)
    # 与公告一致：优先 certifi 根证书，打包/系统证书库缺失时不至于全部失败
    try:
        import certifi
        context = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        context = ssl.create_default_context()

    request = urllib.request.Request(url)
    request.add_header('User-Agent', Config.APP_NAME)
    with urllib.request.urlopen(request, timeout=10, context=context) as response:
        raw = response.read(_MAX_BYTES + 1)
    if len(raw) > _MAX_BYTES:
        return None
    return raw.decode('utf-8', 'ignore')


class ScheduleLoader(QObject):
    """后台拉取当年日期表；同一进程内每年只尝试一次。

    finished(ok) 在 Qt 主线程回调：ok 为 True 表示本次写入了新的有效数据。
    """

    finished = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._running = False

    def start(self, year: int):
        if self._running or year in _attempted_years:
            return
        _attempted_years.add(year)
        self._running = True
        threading.Thread(target=self._run, args=(year,),
                         name='festival-schedule', daemon=True).start()

    def _run(self, year: int):
        ok = False
        try:
            text = _download(year)
            schedule = parse_year(text, year) if text else None
            if schedule:
                _merge_year(year, schedule)
                ok = True
        except Exception:
            ok = False
        self._running = False
        self.finished.emit(ok)
