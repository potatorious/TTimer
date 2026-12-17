"""Windows audio output. Schedule countdown cues at exact sample boundaries."""

from array import array
import ctypes as c
from ctypes import wintypes as w
from math import exp, pi, sin
from collections import deque
from random import Random
from pathlib import Path
from threading import Event, Thread
import wave

RATE = 44100
FRAME_BYTES = 2
MAX_SECONDS = 600
MAX_FRAMES = RATE * MAX_SECONDS
DEFAULT_NAMES = ("tick.wav", "minute.wav", "5min.wav", "chime.wav")

WAVE_MAPPER = 0xFFFFFFFF  # Default playback device.
CALLBACK_EVENT = 0x50000
WAIT_FAILED = 0xFFFFFFFF
WHDR_DONE = 1
TIME_MS, TIME_SAMPLES, TIME_BYTES = 1, 2, 4


class WaveFormat(c.Structure):
    _pack_ = 1
    _fields_ = [
        ("format", w.WORD), ("channels", w.WORD), ("rate", w.DWORD),
        ("byte_rate", w.DWORD), ("alignment", w.WORD),
        ("bits", w.WORD), ("extra", w.WORD),
    ]


class WaveHeader(c.Structure):
    _fields_ = [
        ("data", c.c_void_p), ("length", w.DWORD), ("recorded", w.DWORD),
        ("user", c.c_size_t), ("flags", w.DWORD), ("loops", w.DWORD),
        ("next", c.c_void_p), ("reserved", c.c_size_t),
    ]


class Position(c.Structure):
    _fields_ = [("kind", w.UINT), ("value", w.DWORD), ("extra", w.DWORD)]


winmm = c.WinDLL("winmm")
kernel = c.WinDLL("kernel32", use_last_error=True)
winmm.waveOutOpen.argtypes = [
    c.POINTER(w.HANDLE), w.UINT, c.POINTER(WaveFormat),
    c.c_size_t, c.c_size_t, w.DWORD,
]
for operation in ("waveOutPause", "waveOutRestart", "waveOutReset", "waveOutClose"):
    getattr(winmm, operation).argtypes = [w.HANDLE]
for operation in ("waveOutPrepareHeader", "waveOutUnprepareHeader", "waveOutWrite"):
    getattr(winmm, operation).argtypes = [w.HANDLE, c.POINTER(WaveHeader), w.UINT]
winmm.waveOutGetPosition.argtypes = [w.HANDLE, c.POINTER(Position), w.UINT]
kernel.CreateEventW.argtypes = [c.c_void_p, w.BOOL, w.BOOL, w.LPCWSTR]
kernel.CreateEventW.restype = w.HANDLE
kernel.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
kernel.WaitForSingleObject.restype = w.DWORD
kernel.SetEvent.argtypes = kernel.CloseHandle.argtypes = [w.HANDLE]


def checked(result):
    if result:
        raise OSError(f"오디오 출력 장치를 사용할 수 없습니다. (WinMM {result})")


def pcm16(sample):
    # Boost quiet clips while keeping loud samples in the device's signed 16-bit range.
    return int(max(-32768, min(32767, sample)))


