"""
胶囊提示音：运行时合成两段轻柔提示音并用 QSoundEffect 播放。
Copyright (c) 2026 Lisselde_E <Lisselde.E@outlook.com>.
Licensed under the GNU General Public License v3.0.
"""
import math
import os
import random
import struct
import time
import wave
from pathlib import Path

from PySide6.QtCore import QThread, QUrl
from PySide6.QtWidgets import QApplication

try:
    from PySide6.QtMultimedia import QSoundEffect
except Exception:  # 缺少多媒体后端时静默降级，不影响主流程
    QSoundEffect = None

from config import Config, UserConfig


_SAMPLE_RATE = 44100
_PEAK = 0.35             # 合成波形峰值（再经 QSoundEffect 音量衰减，保持轻柔）
_EFFECT_VOLUME = 0.55
_ATTACK = 0.006          # 起音时间，避免爆音

# 投递提示音：木质马林巴两音（C5 → E5，大调三度上行），约 0.33s；
# 带短促木质敲击头与温暖余音，比公告明显短，松快但不电子
_DELIVERY_DURATION = 0.33
_DELIVERY_NOTES = [
    (0.000, 523.25, 0.86, 0.27),   # C5
    (0.080, 659.25, 1.00, 0.25),   # E5
]

# 公告提示音：三音上行短句（E5 → G5 → C6），约 0.64s，比投递更舒展
_ANNOUNCEMENT_DURATION = 0.64
_ANNOUNCEMENT_TAU = 0.16
_ANNOUNCEMENT_NOTES = [
    (0.000, 659.25, 0.82, 0.34),   # E5
    (0.125, 783.99, 0.90, 0.34),   # G5
    (0.250, 1046.50, 1.00, 0.39),  # C6
]

# 私信提示音：沿用上一版投递铃音（G5 → D6，0.36s），与现版马林巴投递音区分
_CHAT_DURATION = 0.36
_CHAT_TAU = 0.10
_CHAT_NOTES = [
    (0.000, 783.99, 0.88, 0.24),   # G5
    (0.085, 1174.66, 1.00, 0.275), # D6
]

_SOUND_SPECS = {
    "delivery": ("capsule_delivery_v4.wav", _DELIVERY_NOTES,
                 _DELIVERY_DURATION, 0.0),
    "announcement": ("capsule_announcement_v1.wav", _ANNOUNCEMENT_NOTES,
                     _ANNOUNCEMENT_DURATION, _ANNOUNCEMENT_TAU),
    "chat": ("capsule_chat_v1.wav", _CHAT_NOTES,
             _CHAT_DURATION, _CHAT_TAU),
}


def _render_notes(notes, duration: float, tau: float, peak: float = _PEAK):
    """合成柔和的拨弦/钟琴质感波形：正弦基音 + 快速衰减泛音。"""
    total = int(_SAMPLE_RATE * duration)
    samples = [0.0] * total
    for start, freq, amp, note_len in notes:
        i0 = int(start * _SAMPLE_RATE)
        count = min(int(note_len * _SAMPLE_RATE), total - i0)
        if count <= 0:
            continue
        for i in range(count):
            t = i / _SAMPLE_RATE
            env = min(1.0, t / _ATTACK) * math.exp(
                -max(0.0, t - _ATTACK) / tau)
            remain = note_len - t
            if remain < 0.03:
                env *= max(0.0, remain / 0.03)
            w = 2.0 * math.pi * freq * t
            val = (math.sin(w)
                   + 0.14 * math.sin(2.0 * w) * math.exp(-t / (tau * 0.8))
                   + 0.04 * math.sin(3.0 * w) * math.exp(-t / (tau * 0.6)))
            samples[i0 + i] += amp * env * val
    max_abs = max((abs(v) for v in samples), default=0.0) or 1.0
    scale = peak / max_abs
    return [v * scale for v in samples]


def _render_marimba(notes, duration: float, peak: float = 0.27):
    """合成木质马林巴/木琴两音：基音 + 快速衰减的第四分音 + 极短敲击噪声。"""
    total = int(_SAMPLE_RATE * duration)
    samples = [0.0] * total
    rng = random.Random(7)
    tau = 0.10
    for start, freq, amp, note_len in notes:
        i0 = int(start * _SAMPLE_RATE)
        count = min(int(note_len * _SAMPLE_RATE), total - i0)
        if count <= 0:
            continue
        for i in range(count):
            t = i / _SAMPLE_RATE
            env = min(1.0, t / 0.004) * math.exp(-t / tau)
            remain = note_len - t
            if remain < 0.03:
                env *= max(0.0, remain / 0.03)
            w = 2.0 * math.pi * freq * t
            val = (math.sin(w)
                   + 0.16 * math.sin(4.0 * w) * math.exp(-t / (tau * 0.28))
                   + 0.05 * math.sin(2.0 * w) * math.exp(-t / (tau * 0.5)))
            samples[i0 + i] += amp * env * val
        # 极轻的木质敲击头，让音色有“实体乐器”的触感
        click_n = int(0.005 * _SAMPLE_RATE)
        for i in range(min(click_n, total - i0)):
            t = i / _SAMPLE_RATE
            samples[i0 + i] += (amp * rng.uniform(-1, 1)
                                * min(1.0, t / 0.001)
                                * math.exp(-t / 0.0015) * 0.035)
    max_abs = max((abs(v) for v in samples), default=0.0) or 1.0
    scale = peak / max_abs
    return [v * scale for v in samples]


