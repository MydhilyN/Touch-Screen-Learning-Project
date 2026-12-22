import tkinter as tk
from tkinter import filedialog, ttk, messagebox
from PIL import Image, ImageTk, ImageDraw
import cv2
import numpy as np
import pyttsx3
import os
import threading
import traceback

try:
    import pygame
    pygame.mixer.init()
    print("[audio] pygame OK")
except Exception as _err:
    print("[audio] pygame NOT available:", _err)
    print("[audio] fix: run   pip install pygame   inside your .venv")
    pygame = None

try:
    import winsound
except ImportError:
    winsound = None

try:
    import pythoncom          # needed for speech inside a thread on Windows
except ImportError:
    pythoncom = None

# ---------------- INITIAL SETTINGS ----------------

root = tk.Tk()
root.title("Draw and Match")
root.state("zoomed")
root.minsize(1000, 700)
root.configure(bg="#F1F7FF")

CANVAS_SIZE = 512
current_color = "black"
COLORS = [
    # (name,    colour code, text colour on the button)
    ("black",  "#000000", "white"),
    ("red",    "#E02020", "white"),
    ("orange", "#FF8C00", "black"),
    ("yellow", "#FFD60A", "black"),
    ("green",  "#1E9E3A", "white"),
    ("blue",   "#1E5BFF", "white"),
    ("violet", "#8A2BE2", "white"),
    ("pink",   "#FF69B4", "black"),
    ("brown",  "#8B4513", "white"),
]
COLOR_HEX = {name: code for name, code, _ in COLORS}
pictures = []
current_image = None
reference_photo = None
last_x = None
last_y = None

# ---- eraser / brush settings ----
eraser_on = False
PEN_WIDTH = 10          # normal pen thickness on screen
ERASER_WIDTH = 40       # eraser thickness on screen

difficulty = tk.StringVar(value="Beginner")

drawing_image = Image.new("RGB", (CANVAS_SIZE, CANVAS_SIZE), "white")
pen = ImageDraw.Draw(drawing_image)


# ---------------- AUDIO (plays on EVERY click) ----------------

speech_lock = threading.Lock()


def speak(message):
    def worker():
        with speech_lock:
            try:
                if pythoncom:
                    pythoncom.CoInitialize()
                eng = pyttsx3.init()
                eng.setProperty("rate", 160)
                eng.say(message)
                eng.runAndWait()
                eng.stop()
                del eng
            except Exception:
                if winsound:
                    try:
                        winsound.MessageBeep()
                    except Exception:
                        pass

    threading.Thread(target=worker, daemon=True).start()

# The "sounds" folder is looked for next to this script AND in the folder
# you started the program from, so it works wherever the script is saved.
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
SOUND_DIRS = [os.path.join(SCRIPT_DIR, "sounds"),
              os.path.join(os.getcwd(), "sounds")]
SOUND_DIR = SOUND_DIRS[0]
print("[audio] looking for sounds in:", SOUND_DIRS)


def find_sound(name):
    """Returns the full path of sounds/<name>.wav or .mp3 (any upper/lower case), else None."""
    for folder in SOUND_DIRS:
        if not os.path.isdir(folder):
            continue
        files = {f.lower(): f for f in os.listdir(folder)}
        for ext in (".wav", ".mp3"):
            key = (name + ext).lower()
            if key in files:
                return os.path.join(folder, files[key])
    return None


def play_sound(name, fallback_text=None):
    """Plays sounds/<name>.wav or .mp3. Uses the computer voice if the file is missing."""
    path = find_sound(name)
    if path:
        print(f"[audio] playing {path}")
        if pygame:
            try:
                pygame.mixer.music.load(path)
                pygame.mixer.music.play()
                return
            except Exception as err:
                print("[audio] pygame could not play it:", err)
        # No pygame (or it failed): Windows can play .wav files by itself
        if winsound and path.lower().endswith(".wav"):
            try:
                winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
                return
            except Exception as err:
                print("[audio] winsound could not play it:", err)
    else:
        print(f"[audio] no file for '{name}' -> using computer voice")
    if fallback_text:
        speak(fallback_text)