def make_clicks():
    noise = Random(47)

    def click(pitch, gain):
        clip = array("h")
        for frame in range(RATE // 56):
            t = frame / RATE
            body = sin(2 * pi * pitch * t) + 0.45 * sin(2 * pi * 3250 * t)
            crack = noise.uniform(-1, 1) * exp(-730 * t)
            clip.append(pcm16(gain * (8200 * body * exp(-340 * t) + 12500 * crack)))
        return clip

    minor = click(1680, 0.45)
    major = click(1460, 1.0)
    # A quartz movement gives a tiny impulse as the gear advances and settles.
    second = array("h", [0]) * round(RATE * 0.023)
    for delay, pitch, gain in ((0, 2840, 1190), (0.008, 2140, 620)):
        start = round(RATE * delay)
        for i in range(start, len(second)):
            t = (i - start) / RATE
            tick = sin(2 * pi * pitch * t) + 0.42 * sin(2 * pi * 3970 * t)
            second[i] += pcm16(gain * (tick + noise.uniform(-0.55, 0.55)) * exp(-535 * t))
    return second, minor, major


SECOND, MINUTE, FIVE_MINUTES = make_clicks()


def button_click():
    # A latch snaps over, followed by the short, damped stop of the knob.
    noise = Random(23)
    samples = array("h", [0]) * round(RATE * 0.048)
    for delay, pitch, level in ((0, 2240, 6800), (0.016, 935, 13400), (0.019, 1640, 3800)):
        start = round(RATE * delay)
        for i in range(start, len(samples)):
            t = (i - start) / RATE
            phase = 2 * pi * pitch * t
            snap = noise.uniform(-1, 1) * exp(-1050 * t)
            stop = (sin(phase) + 0.48 * sin(2.57 * phase)) * exp(-425 * t)
            samples[i] = pcm16(samples[i] + level * (snap + stop))
    return samples


BUTTON = button_click()


def default_tone(index):
    if index < 3:
        return (SECOND, MINUTE, FIVE_MINUTES)[index]
    samples = array("h")
    for sample in range(int(RATE * 0.55)):
        t = sample / RATE
        phase = t if t < 0.25 else t - 0.25
        length = 0.25 if t < 0.25 else 0.30
        frequency = 659.25 if t < 0.25 else 880
        envelope = min(1, phase / 0.005) * max(0, 1 - phase / length)
        samples.append(int(sin(2 * pi * frequency * phase) * envelope * 11000))
    return samples


def decode_file(path):
    if Path(path).suffix.lower() == ".wav":
        try:
            with wave.open(path, "rb") as source:
                frame_count, sample_rate = source.getnframes(), source.getframerate()
                if frame_count / sample_rate > MAX_SECONDS:
                    raise ValueError("음원은 최대 10분까지 재생할 수 있습니다.")
                if (source.getnchannels(), source.getsampwidth(), sample_rate) == (1, FRAME_BYTES, RATE):
                    return array("h", source.readframes(frame_count))
        except (wave.Error, EOFError):
            pass

    try:
        import av
    except ImportError as error:
        raise ValueError("이 음원 형식을 읽으려면 PyAV가 필요합니다. python -m pip install av") from error

    samples = array("h")
    with av.open(path) as source:
        stream = next(iter(source.streams.audio), None)
        if stream is None or stream.codec_context.channels not in (1, 2):
            raise ValueError("모노 또는 스테레오 음원을 선택해 주세요.")
        channels = stream.codec_context.channels
        resample = av.AudioResampler(format="s16", layout="mono" if channels == 1 else "stereo", rate=RATE)

        def append(frames):
            for frame in frames:
                if len(samples) + frame.samples > MAX_FRAMES:
                    raise ValueError("음원은 최대 10분까지 재생할 수 있습니다.")
                pcm = array("h", bytes(frame.planes[0])[:frame.samples * channels * FRAME_BYTES])
                if channels == 1:
                    samples.extend(pcm)
                else:
                    samples.extend(int((left + right) / 2) for left, right in zip(pcm[::2], pcm[1::2]))

        for frame in source.decode(stream):
            append(resample.resample(frame))
        append(resample.resample(None))
    return samples


class Clips:
    def __init__(self):
        self.cache = [None] * len(DEFAULT_NAMES)

    def get(self, index, path):
        key = ("", 0, 0)
        if path:
            info = Path(path).stat()
            key = (path, info.st_mtime_ns, info.st_size)
        cached = self.cache[index]
        if cached is not None and cached[0] == key:
            return cached[1]
        samples = decode_file(path) if path else default_tone(index)
        if not samples:
            raise ValueError("음원에 재생할 소리가 없습니다.")
        # Preserve the sharp attack of the built-in mechanical clicks.
        edge = min(88, len(samples) // 2) if path or index == 3 else 0
        for i in range(edge):
            samples[i] = int(samples[i] * i / edge)
            samples[-1 - i] = int(samples[-1 - i] * i / edge)
        self.cache[index] = (key, samples)
        return samples


class Mixer:
    def __init__(self, clips, volumes, remaining_frames=None):
        self.clips = clips
        self.volumes = volumes
        self.remaining = remaining_frames
        self.initial = remaining_frames
        self.voice = -1
        self.cursor = 0
        self.gain = 0.0

    def trigger(self, index):
        if self.clips[index] is not None and self.volumes[index] > 0 and index >= self.voice:
            self.voice = index
            self.cursor = 0
            self.gain = self.volumes[index] / 100

    def render(self, count):
        block = array("h", [0]) * count
        out = 0
        while out < count:
            length = count - out
            if self.remaining is not None and self.remaining >= 0:
                if self.remaining == 0:
                    self.voice = -1
                    self.trigger(3)
                elif self.remaining != self.initial and self.remaining % RATE == 0:
                    if self.remaining % (60 * RATE) == 0:
                        self.voice = -1
                        five = self.remaining % (300 * RATE) == 0
                        self.trigger(2 if five and self.clips[2] is not None and self.volumes[2] else 1)
                    else:
                        self.trigger(0)
                length = min(length, self.remaining % RATE or RATE)
            if self.voice >= 0:
                clip = self.clips[self.voice]
                part = clip[self.cursor:self.cursor + length]
                target = self.volumes[self.voice] / 100
                if self.gain == target:
                    scaled = array("h", (pcm16(sample * target) for sample in part))
                else:
                    scaled = array("h")
                    for sample in part:
                        self.gain += max(-1 / 220, min(1 / 220, target - self.gain))
                        scaled.append(pcm16(sample * self.gain))
                block[out:out + len(scaled)] = scaled
                self.cursor += len(part)
                if self.cursor == len(clip):
                    self.voice = -1
            if self.remaining is not None:
                self.remaining -= length
            out += length
        return block


class WaveOutput:
    """Keep three 20 ms buffers queued; report frames consumed, not frames rendered."""

    chunk_frames = RATE // 50

    def __init__(self, mixer):
        self.mixer = mixer
        self.handle = w.HANDLE()
        self.buffers = []
        self.thread = None
        self.stop_event = Event()
        self.error = None
        self.signal = kernel.CreateEventW(None, False, False, None)
        if not self.signal:
            raise c.WinError(c.get_last_error())
        format_ = WaveFormat(1, 1, RATE, RATE * FRAME_BYTES, FRAME_BYTES, 16, 0)
        try:
            checked(winmm.waveOutOpen(c.byref(self.handle), WAVE_MAPPER, c.byref(format_),
                                      self.signal, 0, CALLBACK_EVENT))
            for _ in range(3):
                raw = c.create_string_buffer(self.chunk_frames * FRAME_BYTES)
                header = WaveHeader(c.addressof(raw), len(raw))
                checked(winmm.waveOutPrepareHeader(self.handle, c.byref(header), c.sizeof(header)))
                self.buffers.append((raw, header))
            checked(winmm.waveOutPause(self.handle))
            for raw, header in self.buffers:
                self.queue(raw, header)
            checked(winmm.waveOutRestart(self.handle))
            self.thread = Thread(target=self.service, daemon=True)
            self.thread.start()
        except BaseException:
            self.close()
            raise

    def queue(self, raw, header):
        raw[:] = self.mixer.render(self.chunk_frames).tobytes()
        checked(winmm.waveOutWrite(self.handle, c.byref(header), c.sizeof(header)))

    def service(self):
        try:
            while not self.stop_event.is_set():
                if kernel.WaitForSingleObject(self.signal, 50) == WAIT_FAILED:
                    raise c.WinError(c.get_last_error())
                if self.stop_event.is_set():
                    break
                for raw, header in self.buffers:
                    if header.flags & WHDR_DONE:
                        self.queue(raw, header)
        except OSError as error:
            self.error = error

    def frames_played(self):
        if self.error is not None:
            raise self.error
        position = Position(TIME_SAMPLES)
        checked(winmm.waveOutGetPosition(self.handle, c.byref(position), c.sizeof(position)))
        if position.kind == TIME_BYTES:
            return position.value // FRAME_BYTES
        if position.kind == TIME_MS:
            return position.value * RATE // 1000
        if position.kind != TIME_SAMPLES:
            raise OSError("오디오 장치의 재생 시간을 확인할 수 없습니다.")
        return position.value

    def close(self):
        self.stop_event.set()
        if self.thread is not None and self.thread.is_alive():
            kernel.SetEvent(self.signal)
            self.thread.join()
        if self.handle:
            winmm.waveOutReset(self.handle)
            for _, header in self.buffers:
                winmm.waveOutUnprepareHeader(self.handle, c.byref(header), c.sizeof(header))
            winmm.waveOutClose(self.handle)
            self.handle = w.HANDLE()
        if self.signal:
            kernel.CloseHandle(self.signal)
            self.signal = None


class Ratchet:
    """Queue short pawl impacts for each notch, with a bounded tail on fast flicks."""

    def __init__(self):
        self.queue = deque(maxlen=6)
        self.playing = array("h")

    def press(self):
        self.queue.clear()
        self.queue.append(BUTTON)

    def turn(self, minute):
        self.queue.append(FIVE_MINUTES if minute % 5 == 0 else MINUTE)

    def render(self, count):
        block = array("h", [0]) * count
        offset = 0
        while offset < count:
            if not self.playing:
                try:
                    self.playing = self.queue.popleft()
                except IndexError:
                    break
            length = min(count - offset, len(self.playing))
            block[offset:offset + length] = self.playing[:length]
            self.playing = self.playing[length:]
            offset += length
        return block
