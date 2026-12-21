import ctypes as c
from ctypes import wintypes as w
from dataclasses import dataclass, replace
from math import atan2, ceil, hypot, tau
from pathlib import Path
from time import perf_counter
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import traceback

from PIL import ImageTk

from . import settings
from .dial import CASE, CENTER, DESIGN_SIZE, HANDLE_RADIUS, HUB, SIZE, Dial
from .audio import Clips, DEFAULT_NAMES, Mixer, RATE, Ratchet, WaveOutput
from .taskbar import APP_NAME, TaskbarTab, identify_process

ICON = Path(__file__).resolve().parents[1] / "assets" / "TTimer.ico"
HOVER = "#585854"
DIALOG = "#202123"
CARD = "#2d2e31"
BUTTON = "#3c3d41"
TEXT = "#f0f0eb"
YELLOW = "#ffda3d"
FONT = "Consolas"

GWL_STYLE, GWL_EXSTYLE = -16, -20
WS_SYSMENU, WS_MINIMIZEBOX = 0x80000, 0x20000
WS_EX_APPWINDOW, WS_EX_TOOLWINDOW, WS_EX_TOPMOST = 0x40000, 0x80, 0x08
HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER = 0x01, 0x02, 0x04
SWP_NOACTIVATE, SWP_FRAMECHANGED, SWP_SHOWWINDOW = 0x10, 0x20, 0x40
SW_HIDE = 0

user = c.WinDLL("user32")
gdi = c.WinDLL("gdi32")
user.GetAncestor.argtypes = [w.HWND, w.UINT]
user.GetAncestor.restype = w.HWND
user.GetWindowRect.argtypes = [w.HWND, c.POINTER(w.RECT)]
user.MoveWindow.argtypes = [w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.BOOL]
user.SetWindowRgn.argtypes = [w.HWND, w.HRGN, w.BOOL]
user.GetDpiForWindow.argtypes = [w.HWND]
user.GetDpiForWindow.restype = w.UINT
user.GetWindowLongW.argtypes = [w.HWND, c.c_int]
user.GetWindowLongW.restype = w.LONG
user.SetWindowLongW.argtypes = [w.HWND, c.c_int, w.LONG]
user.ShowWindow.argtypes = [w.HWND, c.c_int]
user.SetWindowPos.argtypes = [w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT]
user.SetForegroundWindow.argtypes = [w.HWND]
gdi.CreateRoundRectRgn.argtypes = [c.c_int] * 6
gdi.CreateRoundRectRgn.restype = w.HRGN
gdi.DeleteObject.argtypes = [w.HGDIOBJ]
user.MonitorFromRect.argtypes = [c.POINTER(w.RECT), w.DWORD]
user.MonitorFromRect.restype = w.HANDLE


class MonitorInfo(c.Structure):
    _fields_ = [
        ("size", w.DWORD), ("monitor", w.RECT), ("work", w.RECT), ("flags", w.DWORD),
    ]


user.GetMonitorInfoW.argtypes = [w.HANDLE, c.POINTER(MonitorInfo)]


def work_area(x, y, width=1, height=1):
    bounds = w.RECT(x, y, x + width, y + height)
    monitor = user.MonitorFromRect(c.byref(bounds), 2)
    info = MonitorInfo(c.sizeof(MonitorInfo))
    if not user.GetMonitorInfoW(monitor, c.byref(info)):
        raise OSError("화면 위치를 확인할 수 없습니다.")
    return info.work


def show_on_taskbar(hwnd):
    extended = user.GetWindowLongW(hwnd, GWL_EXSTYLE)
    style = user.GetWindowLongW(hwnd, GWL_STYLE)
    if extended & WS_EX_APPWINDOW and not extended & WS_EX_TOOLWINDOW and style & WS_MINIMIZEBOX:
        return
    # Windows detects the new taskbar style when the borderless window is shown again.
    user.ShowWindow(hwnd, SW_HIDE)
    user.SetWindowLongW(hwnd, GWL_EXSTYLE, (extended | WS_EX_APPWINDOW) & ~WS_EX_TOOLWINDOW)
    user.SetWindowLongW(hwnd, GWL_STYLE, style | WS_SYSMENU | WS_MINIMIZEBOX)
    user.SetWindowPos(hwnd, None, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER
                      | SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_SHOWWINDOW)