# ---------------- UPLOAD AND SELECT PICTURES ----------------

def upload_images():
    global pictures

    try:
        root.attributes("-topmost", True)
        root.update_idletasks()

        files = filedialog.askopenfilenames(
            parent=root,
            title="Choose Pictures",
            filetypes=[
                ("Image Files", "*.png *.jpg *.jpeg *.webp *.bmp"),
                ("All Files", "*.*")
            ]
        )

        root.attributes("-topmost", False)

        if not files:
            return

        for file in files:
            if file not in pictures:
                pictures.append(file)

        picture_box["values"] = [os.path.basename(p) for p in pictures]

        if pictures:
            picture_box.current(len(pictures) - 1)
            show_picture()

    except Exception as error:
        try:
            root.attributes("-topmost", False)
        except Exception:
            pass
        messagebox.showerror("Upload Error", str(error), parent=root)


def show_picture(event=None):
    global current_image, reference_photo

    index = picture_box.current()
    if index < 0 or index >= len(pictures):
        return

    current_image = pictures[index]

    try:
        img = Image.open(current_image).convert("RGB")
        img.thumbnail((420, 420))
        reference_photo = ImageTk.PhotoImage(img)
        reference_label.config(image=reference_photo, text="")
        clear_canvas()
    except Exception as error:
        messagebox.showerror("Image Error", str(error), parent=root)


# ---------------- DRAWING TOOLS ----------------

def select_color(name):
    global current_color, eraser_on
    eraser_on = False
    current_color = COLOR_HEX[name]
    canvas.config(cursor="pencil")
    color_status.config(text=f"Selected color: {name.title()}")
    play_sound(name, name.title())      # plays sounds/<name>.wav


def select_eraser():
    global current_color, eraser_on
    eraser_on = True
    current_color = "white"
    canvas.config(cursor="circle")
    color_status.config(text="Eraser selected")
    play_sound("eraser", "Eraser")      # plays sounds/eraser.wav, or the computer voice


def _scale():
    # ONE scale for both axes, so circles stay circles
    return CANVAS_SIZE / max(canvas.winfo_width(), canvas.winfo_height(), 1)


def _brush_width():
    return ERASER_WIDTH if eraser_on else PEN_WIDTH


def _pen_width():
    return max(4, int(round(_brush_width() * _scale())))


def _to_image_coords(x, y):
    s = _scale()
    return x * s, y * s


def start_draw(event):
    global last_x, last_y
    last_x, last_y = event.x, event.y

    # Draw a dot so a simple click is also recorded
    r_canvas = _brush_width() / 2
    canvas.create_oval(
        event.x - r_canvas, event.y - r_canvas,
        event.x + r_canvas, event.y + r_canvas,
        fill=current_color, outline=current_color
    )
    ix, iy = _to_image_coords(event.x, event.y)
    r = _pen_width() / 2
    pen.ellipse((ix - r, iy - r, ix + r, iy + r), fill=current_color)


def draw(event):
    global last_x, last_y

    if last_x is not None:
        canvas.create_line(
            last_x, last_y, event.x, event.y,
            fill=current_color,
            width=_brush_width(),
            capstyle=tk.ROUND,
            joinstyle=tk.ROUND,
            smooth=True
        )

        x1, y1 = _to_image_coords(last_x, last_y)
        x2, y2 = _to_image_coords(event.x, event.y)
        w = _pen_width()
        r = w / 2

        pen.line((x1, y1, x2, y2), fill=current_color, width=w)
        pen.ellipse((x2 - r, y2 - r, x2 + r, y2 + r), fill=current_color)

    last_x, last_y = event.x, event.y


def stop_draw(event):
    global last_x, last_y
    last_x = None
    last_y = None


def clear_canvas():
    global drawing_image, pen, last_x, last_y

    canvas.delete("all")
    drawing_image = Image.new("RGB", (CANVAS_SIZE, CANVAS_SIZE), "white")
    pen = ImageDraw.Draw(drawing_image)
    last_x = None
    last_y = None

    feedback.config(
        text="Choose a picture and start drawing!",
        fg="#174A85"
    )


