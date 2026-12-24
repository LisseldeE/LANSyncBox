"""
公告拉取模块
启动时后台拉取远程公告文件，解析批次号与版本定向正文，供主界面胶囊提示显示
Copyright (c) 2026 Lisselde_E <Lisselde.E@outlook.com>.
Licensed under the GNU General Public License v3.0.
"""
import re
import ssl
import urllib.request

from config import Config

# 公告批次号：日期 + 当日序号（如 26.9.15.2）
_VERSION_RE = re.compile(r'^(\d{2})\.(\d{1,2})\.(\d{1,2})\.(\d+)$')

# 定向指令行：普通公告正文也可能含冒号，仅锚定行首 "# 目标:正文" 形式
_TARGETED_RE = re.compile(r'^#\s*([^：:]+?)\s*[：:]\s*(.*)$')

# 版本定向规则：R> / R< / R= 与旧式精确 R，比较对象为本端程序版本号
_RULE_RE = re.compile(r'^R(>|<|=)?(\d+(?:\.\d+)*)$')

# 平台渠道前缀：A=全部渠道，T=ENABLE_CHECK_UPDATE=True（GitHub 直装），
# F=ENABLE_CHECK_UPDATE=False（微软商店）
_CHANNELS = ('A', 'T', 'F')

# 定向目标的语言后缀（与 I18n.set_language 的取值一致）
_LANG_SUFFIXES = ("zh_CN", "en_US")


def _version_tuple(ver: str):
    """程序版本号 'R1.2.7.0' → (1, 2, 7, 0)；非法返回空元组"""
    text = ver.strip()
    if text.startswith('R'):
        text = text[1:]
    parts = text.split('.')
    if not parts or not all(p.isdigit() for p in parts):
        return ()
    return tuple(int(p) for p in parts)


def _compare_versions(a, b) -> int:
    """逐段比较版本元组（短的一方补 0），返回 -1/0/1"""
    n = max(len(a), len(b))
    a = a + (0,) * (n - len(a))
    b = b + (0,) * (n - len(b))
    return (a > b) - (a < b)


def _rule_matches(base: str, local) -> bool:
    """版本定向规则是否命中本端版本（ALL 由调用方单独处理）"""
    m = _RULE_RE.match(base)
    if m is None or not local:
        return False
    target = _version_tuple(m.group(2))
    if not target:
        return False
    op = m.group(1) or '='
    diff = _compare_versions(local, target)
    if op == '>':
        return diff > 0
    if op == '<':
        return diff < 0
    return diff == 0


def _parse_version(ver: str):
    """解析公告批次号 '26.9.15.2' → (26, 9, 15, 2)；非法格式返回 None"""
    m = _VERSION_RE.match(ver.strip())
    if m is None:
        return None
    return tuple(int(g) for g in m.groups())


def is_newer(remote: str, stored: str) -> bool:
    """remote 是否新于 stored（按日期+序号元组比较）。

    记录为空视为首次启动：拉取到合法批次即视为新公告返回 True。
    remote 非法返回 False（不显示也不更新记录，下次启动重试）。
    """
    r = _parse_version(remote)
    if r is None:
        return False
    if not stored:
        return True
    s = _parse_version(stored)
    if s is None:
        return True
    return r > s


def _split_target(target: str):
    """拆分定向目标为 (基础目标, 语言后缀)；无语言后缀时语言为 None。

    'AR>1.0.0.0_zh_CN' → ('AR>1.0.0.0', 'zh_CN')；'AALL' → ('AALL', None)
    """
    for lang in _LANG_SUFFIXES:
        if target.endswith("_" + lang):
            return target[:-(len(lang) + 1)], lang
    return target, None


def _parse_target_base(base: str):
    """解析目标基础部分 → (平台前缀, 版本条件) 或 None。

    目标必须带平台前缀：[ATF](ALL|R条件)，如 AALL / TR>1.0.0.0 / FR<1.0.0.0。
    """
    if len(base) <= 1 or base[0] not in _CHANNELS:
        return None
    rest = base[1:]
    if rest == 'ALL' or _RULE_RE.match(rest):
        return base[0], rest
    return None


def _channel_matches(channel: str, check_update_enabled: bool) -> bool:
    """平台渠道是否命中当前构建：A 全平台，T 仅 GitHub 版，F 仅微软商店版。"""
    if channel == 'T':
        return bool(check_update_enabled)
    if channel == 'F':
        return not bool(check_update_enabled)
    return channel == 'A'


