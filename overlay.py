import math
import queue
import tkinter as tk
import logging

logger = logging.getLogger(__name__)

# Wellen-Overlay Dimensionen
W = 120
H = 34
BAR_COUNT = 14
BAR_WIDTH = 3
BAR_GAP = 2
BAR_MIN = 2
BAR_MAX = 12
POLL_MS = 50
ANIM_MS = 45

# Fallback-Popup
POPUP_W = 320
POPUP_H = 90
POPUP_DURATION_MS = 5000
POPUP_TICK_MS = 50

# Farben
BG = "#111111"
BAR_COLORS = ["#00d4ff", "#0099ff", "#00aaff", "#33ccff", "#0077ff"]
PROC_COLOR = "#888888"
POPUP_BG = "#1e1e1e"
POPUP_TEXT = "#ffffff"
POPUP_BAR_BG = "#333333"
POPUP_BAR_FG = "#00aaff"


class OverlayWindow:
    def __init__(self, q: queue.Queue) -> None:
        self.q = q
        self.state = "hidden"
        self._anim_id = None
        self._tick = 0
        self._popup_win = None
        self._popup_after_id = None
        self._popup_elapsed = 0

        self.root = tk.Tk()
        self.root.overrideredirect(True)
        self.root.wm_attributes("-topmost", True)
        self.root.wm_attributes("-alpha", 0.0)
        self.root.configure(bg="#010101")
        self.root.resizable(False, False)
        self.root.geometry(f"{W}x{H}")
        self.root.wm_attributes("-transparentcolor", "#010101")

        self.canvas = tk.Canvas(
            self.root, width=W, height=H,
            bg="#010101", highlightthickness=0
        )
        self.canvas.pack()

        self._pill = self.canvas.create_oval(0, 0, W, H, fill=BG, outline="")

        total = BAR_COUNT * BAR_WIDTH + (BAR_COUNT - 1) * BAR_GAP
        start_x = (W - total) // 2
        self._bars = []
        for i in range(BAR_COUNT):
            x = start_x + i * (BAR_WIDTH + BAR_GAP)
            cy = H // 2
            bar_id = self.canvas.create_rectangle(
                x, cy - BAR_MIN, x + BAR_WIDTH, cy + BAR_MIN,
                fill=BAR_COLORS[i % len(BAR_COLORS)], outline="", width=0
            )
            self._bars.append((bar_id, x))

        self._position_wave()

    def _position_wave(self) -> None:
        self.root.update_idletasks()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = (sw - W) // 2
        y = sh - H - 60
        self.root.geometry(f"{W}x{H}+{x}+{y}")

    def _bar_height(self, i: float) -> int:
        if self.state == "recording":
            wave = math.sin(self._tick * 0.15 + i * 0.55) * 0.5 + 0.5
            noise = math.sin(self._tick * 0.3 + i * 1.1) * 0.3
            val = max(0.0, min(1.0, wave + noise))
            return int(BAR_MIN + val * (BAR_MAX - BAR_MIN))
        elif self.state == "processing":
            wave = math.sin(self._tick * 0.08 + i * 0.4) * 0.4 + 0.5
            return int(BAR_MIN + wave * (BAR_MAX - BAR_MIN) * 0.45)
        return BAR_MIN

    def _animate(self) -> None:
        self._tick += 1
        cy = H // 2
        for idx, (bar_id, x) in enumerate(self._bars):
            h = self._bar_height(idx)
            color = BAR_COLORS[idx % len(BAR_COLORS)] if self.state == "recording" else PROC_COLOR
            self.canvas.coords(bar_id, x, cy - h, x + BAR_WIDTH, cy + h)
            self.canvas.itemconfig(bar_id, fill=color)
        if self.state in ("recording", "processing"):
            self._anim_id = self.root.after(ANIM_MS, self._animate)

    def _start_anim(self) -> None:
        if self._anim_id:
            self.root.after_cancel(self._anim_id)
        self._tick = 0
        self._animate()

    def _stop_anim(self) -> None:
        if self._anim_id:
            self.root.after_cancel(self._anim_id)
            self._anim_id = None
        cy = H // 2
        for bar_id, x in self._bars:
            self.canvas.coords(bar_id, x, cy - BAR_MIN, x + BAR_WIDTH, cy + BAR_MIN)

    def _show_wave(self) -> None:
        self._position_wave()
        self.root.deiconify()
        self.root.wm_attributes("-alpha", 0.92)

    def _hide_wave(self) -> None:
        self.root.wm_attributes("-alpha", 0.0)
        self.root.withdraw()
        self._stop_anim()

    # ── Fallback-Popup ──────────────────────────────────────────────────────

    def _show_popup(self, text: str) -> None:
        if self._popup_win is not None:
            self._close_popup()

        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        # Unten rechts
        px = sw - POPUP_W - 20
        py = sh - POPUP_H - 70

        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.wm_attributes("-topmost", True)
        win.wm_attributes("-alpha", 0.95)
        win.configure(bg=POPUP_BG)
        win.geometry(f"{POPUP_W}x{POPUP_H}+{px}+{py}")
        self._popup_win = win
        self._popup_text = text

        # Text
        display = text if len(text) <= 55 else text[:52] + "..."
        tk.Label(
            win, text=display, fg=POPUP_TEXT, bg=POPUP_BG,
            font=("Segoe UI", 9), wraplength=POPUP_W - 90,
            justify="left", anchor="w"
        ).place(x=10, y=12, width=POPUP_W - 90)

        # Kopieren-Button
        btn = tk.Button(
            win, text="📋 Kopieren",
            fg="#ffffff", bg="#0077ff",
            font=("Segoe UI", 8, "bold"),
            relief="flat", cursor="hand2",
            command=self._copy_and_close,
            padx=6, pady=3,
        )
        btn.place(x=POPUP_W - 80, y=8, width=72, height=28)

        # Countdown-Balken
        tk.Frame(win, bg=POPUP_BAR_BG, height=4).place(
            x=0, y=POPUP_H - 4, width=POPUP_W
        )
        self._progress_bar = tk.Frame(win, bg=POPUP_BAR_FG, height=4)
        self._progress_bar.place(x=0, y=POPUP_H - 4, width=POPUP_W)

        self._popup_elapsed = 0
        self._popup_tick()

    def _popup_tick(self) -> None:
        if self._popup_win is None:
            return
        self._popup_elapsed += POPUP_TICK_MS
        remaining = max(0, POPUP_DURATION_MS - self._popup_elapsed)
        width = int(POPUP_W * remaining / POPUP_DURATION_MS)
        try:
            self._progress_bar.place(x=0, y=POPUP_H - 4, width=width)
        except Exception:
            pass
        if remaining <= 0:
            self._close_popup()
        else:
            self._popup_after_id = self.root.after(POPUP_TICK_MS, self._popup_tick)

    def _copy_and_close(self) -> None:
        try:
            import pyperclip
            import pyautogui
            pyperclip.copy(self._popup_text)
            self._close_popup()
            import time; time.sleep(0.05)
            pyautogui.hotkey("ctrl", "v")
        except Exception:
            pass

    def _close_popup(self) -> None:
        if self._popup_after_id:
            self.root.after_cancel(self._popup_after_id)
            self._popup_after_id = None
        if self._popup_win:
            try:
                self._popup_win.destroy()
            except Exception:
                pass
            self._popup_win = None

    # ── State-Machine ────────────────────────────────────────────────────────

    def _apply_state(self, msg: dict) -> None:
        state = msg.get("state", "hidden")
        self.state = state
        if state == "recording":
            self._close_popup()
            self._show_wave()
            self._start_anim()
        elif state == "processing":
            self._start_anim()
        elif state == "result":
            self._hide_wave()
            self._show_popup(msg.get("text", ""))
        elif state in ("done", "hidden"):
            self._hide_wave()
            self._close_popup()

    def _poll_queue(self) -> None:
        try:
            while True:
                msg = self.q.get_nowait()
                self._apply_state(msg)
        except queue.Empty:
            pass
        finally:
            self.root.after(POLL_MS, self._poll_queue)

    def run(self) -> None:
        self.root.after(POLL_MS, self._poll_queue)
        self.root.mainloop()


def overlay_thread_target(q: queue.Queue) -> None:
    try:
        window = OverlayWindow(q)
        window.run()
    except Exception:
        logger.exception("Overlay thread crashed")