# =====================================================================
#   GENERAL PICTURE RECOGNITION
#   Beginner     : same overall shape
#   Intermediate : shape + the 2 biggest colours of the picture
#   Advanced     : shape + the 3 biggest colours of the picture.
#                  STRICT: every one of the 3 colours must be drawn in
#                  that exact colour, otherwise "Try again".
# =====================================================================

REF_CACHE = {}

# ---- TUNE THESE (the console prints the real scores) ----
MAX_COLORS_ADVANCED = 3   # Advanced checks exactly this many main colours

ADVANCED_MIN_SHARE = 0.005  # Advanced: a colour only needs 0.5% of the picture to be detected

# Advanced: shades in one family count as ONE main colour
COLOR_FAMILY = {
    "red": "red", "pink": "red", "orange": "red",
    "green": "green", "yellow": "green",
    "blue": "blue", "violet": "blue",
    "brown": "brown",
}

LEVEL_RULES = {
    "Beginner":     {"iou": 0.40, "n_colors": 0, "layout": False, "strict": False, "min_share": 0.04},
    "Intermediate": {"iou": 0.45, "n_colors": 2, "layout": False, "strict": False, "min_share": 0.04},
    "Advanced":     {"iou": 0.50, "n_colors": MAX_COLORS_ADVANCED, "layout": False, "strict": True, "min_share": ADVANCED_MIN_SHARE},
}
ASPECT_MIN, ASPECT_MAX = 0.50, 2.00   # drawn width/height vs picture width/height
MIN_BODY_SIZE = 40                    # drawing must be at least this big (px of 512)
MIN_COLOR_SHARE = 0.04                # colour must cover 4% of the picture to be "required"
MIN_COLOR_PIXELS = 30                 # pixels of that colour needed in the drawing
MAX_CENTROID_DIST = 0.40              # how far (0-1) a colour may be from its place

NEIGHBORS = {
    "red":    ["pink", "orange", "brown"],
    "orange": ["red", "yellow", "brown"],
    "yellow": ["orange", "green"],
    "green":  ["yellow", "blue"],
    "blue":   ["violet", "green"],
    "violet": ["blue", "pink"],
    "pink":   ["red", "violet"],
    "brown":  ["orange", "red"],
}


def border_background(rgb):
    """If the picture has a plain-coloured border, return that colour (else None)."""
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]]).astype(int)
    med = np.median(border, axis=0)
    spread = np.abs(border - med).mean()
    return med if spread < 15 else None