def _render_sound(kind: str):
    """按音效类型选择合成器生成采样。"""
    _, notes, duration, tau = _SOUND_SPECS[kind]
    if kind == "delivery":
        return _render_marimba(notes, duration)
    return _render_notes(notes, duration, tau)


def _write_wav(path: Path, samples):
    """把浮点采样写成 16-bit 单声道 WAV。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    frames = b"".join(
        struct.pack("<h", int(max(-1.0, min(1.0, s)) * 32767)) for s in samples)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(_SAMPLE_RATE)
        wf.writeframes(frames)


class SoundEffects:
    """提示音播放管理：按配置开关控制，投递与私信各自带最小间隔防连续轰炸。"""

    _effects = {}
    _last_delivery = 0.0
    _last_chat = 0.0
    DELIVERY_COOLDOWN = 1.0   # 连续投递的最小提示间隔（秒）
    CHAT_COOLDOWN = 1.0       # 连续私信的最小提示间隔（秒）

    @classmethod
    def reset(cls):
        """清空缓存状态（供测试或配置重载使用）。"""
        cls._effects.clear()
        cls._last_delivery = 0.0
        cls._last_chat = 0.0

    @classmethod
    def _audio_available(cls) -> bool:
        if QSoundEffect is None:
            return False
        app = QApplication.instance()
        if app is None:
            return False
        if QThread.currentThread() != app.thread():
            return False
        # 离屏/无界面测试环境不播放，避免测试时出声
        if os.environ.get("QT_QPA_PLATFORM", "").lower() in ("offscreen", "minimal"):
            return False
        return True

    @classmethod
    def _wav_path(cls, kind: str) -> Path:
        filename = _SOUND_SPECS[kind][0]
        folder = Config.get_real_appdata() / "sounds"
        path = folder / filename
        if not path.exists():
            _write_wav(path, _render_sound(kind))
        return path

    @classmethod
    def _ensure_effect(cls, kind: str):
        if not cls._audio_available():
            return None
        effect = cls._effects.get(kind)
        if effect is not None:
            return effect
        try:
            effect = QSoundEffect()
            effect.setSource(QUrl.fromLocalFile(str(cls._wav_path(kind))))
            effect.setLoopCount(1)
            effect.setVolume(_EFFECT_VOLUME)
        except Exception:
            return None
        cls._effects[kind] = effect
        return effect

    @classmethod
    def play_delivery(cls) -> bool:
        """播放投递提示音；开关关闭或处于冷却期时无声返回。"""
        if not UserConfig.get_delivery_sound_enabled():
            return False
        now = time.monotonic()
        if now - cls._last_delivery < cls.DELIVERY_COOLDOWN:
            return False
        effect = cls._ensure_effect("delivery")
        if effect is None:
            return False
        cls._last_delivery = now
        effect.play()
        return True

    @classmethod
    def play_announcement(cls) -> bool:
        """播放公告提示音；开关关闭时无声返回。"""
        if not UserConfig.get_announcement_sound_enabled():
            return False
        effect = cls._ensure_effect("announcement")
        if effect is None:
            return False
        effect.play()
        return True

    @classmethod
    def play_chat(cls) -> bool:
        """播放私信提示音；开关关闭或处于冷却期时无声返回。"""
        if not UserConfig.get_chat_sound_enabled():
            return False
        now = time.monotonic()
        if now - cls._last_chat < cls.CHAT_COOLDOWN:
            return False
        effect = cls._ensure_effect("chat")
        if effect is None:
            return False
        cls._last_chat = now
        effect.play()
        return True


def play_delivery_sound() -> bool:
    """投递提示音入口。"""
    return SoundEffects.play_delivery()


def play_announcement_sound() -> bool:
    """公告提示音入口。"""
    return SoundEffects.play_announcement()


def play_chat_sound() -> bool:
    """私信提示音入口。"""
    return SoundEffects.play_chat()