def _select_for_version(body: str, local_version: str, lang: str = "",
                        check_update_enabled=None) -> str:
    """按本端平台渠道、程序版本号与界面语言从公告正文中选取唯一显示文本。

    公告正文从第二行起，可含若干行定向指令行，形如：
        # AALL_zh_CN：全平台全部版本的中文内容
        # AALL_en_US：全平台全部版本的英文内容
        # TR>1.0.0.0_zh_CN：仅 GitHub 版且高于该版本的端可见
        # FR<1.0.0.0_en_US：仅微软商店版且低于该版本的端可见
        # AR=1.0.0.0：全平台且仅该版本可见（AR1.0.0.0 为同义的精确写法）
        # 不带语言后缀时对所有语言生效
    平台前缀 A=全平台，T=ENABLE_CHECK_UPDATE=True，F=ENABLE_CHECK_UPDATE=False。

    - 先按版本规则命中，再回落到不限版本的 ALL（与文件顺序无关）；
    - 同一档内优先当前语言，其次无语言后缀；再优先平台专属（T/F），
      最后按文件内自上而下；
    - 命中的行只返回该行正文，多行绝不拼接；
    - 全部未命中则返回空串（本端不该显示内容）。
    """
    if not body:
        return ""
    if check_update_enabled is None:
        check_update_enabled = Config.ENABLE_CHECK_UPDATE

    lines = body.strip().splitlines()
    targeted = []          # 已解析出的定向 (行序, 渠道, 版本条件, 语言, 正文)
    for index, ln in enumerate(lines):
        m = _TARGETED_RE.match(ln.strip())
        if not m:
            continue
        target = m.group(1).strip()
        text = m.group(2).strip()
        base, target_lang = _split_target(target)
        parsed = _parse_target_base(base)
        if parsed is None:
            targeted.append((index, None, None, target_lang, text))
        else:
            channel, selector = parsed
            targeted.append((index, channel, selector, target_lang, text))

    local = _version_tuple(local_version)
    lang_first = lang or None
    best = None    # ((优先级键), 正文)
    for index, channel, selector, target_lang, text in targeted:
        if channel is None:
            continue
        if not _channel_matches(channel, check_update_enabled):
            continue
        if target_lang is not None and target_lang != lang_first:
            continue
        if selector == 'ALL':
            tier = 1
        else:
            if not _rule_matches(selector, local):
                continue
            tier = 0
        lang_rank = 0 if target_lang == lang_first else 1
        channel_rank = 0 if channel in ('T', 'F') else 1
        key = (tier, lang_rank, channel_rank, index)
        if best is None or key < best[0]:
            best = (key, text)
    return best[1] if best is not None else ""


def fetch_announcement():
    """从远程拉取公告文件，并按本端版本分别解析各语言的正文。

    文件格式（v1 定向投递）：
        第一行：公告批次号（如 26.12.18.1）
        其后若干行：版本定向指令行 "# 目标:正文"，目标为
                     [A|T|F](ALL|R条件)[_语言]，可带语言后缀；
                     平台前缀 A=全平台、T=GitHub 版、F=微软商店版，
                     版本条件支持 R> / R< / R= 与精确 R
                     （如 "# AALL_zh_CN:…"、"# TR>1.0.0.0_en_US:…"）
    返回: (批次号字符串, 各语言正文 dict) 元组
        成功: ("26.9.15.2", {"zh_CN": "中文正文", "en_US": "英文正文"})
        失败: (None, "错误描述")；格式非法: (None, None)
        本端该语言无内容: ("26.9.15.2", {"zh_CN": "", "en_US": ""})
                          —— 批次号已更新但本端无正文可显示
    """
    # 优先使用 certifi 自带 CA 根证书（macOS 及打包环境的系统证书库常缺失，
    # 会导致 CERTIFICATE_VERIFY_FAILED）；certifi 缺失时回退默认上下文。
    # 证书异常由下方 except 转为返回错误，调用方静默降级。
    try:
        import certifi
        ssl_context = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        ssl_context = ssl.create_default_context()

    req = urllib.request.Request(Config.ANNOUNCEMENT_URL)
    req.add_header('User-Agent', Config.APP_NAME)

    try:
        with urllib.request.urlopen(req, timeout=15, context=ssl_context) as response:
            body = response.read().decode('utf-8').strip()
    except Exception as e:
        return None, str(e)

    lines = body.splitlines()
    if not lines or _parse_version(lines[0].strip()) is None:
        return None, None
    version = lines[0].strip()
    body_text = '\n'.join(lines[1:])
    texts = {
        lang: _select_for_version(body_text, Config.APP_VERSION, lang)
        for lang in _LANG_SUFFIXES
    }
    return version, texts