def reference_mask(rgb, alpha):
    """Object = 255, background = 0 for the uploaded picture."""
    if alpha is not None:
        return (alpha > 20).astype(np.uint8) * 255

    bg = border_background(rgb)
    if bg is not None:
        diff = np.abs(rgb.astype(int) - bg).sum(axis=2)
        mask = (diff > 50).astype(np.uint8) * 255
        return cv2.medianBlur(mask, 5)

    # Busy background -> GrabCut cuts the object out
    h, w = rgb.shape[:2]
    try:
        gc = np.zeros((h, w), np.uint8)
        rect = (int(w * 0.05), int(h * 0.05), int(w * 0.9), int(h * 0.9))
        bgd = np.zeros((1, 65), np.float64)
        fgd = np.zeros((1, 65), np.float64)
        cv2.grabCut(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), gc, rect, bgd, fgd,
                    5, cv2.GC_INIT_WITH_RECT)
        mask = np.where((gc == cv2.GC_FGD) | (gc == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
        if 0.03 < mask.mean() / 255 < 0.90:
            return mask
    except Exception:
        pass

    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    return (((hsv[:, :, 1] > 40) | (hsv[:, :, 2] < 200))).astype(np.uint8) * 255


def drawing_mask(rgb):
    """Anything that is not (nearly) white is ink."""
    return (rgb.min(axis=2) < 215).astype(np.uint8) * 255


def build_filled(mask, close_frac):
    """Closes gaps in outlines and fills the main body. Ignores tiny specks."""
    h, w = mask.shape
    k = max(5, int(min(h, w) * close_frac)) | 1          # odd size
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    closed = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    cnts, _ = cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not cnts:
        return None
    biggest = max(cv2.contourArea(c) for c in cnts)
    if biggest < 0.002 * mask.size:
        return None
    keep = [c for c in cnts if cv2.contourArea(c) >= 0.08 * biggest]
    filled = np.zeros_like(mask)
    cv2.drawContours(filled, keep, -1, 255, thickness=cv2.FILLED)
    return filled


def color_groups(hsv, mask):
    """Splits the picture into colour groups. Black / white / grey are ignored."""
    h = hsv[:, :, 0].astype(int)
    s = hsv[:, :, 1].astype(int)
    v = hsv[:, :, 2].astype(int)
    chroma = (mask > 0) & (s > 50) & (v > 50)
    brown = chroma & (h >= 5) & (h <= 22) & (v < 175)
    return {
        "red":    chroma & ~brown & ((h <= 6) | (h >= 172)),
        "orange": chroma & ~brown & (h > 6) & (h <= 19),
        "yellow": chroma & (h > 19) & (h <= 38),
        "green":  chroma & (h > 38) & (h <= 85),
        "blue":   chroma & (h > 85) & (h <= 125),
        "violet": chroma & (h > 125) & (h <= 148),
        "pink":   chroma & (h > 148) & (h < 172),
        "brown":  brown,
    }


def analyze(rgb, mask, close_frac):
    filled = build_filled(mask, close_frac)
    if filled is None:
        return None

    ys, xs = np.where(filled > 0)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    bw, bh = int(x1 - x0 + 1), int(y1 - y0 + 1)

    shape = cv2.resize(filled[y0:y1 + 1, x0:x1 + 1], (128, 128),
                       interpolation=cv2.INTER_AREA) > 127

    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    inside = cv2.bitwise_and(mask, filled)
    total = max(int((inside > 0).sum()), 1)
    colors = {}
    for name, g in color_groups(hsv, inside).items():
        count = int(g.sum())
        centroid = None
        if count:
            gy, gx = np.where(g)
            centroid = ((gx.mean() - x0) / bw, (gy.mean() - y0) / bh)
        colors[name] = {"share": count / total, "count": count, "centroid": centroid}

    return {"shape": shape, "filled": filled, "w": bw, "h": bh,
            "aspect": bw / bh, "colors": colors}


def load_reference(path):
    if path in REF_CACHE:
        return REF_CACHE[path]

    img = Image.open(path).convert("RGBA")
    img.thumbnail((256, 256))
    alpha = np.array(img)[:, :, 3]
    if alpha.min() > 250:                 # no transparency in this file
        alpha = None
    white = Image.new("RGBA", img.size, (255, 255, 255, 255))
    rgb = np.array(Image.alpha_composite(white, img).convert("RGB"))

    result = analyze(rgb, reference_mask(rgb, alpha), 0.03)
    REF_CACHE[path] = result
    return result


def shape_overlap(a, b):
    k = np.ones((7, 7), np.uint8)         # tolerant of shaky child drawings
    a = cv2.dilate(a.astype(np.uint8) * 255, k) > 0
    b = cv2.dilate(b.astype(np.uint8) * 255, k) > 0
    union = np.logical_or(a, b).sum()
    return np.logical_and(a, b).sum() / union if union else 0.0


def required_colors(ref, count, strict=False, min_share=None):
    """Up to `count` main colours of the picture (biggest first).

    strict=False: a colour next to an already chosen one on the colour wheel
                  is skipped, so shading (red + orange + pink on one apple)
                  counts as one colour.
    strict=True : the real top `count` colours, no merging of similar shades.
    """
    # Black / white / grey are never in ref["colors"], so only real colours are listed.
    if min_share is None:
        min_share = MIN_COLOR_SHARE
    items = [(n, i) for n, i in ref["colors"].items()
             if n != "black" and i["share"] >= min_share]
    items.sort(key=lambda t: t[1]["share"], reverse=True)

    if strict:
        # Shades of one family count as ONE main colour (e.g. the yellow
        # highlight on a green leaf, or the pink/orange shine on a red apple).
        # Brown is its own family, so a brown stem is still a main colour.
        chosen, used = [], set()
        for name, info in items:
            if len(chosen) >= count:
                break
            family = COLOR_FAMILY.get(name, name)
            if family in used:
                continue
            used.add(family)
            chosen.append((name, info))
        return chosen

    chosen = []
    for name, info in items:
        if len(chosen) >= count:
            break
        if any(name in NEIGHBORS.get(c, []) for c, _ in chosen):
            continue
        chosen.append((name, info))
    return chosen


def best_match(name, mine, strict=False):
    """Returns the drawn colour that matches `name`.

    strict=False: exact colour first, then a close neighbour.
    strict=True : only the exact colour counts.
    """
    if mine["colors"][name]["count"] >= MIN_COLOR_PIXELS:
        return name
    if strict:
        return None
    near = [n for n in NEIGHBORS.get(name, [])
            if mine["colors"][n]["count"] >= MIN_COLOR_PIXELS]
    return max(near, key=lambda n: mine["colors"][n]["count"]) if near else None


def save_debug(ref, mine):
    """Writes debug_shapes.png next to the script: left = picture, right = drawing."""
    try:
        a = cv2.resize(ref["filled"], (256, 256))
        b = cv2.resize(mine["filled"], (256, 256))
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "debug_shapes.png")
        cv2.imwrite(path, np.hstack([a, b]))
    except Exception:
        pass


def evaluate_drawing(level):
    """Returns (success, hint)."""
    ref = load_reference(current_image)
    rgb = np.array(drawing_image.convert("RGB"))
    mine = analyze(rgb, drawing_mask(rgb), 0.05)

    if mine is None:
        return False, "Draw something first!"
    if ref is None:
        return False, "This picture could not be read."
    if mine["w"] < MIN_BODY_SIZE or mine["h"] < MIN_BODY_SIZE:
        return False, "Draw it a little bigger!"

    save_debug(ref, mine)
    rules = LEVEL_RULES.get(level, LEVEL_RULES["Beginner"])
    strict = rules.get("strict", False)

    # 1. SHAPE (all levels)
    ratio = mine["aspect"] / ref["aspect"]
    iou = shape_overlap(ref["shape"], mine["shape"])
    print(f"[{level}] overlap {iou:.2f} (need {rules['iou']}) | aspect ratio {ratio:.2f}")
    if not (ASPECT_MIN <= ratio <= ASPECT_MAX and iou >= rules["iou"]):
        return False, "Try to draw the same shape!"

    print("picture colours (non-black):",
          {n: round(i["share"], 3) for n, i in ref["colors"].items() if i["share"] > 0})
    needed = required_colors(ref, rules["n_colors"], strict, rules.get("min_share"))
    print("required colours:", [n for n, _ in needed])

    # 2. COLOURS (Advanced: all 3 main colours must be drawn exactly)
    for name, info in needed:
        if best_match(name, mine, strict) is None:
            print(f"missing colour: {name}")
            return False, f"Add some {name}!"

    # 3. COLOUR POSITIONS (only if a level enables it)
    if rules["layout"]:
        for name, info in needed:
            match = best_match(name, mine, strict)
            a, b = info["centroid"], mine["colors"][match]["centroid"]
            dist = ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
            print(f"{name} (drawn as {match}) position distance {dist:.2f}")
            if dist > MAX_CENTROID_DIST:
                return False, f"Put the {name} in the right place!"

    return True, ""


# ---------------- SUCCESS FULL-SCREEN VIDEO ----------------

VIDEO_PATH = r"C:\Users\ss\Desktop\111225\Documents\Mydhily\TKM\MANOVIKAS\WhatsApp Video 2026-12-18 at 10.54.20.mp4"
VIDEO_MAX_MS = 10000      # safety limit: close after this long even if the video is longer
FALLBACK_MS = 3000        # how long the screen stays if the video can't be played
_video_popup = None


def show_celebration():
    global _video_popup
    try:
        if _video_popup is not None:
            try:
                _video_popup.destroy()
            except Exception:
                pass
            _video_popup = None

        cap = cv2.VideoCapture(VIDEO_PATH)
        print("video opened:", cap.isOpened())

        popup = tk.Toplevel(root)
        _video_popup = popup
        popup.configure(bg="white")
        popup.attributes("-fullscreen", True)
        popup.attributes("-topmost", True)

        screen_w = popup.winfo_screenwidth()
        screen_h = popup.winfo_screenheight()
        jobs = []

        def close(event=None):
            global _video_popup
            for j in jobs:
                try:
                    popup.after_cancel(j)
                except Exception:
                    pass
            try:
                cap.release()
            except Exception:
                pass
            try:
                popup.destroy()
            except Exception:
                pass
            _video_popup = None

        popup.bind("<Button-1>", close)       # click anywhere to close
        popup.bind("<Escape>", close)         # Esc to close

        # ---- the word SUPER ----
        title = tk.Label(popup, text="🎉  SUPER!  🎉",
                         font=("Verdana", 60, "bold"),
                         bg="white", fg="#16803C")
        title.pack(pady=(30, 10))
        title.bind("<Button-1>", close)

        avail_h = screen_h - 220              # space left under the title
        avail_w = int(screen_w * 0.9)

        def next_photo():
            ok, frame = cap.read()
            if not ok:
                return None
            h, w = frame.shape[:2]
            scale = min(avail_w / w, avail_h / h)   # fit the screen (can enlarge)
            frame = cv2.resize(frame, (int(w * scale), int(h * scale)),
                               interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_LINEAR)
            frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            return ImageTk.PhotoImage(Image.fromarray(frame))

        first = next_photo() if cap.isOpened() else None

        if first is None:
            print("video could not be played - showing text only")
            sub = tk.Label(popup, text="EXCELLENT WORK!",
                           font=("Verdana", 40, "bold"),
                           bg="white", fg="#12356B")
            sub.pack(expand=True)
            sub.bind("<Button-1>", close)
            jobs.append(popup.after(FALLBACK_MS, close))
        else:
            label = tk.Label(popup, image=first, bg="white", bd=0)
            label.image = first               # keep a reference or the frame disappears
            label.pack(expand=True)
            label.bind("<Button-1>", close)

            fps = cap.get(cv2.CAP_PROP_FPS)
            delay = max(10, int(1000 / fps)) if fps and fps > 1 else 40

            def play():
                if not popup.winfo_exists():
                    return
                photo = next_photo()
                if photo is None:             # video finished
                    close()
                    return
                label.config(image=photo)
                label.image = photo
                jobs.append(popup.after(delay, play))

            jobs.append(popup.after(delay, play))
            jobs.append(popup.after(VIDEO_MAX_MS, close))

        popup.lift()
        popup.focus_force()

    except Exception:
        traceback.print_exc()


def compare_images():

    if current_image is None:
        feedback.config(text="Please select a picture first!", fg="red")
        play_sound("choose_picture", "Please choose a picture first.")
        return

    try:
        success, hint = evaluate_drawing(difficulty.get())
    except Exception:
        traceback.print_exc()
        feedback.config(text="Oops! Could not check this picture.", fg="red")
        return

    if success:
        feedback.config(text="👍 SUPER! EXCELLENT WORK!", fg="#16803C")
        play_sound("super", "Super! Excellent work!")
        show_celebration()
    else:
        feedback.config(text=f"Try again! {hint}", fg="#B66A00")
        play_sound("try_again", "Try again!")


# =====================================================================
#              COMPACT, FRIENDLY, PROFESSIONAL LAYOUT
# =====================================================================

BG = "#F1F7FF"
NAVY = "#12356B"
BLUE = "#2F80ED"
BLUE_DARK = "#1F62BF"
GREEN = "#2EAD62"
GREEN_DARK = "#238A4D"
AMBER = "#FFB703"
AMBER_DARK = "#E09F00"
CARD = "#FFFFFF"
BORDER = "#9CC3F5"
TEXT_SOFT = "#4A5F78"

FONT = "Verdana"

root.option_add("*TCombobox*Listbox.font", (FONT, 12))


def make_button(parent, text, command, bg, hover, fg="white",
                size=11, padx=14, pady=6):
    """Compact flat button with a hover effect."""
    btn = tk.Button(
        parent,
        text=text,
        command=command,
        font=(FONT, size, "bold"),
        bg=bg,
        fg=fg,
        activebackground=hover,
        activeforeground=fg,
        relief="flat",
        bd=0,
        padx=padx,
        pady=pady,
        cursor="hand2"
    )
    btn.bind("<Enter>", lambda e: btn.config(bg=hover))
    btn.bind("<Leave>", lambda e: btn.config(bg=bg))
    return btn


root.grid_columnconfigure(0, weight=1)
root.grid_rowconfigure(3, weight=1)

# ---------------- HEADER BANNER (slim) ----------------
header = tk.Frame(root, bg=NAVY)
header.grid(row=0, column=0, sticky="ew")

tk.Label(
    header, text="🍎  DRAW AND MATCH  🎨",
    font=(FONT, 20, "bold"),
    bg=NAVY, fg="white"
).pack(pady=6)

# ---------------- TOOLBAR ROW 1: LEVEL + UPLOAD ----------------
top_bar = tk.Frame(root, bg=BG)
top_bar.grid(row=1, column=0, pady=(6, 2))

tk.Label(
    top_bar, text="Level:",
    font=(FONT, 12, "bold"), bg=BG, fg=NAVY
).pack(side="left", padx=(0, 8))

for level_name, stars in [
    ("Beginner", "⭐"),
    ("Intermediate", "⭐⭐"),
    ("Advanced", "⭐⭐⭐")
]:
    tk.Radiobutton(
        top_bar,
        text=f"{stars} {level_name}",
        variable=difficulty,
        value=level_name,
        indicatoron=False,
        font=(FONT, 10, "bold"),
        bg=CARD,
        fg=NAVY,
        selectcolor=AMBER,
        activebackground="#FFE08A",
        activeforeground=NAVY,
        relief="solid",
        bd=1,
        padx=10,
        pady=4,
        cursor="hand2"
    ).pack(side="left", padx=4)

tk.Frame(top_bar, bg=BG, width=24).pack(side="left")   # spacer

upload_button = make_button(
    top_bar, "📁 Upload", upload_images,
    bg=BLUE, hover=BLUE_DARK, size=10, padx=12, pady=5
)
upload_button.pack(side="left", padx=6)

kids_style = ttk.Style()
kids_style.configure("Kids.TCombobox", padding=4)

picture_box = ttk.Combobox(
    top_bar,
    state="readonly",
    width=22,
    font=(FONT, 11),
    style="Kids.TCombobox"
)
picture_box.pack(side="left", padx=6)
picture_box.bind("<<ComboboxSelected>>", show_picture)

# ---------------- TOOLBAR ROW 2: COLOURS + ERASER ----------------
color_frame = tk.Frame(root, bg=BG)
color_frame.grid(row=2, column=0, pady=(2, 4))

tk.Label(
    color_frame, text="🖍️ Colors:",
    font=(FONT, 11, "bold"), bg=BG, fg=NAVY
).pack(side="left", padx=(4, 6))

swatch_frames = {}


def highlight_swatch(selected):
    """Design only: shows a gold ring around the chosen colour / eraser."""
    for name, frame in swatch_frames.items():
        frame.config(bg=AMBER if name == selected else BG)


for name, hex_code, text_color in COLORS:
    ring = tk.Frame(color_frame, bg=BG, padx=3, pady=3)
    ring.pack(side="left", padx=2)
    swatch_frames[name] = ring

    tk.Button(
        ring,
        text=name.title(),
        command=lambda n=name: (select_color(n), highlight_swatch(n)),
        bg=hex_code,
        fg=text_color,
        activebackground=hex_code,
        activeforeground=text_color,
        font=(FONT, 10, "bold"),
        relief="flat",
        bd=0,
        width=7,
        pady=3,
        cursor="hand2"
    ).pack()

# ---- ERASER BUTTON ----
eraser_ring = tk.Frame(color_frame, bg=BG, padx=3, pady=3)
eraser_ring.pack(side="left", padx=2)
swatch_frames["eraser"] = eraser_ring

tk.Button(
    eraser_ring,
    text="Eraser",
    command=lambda: (select_eraser(), highlight_swatch("eraser")),
    bg="#E3E8EF",
    fg="#12356B",
    activebackground="#E3E8EF",
    activeforeground="#12356B",
    font=(FONT, 10, "bold"),
    relief="flat",
    bd=0,
    width=7,
    pady=3,
    cursor="hand2"
).pack()

highlight_swatch("black")

color_status = tk.Label(
    color_frame, text="Selected color: Black",
    font=(FONT, 10, "bold"), bg=BG, fg=TEXT_SOFT
)
color_status.pack(side="left", padx=12)

# ---------------- MAIN DRAWING AREA ----------------
main_frame = tk.Frame(root, bg=BG)
main_frame.grid(row=3, column=0, sticky="nsew", padx=12, pady=4)
main_frame.grid_rowconfigure(0, weight=1)
main_frame.grid_columnconfigure(0, weight=2)
main_frame.grid_columnconfigure(1, weight=3)

left_frame = tk.Frame(main_frame, bg=CARD, highlightthickness=3,
                      highlightbackground=BORDER)
left_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 6), pady=0)