def keep_above(hwnd, pinned):
    current = bool(user.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST)
    if current != pinned:
        user.SetWindowPos(hwnd, HWND_TOPMOST if pinned else HWND_NOTOPMOST, 0, 0, 0, 0,
                          SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)


def audio_message(error):
    if isinstance(error, ValueError):
        return str(error)
    return "음원을 열거나 재생하지 못했습니다. 파일과 Windows 출력 장치를 확인해 주세요."


class TimerWindow:
    def __init__(self, root):
        self.root = root
        self.channels = settings.load_sounds()
        self.clips = Clips()
        self.device = None
        self.dialog = None
        self.slider_images = None
        self.started = None
        self.base = 45 * 60
        self.tail_until = None
        self.clicks = Ratchet()
        self.click_device = self.click_timeout = None
        self.turning = self.hub_pressed = False
        self.drag = self.last_drawing = self.draw_id = self.ui_timer = None
        root.title(APP_NAME)
        root.iconbitmap(default=str(ICON))
        root.overrideredirect(True)
        root.resizable(False, False)
        root.configure(bg=CASE)
        area = work_area(0, 0)
        self.x, self.y, self.zoom, pinned = settings.load_window((area.right - SIZE - 24, area.top + 40))
        self.pinned = tk.BooleanVar(root, pinned)
        self.size_value = tk.IntVar(root, round(self.zoom * 100))
        root.attributes("-topmost", pinned)
        self.bar = tk.Canvas(root, highlightthickness=0, borderwidth=0, background=CASE)
        self.face_id = self.bar.create_image(0, 0, anchor="nw")
        self.bar.pack(fill="both", expand=True)
        self.resize()
        self.taskbar = TaskbarTab(self.hwnd, ICON)
        show_on_taskbar(self.hwnd)
        self.taskbar.register()
        self.build_menu()
        self.bar.bind("<ButtonPress-1>", self.press)
        self.bar.bind("<ButtonRelease-1>", self.release)
        self.bar.bind("<Motion>", self.move)
        self.bar.bind("<Button-3>", self.show_menu)
        root.bind("<space>", lambda _: self.toggle())
        root.bind("<Key-r>", lambda _: self.reset())
        root.bind("<Key-R>", lambda _: self.reset())
        root.bind("<Escape>", lambda _: self.close())
        root.bind("<FocusIn>", self.redirect_focus)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.tick()

    def build_menu(self):
        self.menu = tk.Menu(self.root, tearoff=False, font=(FONT, 10))
        self.menu.add_command(label="시작 / 일시정지", accelerator="Space", command=self.toggle)
        self.menu.add_command(label="초기화", accelerator="R", command=self.reset)
        self.menu.add_separator()
        self.menu.add_checkbutton(label="항상 위에 표시", variable=self.pinned, command=self.pin)
        size_menu = tk.Menu(self.menu, tearoff=False, font=(FONT, 10))
        for size in (100, 125, 150, 200):
            size_menu.add_radiobutton(label=f"{size}%", variable=self.size_value, value=size, command=self.change_size)
        self.menu.add_cascade(label="크기", menu=size_menu)
        self.menu.add_command(label="소리 설정…", command=self.edit_sounds)
        self.sound_menu = self.menu.index("end")
        self.menu.add_separator()
        self.menu.add_command(label="종료", accelerator="Esc", command=self.close)

    def show_menu(self, event):
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    def resize(self):
        self.width = self.height = round(SIZE * self.zoom)
        self.dial = Dial(self.width)
        self.drag_dial = Dial(self.width, scale=2)
        self.root.geometry(f"{self.width}x{self.height}")
        self.root.update_idletasks()
        self.hwnd = user.GetAncestor(self.root.winfo_id(), 2)
        self.position(self.x, self.y, clamp=True)
        keep_above(self.hwnd, self.pinned.get())
        diameter = round(108 * self.width / DESIGN_SIZE)
        region = gdi.CreateRoundRectRgn(0, 0, self.width, self.height, diameter, diameter)
        if region and not user.SetWindowRgn(self.hwnd, region, True):
            gdi.DeleteObject(region)
        self.last_drawing = None
        self.draw()

    def position(self, x, y, clamp=False):
        if clamp:
            area = work_area(x, y, self.width, self.height)
            x = max(area.left, min(x, area.right - self.width))
            y = max(area.top, min(y, area.bottom - self.height))
        self.x, self.y = x, y
        user.MoveWindow(self.hwnd, x, y, self.width, self.height, True)

    def save_position(self):
        try:
            settings.save_window(self.x, self.y, self.zoom, self.pinned.get())
        except OSError:
            pass

    def pin(self):
        pinned = self.pinned.get()
        self.root.attributes("-topmost", pinned)
        keep_above(self.hwnd, pinned)
        self.save_position()

    def redirect_focus(self, event):
        if event.widget is self.root and self.dialog is not None and self.dialog.window.winfo_exists():
            self.dialog.reveal()

    def change_size(self):
        self.zoom = self.size_value.get() / 100
        self.resize()
        self.save_position()

    def dial_position(self, event):
        dx = event.x * DESIGN_SIZE / self.width - CENTER
        dy = event.y * DESIGN_SIZE / self.height - CENTER
        angle = atan2(-dx, -dy) % tau
        return hypot(dx, dy), angle * 60 / tau

    def press(self, event):
        if self.dialog is not None:
            self.dialog.reveal()
            return
        self.root.focus_force()
        radius, minute = self.dial_position(event)
        if radius > HANDLE_RADIUS:
            self.drag = event.x_root, event.y_root, self.x, self.y
            return
        if radius <= HUB:
            self.hub_pressed = True
        else:
            self.begin_turn(minute)

    def begin_turn(self, minute):
        current = self.remaining()
        self.reset()
        self.turning = True
        self.previous_angle = minute
        # Keep a full turn distinct from zero at the twelve o'clock seam.
        if minute > 59.5 and current < 30:
            minute -= 60
        elif minute < 0.5 and current > 3570:
            minute += 60
        self.angle = minute
        value = max(0, min(60, round(minute)))
        if value != round(current / 60):
            self.clicks.turn(value)
            self.play_clicks()
        self.base = value * 60

    def play_clicks(self):
        try:
            if self.click_device is None:
                self.click_device = WaveOutput(self.clicks)
            if self.click_timeout is not None:
                self.root.after_cancel(self.click_timeout)
            self.click_timeout = self.root.after(350, self.stop_clicks)
        except OSError:
            self.stop_clicks()

    def stop_clicks(self):
        self.click_timeout = None
        if self.click_device is not None:
            self.click_device.close()
            self.click_device = None
        self.clicks = Ratchet()

    def move(self, event):
        if self.drag is not None:
            pointer_x, pointer_y, window_x, window_y = self.drag
            self.position(window_x + event.x_root - pointer_x, window_y + event.y_root - pointer_y)
            return
        radius, minute = self.dial_position(event)
        cursor = "hand2" if self.turning or radius <= HANDLE_RADIUS else "fleur"
        self.bar.configure(cursor=cursor)
        if self.hub_pressed and radius > HUB:
            self.hub_pressed = False
            self.begin_turn(minute)
        elif self.turning and radius > HUB:
            delta = (minute - self.previous_angle + 30) % 60 - 30
            self.previous_angle = minute
            self.angle = max(0, min(60, self.angle + delta))
            value = round(self.angle)
            previous = self.base // 60
            if value != previous:
                step = 1 if value > previous else -1
                for mark in range(previous + step, value + step, step):
                    self.clicks.turn(mark)
                self.play_clicks()
                self.base = value * 60
                self.request_draw()

    def release(self, event):
        if self.drag is not None:
            self.drag = None
            self.position(self.x, self.y, clamp=True)
            self.save_position()
        elif self.turning:
            self.turning = False
            self.last_drawing = None
            self.request_draw()
        elif self.hub_pressed:
            self.hub_pressed = False
            if self.dial_position(event)[0] <= HUB:
                self.toggle()

    def remaining(self):
        if self.started is None:
            return self.base
        return max(0, self.base - (perf_counter() - self.started))

    def stop_output(self):
        if self.device is not None:
            self.device.close()
            self.device = None
        self.tail_until = None

    def start_output(self):
        self.stop_output()
        clips = [None] * len(self.channels)
        failed = False
        for index, channel in enumerate(self.channels):
            if channel.enabled and channel.volume:
                try:
                    clips[index] = self.clips.get(index, channel.path)
                except (OSError, ValueError):
                    failed = True
        self.finish_duration = len(clips[-1]) / RATE if clips[-1] is not None else 0
        remaining = self.remaining()
        if remaining > 0 and any(clip is not None for clip in clips):
            mixer = Mixer(clips, [channel.volume for channel in self.channels], max(1, round(remaining * RATE)))
            try:
                self.device = WaveOutput(mixer)
            except OSError:
                failed = True
        self.menu.entryconfigure(self.sound_menu, label="소리 설정… (음원 확인 필요)" if failed else "소리 설정…")

    def toggle(self):
        if self.turning or self.dialog is not None:
            return
        if self.started is not None:
            self.base = self.remaining()
            self.started = None
            self.stop_output()
        elif self.base > 0:
            self.start_output()
            self.started = perf_counter()
        else:
            self.stop_output()
            return
        self.clicks.press()
        self.play_clicks()
        self.draw()

    def reset(self):
        self.started = None
        self.base = 0
        self.turning = self.hub_pressed = False
        self.stop_output()
        self.request_draw()

    def edit_sounds(self):
        if self.dialog is not None:
            self.dialog.reveal()
            return
        self.dialog = SoundDialog(self)

    def end_dialog(self, channels):
        self.dialog = None
        if channels is not None:
            self.channels = channels
            if self.started is not None and self.remaining() > 0:
                self.start_output()

    def request_draw(self):
        if self.draw_id is None:
            self.draw_id = self.root.after_idle(self.draw_pending)

    def draw_pending(self):
        self.draw_id = None
        self.draw()

    def draw(self):
        state = ceil(self.remaining()), self.started is not None
        if state == self.last_drawing:
            return
        self.last_drawing = state
        dial = self.drag_dial if self.turning else self.dial
        self.photo = ImageTk.PhotoImage(dial.image(*state), master=self.root)
        self.bar.itemconfigure(self.face_id, image=self.photo)

    def tick(self):
        if self.pinned.get():
            keep_above(self.hwnd, True)
        if self.started is not None and self.remaining() <= 0:
            self.started = None
            self.base = 0
            if self.device is not None:
                self.tail_until = perf_counter() + self.finish_duration + 0.2
        if self.tail_until is not None and perf_counter() >= self.tail_until:
            self.stop_output()
        self.draw()
        self.ui_timer = self.root.after(30, self.tick)

    def close(self):
        if self.dialog is not None:
            self.dialog.close()
        for callback in (self.ui_timer, self.draw_id, self.click_timeout):
            if callback is not None:
                self.root.after_cancel(callback)
        self.stop_clicks()
        self.stop_output()
        self.save_position()
        self.taskbar.close()
        self.root.destroy()