tk.Label(
    left_frame, text="👀  Look at this picture",
    font=(FONT, 12, "bold"), bg="#DCEBFF", fg=NAVY, pady=4
).pack(fill="x")

reference_label = tk.Label(
    left_frame, text="Upload a picture to begin",
    font=(FONT, 13), bg=CARD, fg=TEXT_SOFT
)
reference_label.pack(expand=True, fill="both", padx=6, pady=6)

right_frame = tk.Frame(main_frame, bg=CARD, highlightthickness=3,
                       highlightbackground=BORDER)
right_frame.grid(row=0, column=1, sticky="nsew", padx=(6, 0), pady=0)

tk.Label(
    right_frame, text="✏️  Draw it here",
    font=(FONT, 12, "bold"), bg="#DCEBFF", fg=NAVY, pady=4
).pack(fill="x")

canvas = tk.Canvas(
    right_frame,
    bg="white",
    cursor="pencil",
    highlightthickness=0
)
canvas.pack(expand=True, fill="both", padx=4, pady=4)

canvas.bind("<Button-1>", start_draw)
canvas.bind("<B1-Motion>", draw)
canvas.bind("<ButtonRelease-1>", stop_draw)

# ---------------- BOTTOM BAR: Clear | message | Check ----------------
bottom_bar = tk.Frame(root, bg=BG)
bottom_bar.grid(row=4, column=0, pady=(4, 8))

make_button(
    bottom_bar, "🧽 Clear", clear_canvas,
    bg=AMBER, hover=AMBER_DARK, fg="#382900",
    size=11, padx=16, pady=6
).pack(side="left", padx=12)

feedback_card = tk.Frame(bottom_bar, bg=CARD, highlightthickness=2,
                         highlightbackground=BORDER)
feedback_card.pack(side="left", padx=12)

feedback = tk.Label(
    feedback_card,
    text="Choose a picture and start drawing!",
    font=(FONT, 14, "bold"),
    bg=CARD,
    fg="#174A85",
    padx=20,
    pady=4
)
feedback.pack()

make_button(
    bottom_bar, "✅ Check", compare_images,
    bg=GREEN, hover=GREEN_DARK, fg="white",
    size=11, padx=16, pady=6
).pack(side="left", padx=12)

root.mainloop()