@dataclass
class SoundRow:
    enabled: tk.BooleanVar
    volume_text: tk.StringVar
    file_label: tk.Label
    preview_button: tk.Button


class SoundDialog:
    SLIDER_WIDTH = 230
    SLIDER_HEIGHT = 26

    def __init__(self, owner):
        self.owner = owner
        self.channels = [replace(channel) for channel in owner.channels]
        self.device = self.playing = self.poll_id = None
        self.window = window = tk.Toplevel(owner.root)
        window.withdraw()
        window.title(f"소리 설정 · {APP_NAME}")
        window.iconbitmap(default=str(ICON))
        window.transient(owner.root)
        window.attributes("-topmost", owner.pinned.get())
        window.resizable(False, False)
        window.configure(bg=DIALOG)
        self.scale = max(1, user.GetDpiForWindow(owner.hwnd) / 96)
        self.font = (FONT, -self.px(13))
        self.rows: list[SoundRow] = []
        self.configure_controls()
        area = work_area(owner.x, owner.y, owner.width, owner.height)
        width, height = self.px(420), self.px(376)
        window.geometry(f"{width}x{height}")
        for index, name in enumerate(("매초", "매분", "5분", "종료")):
            self.add_row(index, name)
        self.place(self.button(window, "취소", self.close), 238, 338, 82, 26)
        self.place(self.button(window, "저장", self.save, YELLOW, DIALOG), 326, 338, 82, 26)
        window.bind("<Escape>", lambda _: self.close())
        window.bind("<Return>", lambda _: self.save())
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.deiconify()
        window.update_idletasks()
        self.hwnd = user.GetAncestor(window.winfo_id(), 2)
        outer = w.RECT()
        user.GetWindowRect(self.hwnd, c.byref(outer))
        outer_width, outer_height = outer.right - outer.left, outer.bottom - outer.top
        gap = self.px(8)
        x = max(area.left, min(owner.x + owner.width - outer_width, area.right - outer_width))
        y = owner.y + owner.height + gap
        if y + outer_height > area.bottom:
            y = max(area.top, owner.y - outer_height - gap)
        user.MoveWindow(self.hwnd, x, y, outer_width, outer_height, True)
        window.grab_set()
        self.reveal()

    def reveal(self):
        if self.window.state() != "normal":
            self.window.deiconify()
        keep_above(self.hwnd, self.owner.pinned.get())
        self.window.lift()
        user.SetForegroundWindow(self.hwnd)
        self.window.focus_force()

    def px(self, value):
        return round(value * self.scale)

    def place(self, widget, x, y, width, height):
        widget.place(x=self.px(x), y=self.px(y), width=self.px(width), height=self.px(height))

    def configure_controls(self):
        if self.owner.slider_images is not None:
            return
        style = ttk.Style(self.window)
        style.theme_use("clam")
        style.configure("TTimer.TCheckbutton", background=CARD, foreground=TEXT, font=self.font)
        style.map("TTimer.TCheckbutton", background=[("active", CARD)], foreground=[("active", TEXT)])
        style.configure("TTimer.Horizontal.TScale", background=CARD, troughcolor=CARD)
        rail = tk.PhotoImage(master=self.window, width=self.px(self.SLIDER_WIDTH),
                             height=self.px(self.SLIDER_HEIGHT))
        rail.put("#e4e4e1", to=(0, self.px(11), rail.width(), self.px(15)))
        marker_inset = rail.width() // 2 - self.px(2)
        rail.put("#e63838", to=(marker_inset, 0, rail.width() - marker_inset, self.px(15)))
        thumb = tk.PhotoImage(master=self.window, width=self.px(10), height=self.px(18))
        tip_start = self.px(12)
        thumb.put("#087cc5", to=(0, 0, thumb.width(), tip_start))
        for row in range(tip_start, thumb.height()):
            inset = (row - tip_start) * (thumb.width() // 2) // (thumb.height() - tip_start)
            thumb.put("#087cc5", to=(inset, row, thumb.width() - inset, row + 1))
        self.owner.slider_images = rail, thumb
        style.element_create("TTimer.Scale.trough", "image", rail, sticky="ew")
        style.element_create("TTimer.Scale.slider", "image", thumb)
        style.layout("TTimer.Horizontal.TScale", [
            ("TTimer.Scale.trough", {"sticky": "ew", "children": [("TTimer.Scale.slider", {"side": "left", "sticky": ""})]}),
        ])

    def button(self, owner, text, action, background=BUTTON, foreground=TEXT):
        return tk.Button(owner, text=text, command=action, font=self.font, bg=background, fg=foreground,
                         activebackground=HOVER if background == BUTTON else "#f5cf38",
                         activeforeground=foreground, borderwidth=0, highlightthickness=0, cursor="hand2")

    def add_row(self, index, name):
        channel = self.channels[index]
        card = tk.Frame(self.window, bg=CARD)
        self.place(card, 12, 12 + index * 80, 396, 72)
        enabled = tk.BooleanVar(card, channel.enabled)
        volume_text = tk.StringVar(card, f"{channel.volume}%")
        file_label = tk.Label(card, font=self.font, bg=CARD, fg=TEXT, anchor="w")
        self.place(ttk.Checkbutton(card, text=name, variable=enabled, style="TTimer.TCheckbutton"), 10, 7, 92, 26)
        slider = ttk.Scale(card, from_=0, to=settings.MAX_VOLUME, orient="horizontal", style="TTimer.Horizontal.TScale",
                           value=channel.volume, command=lambda value: self.change_volume(index, value))
        self.place(slider, 106, 7, self.SLIDER_WIDTH, self.SLIDER_HEIGHT)
        self.place(tk.Label(card, textvariable=volume_text, font=self.font, bg=CARD, fg=TEXT, anchor="e"),
                   340, 7, 46, 26)
        self.place(file_label, 10, 39, 112, 26)
        self.place(self.button(card, "파일 선택", lambda: self.choose(index, name)), 128, 39, 82, 26)
        self.place(self.button(card, "기본", lambda: self.set_file(index, "")), 216, 39, 82, 26)
        preview_button = self.button(card, "▶", lambda: self.preview(index))
        self.place(preview_button, 304, 39, 82, 26)
        self.rows.append(SoundRow(enabled, volume_text, file_label, preview_button))
        self.update_file(index)

    def update_file(self, index):
        name = Path(self.channels[index].path).name or DEFAULT_NAMES[index]
        self.rows[index].file_label.configure(text=name if len(name) <= 14 else f"{name[:7]}…{name[-6:]}", fg=TEXT)

    def choose(self, index, name):
        path = filedialog.askopenfilename(parent=self.window, title=f"{name} 알림 음원 선택",
                                          filetypes=[("오디오 파일", "*.wav *.mp3 *.wma"), ("모든 파일", "*.*")])
        if path:
            self.set_file(index, path)

    def set_file(self, index, path):
        if index == self.playing:
            self.stop_preview()
        self.channels[index].path = path
        self.update_file(index)

    def change_volume(self, index, value):
        value = round(float(value))
        self.channels[index].volume = value
        if index < len(self.rows):
            self.rows[index].volume_text.set(f"{value}%")
        if self.device is not None:
            self.device.mixer.volumes[index] = value

    def preview(self, index):
        stop = self.playing == index
        self.stop_preview()
        if stop:
            return
        channel = self.channels[index]
        self.update_file(index)
        try:
            clip = self.owner.clips.get(index, channel.path)
            if not channel.volume:
                return
            clips = [None] * len(self.channels)
            clips[index] = clip
            mixer = Mixer(clips, [channel.volume for channel in self.channels])
            mixer.trigger(index)
            self.device = WaveOutput(mixer)
            self.playing = index
            self.rows[index].preview_button.configure(text="■")
            self.poll_id = self.window.after(20, self.poll, len(clip))
        except (OSError, ValueError) as error:
            self.rows[index].file_label.configure(fg="#ffb582")
            messagebox.showinfo("음원 확인", audio_message(error), parent=self.window)

    def poll(self, length):
        self.poll_id = None
        try:
            if self.device.frames_played() < length:
                self.poll_id = self.window.after(20, self.poll, length)
                return
        except OSError as error:
            messagebox.showinfo("음원 확인", audio_message(error), parent=self.window)
        self.stop_preview()

    def stop_preview(self):
        if self.poll_id is not None:
            self.window.after_cancel(self.poll_id)
            self.poll_id = None
        if self.device is not None:
            self.device.close()
            self.device = None
        if self.playing is not None:
            self.rows[self.playing].preview_button.configure(text="▶")
            self.playing = None

    def save(self):
        for index, channel in enumerate(self.channels):
            channel.enabled = self.rows[index].enabled.get()
            if channel.enabled and channel.path and not Path(channel.path).is_file():
                messagebox.showinfo("음원 확인", "켜진 알림의 음원 파일이 없습니다.", parent=self.window)
                return
        try:
            settings.save_sounds(self.channels)
        except OSError:
            messagebox.showerror("저장 실패", "설정을 저장하지 못했습니다. 폴더 접근 권한을 확인해 주세요.", parent=self.window)
            return
        self.close(self.channels)

    def close(self, channels=None):
        self.stop_preview()
        self.window.destroy()
        self.owner.end_dialog(channels)


def main():
    user.SetProcessDPIAware()
    identify_process()
    try:
        root = tk.Tk()
        TimerWindow(root)
        root.mainloop()
    except Exception:
        try:
            settings.DATA.mkdir(parents=True, exist_ok=True)
            (settings.DATA / "error.log").write_text(traceback.format_exc(), encoding="utf-8")
        except OSError:
            pass
        user.MessageBoxW(None, f"{APP_NAME}를 열지 못했습니다. {settings.DATA.name} 폴더의 error.log를 확인해 주세요.",
                         APP_NAME, 0x10)
