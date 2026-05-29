"""
╔══════════════════════════════════════════════════════════════════╗
║         VISIBLE DIGITAL WATERMARKING SYSTEM                     ║
║         Algorithm Design & Analysis — DAA Project               ║
║         Alpha Blending | O(N×M) Complexity | Full GUI           ║
╚══════════════════════════════════════════════════════════════════╝

Features Implemented (from PPT Slides):
  ✓ Alpha Blending Algorithm: Output(x,y) = α × WM(x,y) + (1-α) × Orig(x,y)
  ✓ Adjustable Transparency (alpha slider 0.0 – 1.0)
  ✓ Multiple Positions (Top-Left, Top-Right, Bottom-Left, Bottom-Right, Center, Full-Overlay)
  ✓ Watermark Scaling (auto or manual resize)
  ✓ Batch Processing (multiple images at once)
  ✓ Text Watermarking (embed custom text/copyright notice)
  ✓ Output Comparison (side-by-side original vs watermarked)
  ✓ Region-Only Optimized Processing (O(w×h) instead of O(N×M))
  
  ✓ Performance Report (execution time vs image resolution)
  ✓ Multiple alpha outputs (0.2, 0.5, 0.8 comparison)
  ✓ PNG/JPEG export
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
import os
import time
import threading
from pathlib import Path

# ─── Dependency Check ───────────────────────────────────────────────────────
try:
    from PIL import Image, ImageDraw, ImageFont, ImageTk, ImageFilter
    import numpy as np
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

# Make PIL symbols available at module level even when imported partially
try:
    from PIL import Image, ImageDraw, ImageFont
    import numpy as np
except ImportError:
    pass


# ═══════════════════════════════════════════════════════════════════════════════
#  CORE ALGORITHM ENGINE
# ═══════════════════════════════════════════════════════════════════════════════

class WatermarkEngine:
    """
    Core watermarking engine implementing the Alpha Blending algorithm.

    Algorithm:
        Output(x,y) = α × Watermark(x,y) + (1 – α) × Original(x,y)

    Time Complexity:
        Full-image mode  → O(N × M)   where N=height, M=width
        Region-only mode → O(w × h)   where w,h = watermark dimensions

    Space Complexity: O(N × M) for output image storage
    """

    POSITIONS = {
        "Top-Left":     "top_left",
        "Top-Right":    "top_right",
        "Bottom-Left":  "bottom_left",
        "Bottom-Right": "bottom_right",
        "Center":       "center",
        "Full-Overlay": "full",
    }

    def __init__(self):
        self.perf_log = []   # [(filename, resolution, time_ms)]

    # ── Pixel blending (region-only optimized) ────────────────────────────────
    @staticmethod
    def alpha_blend_arrays(orig_arr, wm_arr, alpha):
        """
        Vectorised alpha-blend: O(w × h) — only watermark region pixels.
        Output(x,y) = α × WM(x,y) + (1-α) × Orig(x,y)
        """
        orig_f = orig_arr.astype(np.float32)
        wm_f   = wm_arr.astype(np.float32)
        blended = alpha * wm_f + (1.0 - alpha) * orig_f
        return np.clip(blended, 0, 255).astype(np.uint8)

    # ── Watermark placement calculator ───────────────────────────────────────
    @staticmethod
    def calc_position(img_size, wm_size, position, margin=10):
        """Return (x, y) top-left corner for watermark placement."""
        iw, ih = img_size
        ww, wh = wm_size
        positions = {
            "top_left":     (margin, margin),
            "top_right":    (iw - ww - margin, margin),
            "bottom_left":  (margin, ih - wh - margin),
            "bottom_right": (iw - ww - margin, ih - wh - margin),
            "center":       ((iw - ww) // 2, (ih - wh) // 2),
            "full":         (0, 0),
        }
        x, y = positions.get(position, (margin, margin))
        return max(0, x), max(0, y)

    # ── Resize watermark ─────────────────────────────────────────────────────
    @staticmethod
    def resize_watermark(wm_img, img_size, scale_pct):
        """Resize watermark to scale_pct% of image's shorter dimension."""
        iw, ih = img_size
        shorter = min(iw, ih)
        wm_w = int(shorter * scale_pct / 100)
        ratio = wm_w / wm_img.width
        wm_h  = int(wm_img.height * ratio)
        if "full" in str(scale_pct):          # full overlay special case
            return wm_img.resize((iw, ih), Image.LANCZOS)
        return wm_img.resize((max(1, wm_w), max(1, wm_h)), Image.LANCZOS)

    # ── Generate text watermark image ─────────────────────────────────────────
    @staticmethod
    def make_text_watermark(text, img_size, font_size=40, color=(255, 255, 255)):
        """Create a transparent RGBA image with rendered text."""
        iw, ih = img_size
        canvas = Image.new("RGBA", (iw, ih), (0, 0, 0, 0))
        draw   = ImageDraw.Draw(canvas)
        try:
            font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", font_size)
        except Exception:
            try:
                font = ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", font_size)
            except Exception:
                font = ImageFont.load_default()
        bbox = draw.textbbox((0, 0), text, font=font)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        x = (iw - tw) // 2
        y = (ih - th) // 2
        # Shadow for readability
        draw.text((x + 2, y + 2), text, font=font, fill=(0, 0, 0, 180))
        draw.text((x, y), text, font=font, fill=(*color, 220))
        return canvas

    # ── Core single-image watermarker ─────────────────────────────────────────
    def apply_watermark(self, orig_img, wm_img, alpha, position="bottom_right",
                        scale_pct=25, region_only=True):
        """
        Apply alpha-blended watermark to orig_img.

        Args:
            orig_img   : PIL Image (source)
            wm_img     : PIL Image RGBA (watermark)
            alpha      : float 0.0–1.0
            position   : placement key (see POSITIONS)
            scale_pct  : watermark size as % of image
            region_only: True → O(w×h), False → O(N×M) full-image

        Returns:
            (result_img, elapsed_ms, ops_count)
        """
        t0 = time.perf_counter()

        # Convert original to RGBA for uniform processing
        orig_rgba = orig_img.convert("RGBA")

        # Handle full-overlay scaling
        if position == "full":
            wm_resized = wm_img.resize(orig_rgba.size, Image.LANCZOS)
        else:
            wm_resized = self.resize_watermark(wm_img, orig_rgba.size, scale_pct)

        # Position
        px, py = self.calc_position(orig_rgba.size, wm_resized.size, position)

        # Ensure watermark fits within image bounds
        iw, ih = orig_rgba.size
        ww, wh = wm_resized.size
        ww = min(ww, iw - px)
        wh = min(wh, ih - py)
        if ww <= 0 or wh <= 0:
            return orig_img.convert("RGB"), 0, 0

        wm_resized = wm_resized.crop((0, 0, ww, wh))

        if region_only:
            # ── OPTIMIZED: O(w × h) — only blend watermark region ──────────
            # Extract region from original
            region = orig_rgba.crop((px, py, px + ww, py + wh))
            orig_arr = np.array(region, dtype=np.float32)
            wm_arr   = np.array(wm_resized.convert("RGBA"), dtype=np.float32)

            # Alpha-blend using watermark's own alpha channel
            wm_alpha  = wm_arr[:, :, 3:4] / 255.0          # [0,1]
            eff_alpha  = alpha * wm_alpha                    # effective alpha

            blended_rgb = (eff_alpha * wm_arr[:, :, :3]
                           + (1.0 - eff_alpha) * orig_arr[:, :, :3])
            blended_rgb = np.clip(blended_rgb, 0, 255).astype(np.uint8)

            blended_img = Image.fromarray(
                np.dstack([blended_rgb, orig_arr[:, :, 3].astype(np.uint8)]),
                mode="RGBA"
            )
            result = orig_rgba.copy()
            result.paste(blended_img, (px, py))
            ops_count = ww * wh

        else:
            # ── FULL IMAGE: O(N × M) — process every pixel ─────────────────
            orig_arr = np.array(orig_rgba, dtype=np.float32)
            overlay  = Image.new("RGBA", orig_rgba.size, (0, 0, 0, 0))
            overlay.paste(wm_resized, (px, py))
            wm_full  = np.array(overlay, dtype=np.float32)

            wm_alpha  = wm_full[:, :, 3:4] / 255.0
            eff_alpha  = alpha * wm_alpha
            blended    = (eff_alpha * wm_full[:, :, :3]
                          + (1.0 - eff_alpha) * orig_arr[:, :, :3])
            blended    = np.clip(blended, 0, 255).astype(np.uint8)
            result     = Image.fromarray(
                np.dstack([blended, orig_arr[:, :, 3].astype(np.uint8)]), "RGBA"
            )
            ops_count = orig_rgba.width * orig_rgba.height

        elapsed_ms = (time.perf_counter() - t0) * 1000
        return result.convert("RGB"), elapsed_ms, ops_count

    # ── Batch processing ──────────────────────────────────────────────────────
    def batch_process(self, image_paths, wm_img, alpha, position,
                      scale_pct, output_dir, progress_cb=None):
        """
        Apply watermark to a list of image files.
        Returns list of (path, elapsed_ms, resolution) tuples.
        """
        results = []
        total = len(image_paths)
        for i, path in enumerate(image_paths):
            try:
                img = Image.open(path)
                res_str = f"{img.width}×{img.height}"
                out_img, ms, _ = self.apply_watermark(
                    img, wm_img, alpha, position, scale_pct
                )
                stem = Path(path).stem
                out_path = os.path.join(output_dir, f"{stem}_watermarked.png")
                out_img.save(out_path)
                results.append((out_path, ms, res_str))
                if progress_cb:
                    progress_cb(i + 1, total, stem, ms)
            except Exception as e:
                results.append((str(path), -1, str(e)))
        return results

    # ── Alpha comparison (0.2 / 0.5 / 0.8) ───────────────────────────────────
    def alpha_comparison(self, orig_img, wm_img, position, scale_pct):
        """Generate three images at alpha 0.2, 0.5, 0.8 for comparison."""
        outputs = {}
        for a in [0.2, 0.5, 0.8]:
            img, ms, _ = self.apply_watermark(orig_img, wm_img, a, position, scale_pct)
            outputs[a] = (img, ms)
        return outputs


# ═══════════════════════════════════════════════════════════════════════════════
#  GUI APPLICATION
# ═══════════════════════════════════════════════════════════════════════════════

class WatermarkApp(tk.Tk):
    """
    Full-featured Tkinter GUI for the Digital Watermarking system.
    """

    def __init__(self):
        super().__init__()
        self.title("Digital Watermarking System  |  DAA Project")
        self.geometry("1200x820")
        self.configure(bg="#1a1a2e")
        self.resizable(True, True)

        self.engine  = WatermarkEngine()
        self.orig_img  = None       # PIL Image (original)
        self.wm_img    = None       # PIL Image RGBA (watermark)
        self.result_img = None      # PIL Image (watermarked output)
        self.batch_images = []

        # PhotoImage references (prevent GC)
        self._orig_photo   = None
        self._wm_photo     = None
        self._result_photo = None

        self._build_styles()
        self._build_ui()

    # ── Styles ────────────────────────────────────────────────────────────────
    def _build_styles(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TNotebook",          background="#1a1a2e", borderwidth=0)
        style.configure("TNotebook.Tab",      background="#16213e", foreground="#a8dadc",
                                              padding=[14, 6], font=("Consolas", 10, "bold"))
        style.map("TNotebook.Tab",
                  background=[("selected", "#0f3460")],
                  foreground=[("selected", "#e94560")])
        style.configure("TFrame",             background="#1a1a2e")
        style.configure("TLabel",             background="#1a1a2e", foreground="#a8dadc",
                                              font=("Consolas", 10))
        style.configure("TButton",            background="#0f3460", foreground="#e8eaf0",
                                              font=("Consolas", 10, "bold"), borderwidth=0)
        style.map("TButton",
                  background=[("active", "#e94560")],
                  foreground=[("active", "#ffffff")])
        style.configure("Accent.TButton",     background="#e94560", foreground="#ffffff",
                                              font=("Consolas", 11, "bold"))
        style.map("Accent.TButton",
                  background=[("active", "#c73652")])
        style.configure("TLabelframe",        background="#16213e", foreground="#e94560",
                                              font=("Consolas", 10, "bold"), borderwidth=1,
                                              relief="solid")
        style.configure("TLabelframe.Label",  background="#16213e", foreground="#e94560")
        style.configure("TCombobox",          fieldbackground="#16213e", background="#16213e",
                                              foreground="#a8dadc", selectbackground="#0f3460")
        style.configure("TScale",             background="#1a1a2e", troughcolor="#16213e",
                                              sliderlength=18, sliderrelief="flat")
        style.configure("TProgressbar",       troughcolor="#16213e", background="#e94560",
                                              borderwidth=0)
        style.configure("TCheckbutton",       background="#1a1a2e", foreground="#a8dadc",
                                              font=("Consolas", 10))

    # ── Build full UI ─────────────────────────────────────────────────────────
    def _build_ui(self):
        # ── Header ───────────────────────────────────────────────────────────
        hdr = tk.Frame(self, bg="#0f3460", height=60)
        hdr.pack(fill=tk.X)
        hdr.pack_propagate(False)
        tk.Label(hdr,
                 text="⬛  VISIBLE DIGITAL WATERMARKING SYSTEM",
                 bg="#0f3460", fg="#e94560",
                 font=("Consolas", 15, "bold")).pack(side=tk.LEFT, padx=20, pady=12)
        tk.Label(hdr,
                 text="Alpha Blending  |  O(N×M) Complexity  |  DAA Project",
                 bg="#0f3460", fg="#a8dadc",
                 font=("Consolas", 9)).pack(side=tk.RIGHT, padx=20)

        # ── Notebook (tabs) ───────────────────────────────────────────────────
        nb = ttk.Notebook(self)
        nb.pack(fill=tk.BOTH, expand=True, padx=10, pady=8)

        tab1 = ttk.Frame(nb); nb.add(tab1, text="  🖼  Single Image  ")
        tab2 = ttk.Frame(nb); nb.add(tab2, text="  📦  Batch Process  ")
        tab3 = ttk.Frame(nb); nb.add(tab3, text="  🔤  Text Watermark  ")
        tab4 = ttk.Frame(nb); nb.add(tab4, text="  📊  Alpha Compare  ")
        tab5 = ttk.Frame(nb); nb.add(tab5, text="  ⚡  Performance  ")
        tab6 = ttk.Frame(nb); nb.add(tab6, text="  ℹ  Algorithm Info  ")

        self._build_single_tab(tab1)
        self._build_batch_tab(tab2)
        self._build_text_tab(tab3)
        self._build_compare_tab(tab4)
        self._build_perf_tab(tab5)
        self._build_info_tab(tab6)

        # ── Status bar ────────────────────────────────────────────────────────
        bar = tk.Frame(self, bg="#0f3460", height=28)
        bar.pack(fill=tk.X, side=tk.BOTTOM)
        bar.pack_propagate(False)
        self.status_var = tk.StringVar(value="Ready  |  Load an image to begin.")
        tk.Label(bar, textvariable=self.status_var, bg="#0f3460", fg="#a8dadc",
                 font=("Consolas", 9), anchor="w").pack(side=tk.LEFT, padx=12)
        self.progress_var = tk.DoubleVar(value=0)
        self.pbar = ttk.Progressbar(bar, variable=self.progress_var,
                                    style="TProgressbar", length=200)
        self.pbar.pack(side=tk.RIGHT, padx=12, pady=4)

    # ═══════════════════════════════════════════════════════════════════════════
    #  TAB 1 — Single Image
    # ═══════════════════════════════════════════════════════════════════════════
    def _build_single_tab(self, parent):
        # ── Left panel (controls) ─────────────────────────────────────────────
        left = ttk.Frame(parent)
        left.pack(side=tk.LEFT, fill=tk.Y, padx=10, pady=10)

        # Image loading
        img_frame = ttk.LabelFrame(left, text="Images", padding=8)
        img_frame.pack(fill=tk.X, pady=4)

        ttk.Button(img_frame, text="📂  Load Original Image",
                   command=self._load_original).pack(fill=tk.X, pady=2)
        self.orig_label = ttk.Label(img_frame, text="No image loaded",
                                    foreground="#555", font=("Consolas", 8))
        self.orig_label.pack(anchor="w")

        ttk.Button(img_frame, text="🖼  Load Watermark (PNG)",
                   command=self._load_watermark).pack(fill=tk.X, pady=(6, 2))
        self.wm_label = ttk.Label(img_frame, text="No watermark loaded",
                                  foreground="#555", font=("Consolas", 8))
        self.wm_label.pack(anchor="w")

        # Parameters
        param_frame = ttk.LabelFrame(left, text="Parameters", padding=8)
        param_frame.pack(fill=tk.X, pady=6)

        # Alpha slider
        ttk.Label(param_frame, text="Transparency (α):").pack(anchor="w")
        self.alpha_var = tk.DoubleVar(value=0.5)
        self.alpha_lbl = ttk.Label(param_frame, text="α = 0.50",
                                   foreground="#e94560", font=("Consolas", 10, "bold"))
        self.alpha_lbl.pack(anchor="e")
        alpha_sl = ttk.Scale(param_frame, from_=0.0, to=1.0,
                              variable=self.alpha_var, orient=tk.HORIZONTAL,
                              command=self._alpha_changed)
        alpha_sl.pack(fill=tk.X, pady=(0, 6))

        # Position
        ttk.Label(param_frame, text="Position:").pack(anchor="w")
        self.pos_var = tk.StringVar(value="Bottom-Right")
        pos_combo = ttk.Combobox(param_frame, textvariable=self.pos_var,
                                 values=list(WatermarkEngine.POSITIONS.keys()),
                                 state="readonly", width=18)
        pos_combo.pack(fill=tk.X, pady=(0, 6))

        # Scale
        ttk.Label(param_frame, text="Watermark Scale (%):").pack(anchor="w")
        self.scale_var = tk.IntVar(value=25)
        self.scale_lbl = ttk.Label(param_frame, text="25%",
                                   foreground="#e94560", font=("Consolas", 10, "bold"))
        self.scale_lbl.pack(anchor="e")
        scale_sl = ttk.Scale(param_frame, from_=5, to=80,
                              variable=self.scale_var, orient=tk.HORIZONTAL,
                              command=self._scale_changed)
        scale_sl.pack(fill=tk.X, pady=(0, 6))

        # Region-only optimization
        self.region_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(param_frame, text="Optimized (Region-Only) O(w×h)",
                        variable=self.region_var).pack(anchor="w")

        # Apply button
        ttk.Button(left, text="▶  APPLY WATERMARK",
                   style="Accent.TButton",
                   command=self._apply_single).pack(fill=tk.X, pady=8)

        # Save button
        ttk.Button(left, text="💾  Save Watermarked Image",
                   command=self._save_result).pack(fill=tk.X, pady=2)

        # ── Right panel (preview) ─────────────────────────────────────────────
        right = ttk.Frame(parent)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=6, pady=10)

        preview_lf = ttk.LabelFrame(right, text="Preview — Original vs Watermarked", padding=6)
        preview_lf.pack(fill=tk.BOTH, expand=True)

        # Split into two canvases
        canv_frame = tk.Frame(preview_lf, bg="#1a1a2e")
        canv_frame.pack(fill=tk.BOTH, expand=True)

        left_c = tk.Frame(canv_frame, bg="#1a1a2e")
        left_c.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tk.Label(left_c, text="ORIGINAL", bg="#1a1a2e", fg="#a8dadc",
                 font=("Consolas", 9)).pack()
        self.orig_canvas = tk.Canvas(left_c, bg="#16213e",
                                     highlightthickness=1, highlightbackground="#0f3460")
        self.orig_canvas.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        right_c = tk.Frame(canv_frame, bg="#1a1a2e")
        right_c.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        tk.Label(right_c, text="WATERMARKED", bg="#1a1a2e", fg="#e94560",
                 font=("Consolas", 9)).pack()
        self.result_canvas = tk.Canvas(right_c, bg="#16213e",
                                       highlightthickness=1, highlightbackground="#0f3460")
        self.result_canvas.pack(fill=tk.BOTH, expand=True, padx=4, pady=4)

        # Info row
        self.info_var = tk.StringVar(value="Load images and click APPLY WATERMARK")
        ttk.Label(preview_lf, textvariable=self.info_var,
                  foreground="#e94560", font=("Consolas", 9)).pack(pady=4)

    # ═══════════════════════════════════════════════════════════════════════════
    #  TAB 2 — Batch Processing
    # ═══════════════════════════════════════════════════════════════════════════
    def _build_batch_tab(self, parent):
        top = ttk.Frame(parent)
        top.pack(fill=tk.X, padx=12, pady=8)

        btn_frame = ttk.LabelFrame(top, text="Batch Controls", padding=8)
        btn_frame.pack(side=tk.LEFT, fill=tk.Y, padx=4)

        ttk.Button(btn_frame, text="📂  Add Images",
                   command=self._batch_add).pack(fill=tk.X, pady=2)
        ttk.Button(btn_frame, text="🗑  Clear List",
                   command=self._batch_clear).pack(fill=tk.X, pady=2)
        ttk.Button(btn_frame, text="📁  Output Folder",
                   command=self._batch_set_outdir).pack(fill=tk.X, pady=(8, 2))
        self.batch_outdir_lbl = ttk.Label(btn_frame, text="Not set",
                                          foreground="#555", font=("Consolas", 8),
                                          wraplength=180)
        self.batch_outdir_lbl.pack(anchor="w")

        # Params
        p = ttk.LabelFrame(top, text="Parameters", padding=8)
        p.pack(side=tk.LEFT, fill=tk.Y, padx=8)

        ttk.Label(p, text="Alpha (α):").pack(anchor="w")
        self.batch_alpha_var = tk.DoubleVar(value=0.5)
        self.batch_alpha_lbl = ttk.Label(p, text="0.50",
                                         foreground="#e94560", font=("Consolas", 10, "bold"))
        self.batch_alpha_lbl.pack(anchor="e")
        ttk.Scale(p, from_=0.0, to=1.0, variable=self.batch_alpha_var,
                  orient=tk.HORIZONTAL,
                  command=lambda v: self.batch_alpha_lbl.config(
                      text=f"{float(v):.2f}")).pack(fill=tk.X)

        ttk.Label(p, text="Position:").pack(anchor="w", pady=(6, 0))
        self.batch_pos_var = tk.StringVar(value="Bottom-Right")
        ttk.Combobox(p, textvariable=self.batch_pos_var,
                     values=list(WatermarkEngine.POSITIONS.keys()),
                     state="readonly", width=16).pack(fill=tk.X)

        ttk.Label(p, text="Scale (%):").pack(anchor="w", pady=(6, 0))
        self.batch_scale_var = tk.IntVar(value=25)
        ttk.Scale(p, from_=5, to=80, variable=self.batch_scale_var,
                  orient=tk.HORIZONTAL).pack(fill=tk.X)

        ttk.Button(top, text="⚡  RUN BATCH", style="Accent.TButton",
                   command=self._run_batch).pack(side=tk.LEFT, padx=20, pady=20)

        # File list
        list_frame = ttk.LabelFrame(parent, text="Image Queue", padding=6)
        list_frame.pack(fill=tk.BOTH, expand=True, padx=12, pady=4)

        cols = ("File", "Resolution", "Status", "Time (ms)")
        self.batch_tree = ttk.Treeview(list_frame, columns=cols,
                                       show="headings", height=12)
        for c in cols:
            self.batch_tree.heading(c, text=c)
            self.batch_tree.column(c, width=200 if c == "File" else 120, anchor="center")
        vsb = ttk.Scrollbar(list_frame, orient="vertical",
                            command=self.batch_tree.yview)
        self.batch_tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        self.batch_tree.pack(fill=tk.BOTH, expand=True)

        self.batch_outdir = None

    # ═══════════════════════════════════════════════════════════════════════════
    #  TAB 3 — Text Watermark
    # ═══════════════════════════════════════════════════════════════════════════
    def _build_text_tab(self, parent):
        ctrl = ttk.LabelFrame(parent, text="Text Watermark Settings", padding=10)
        ctrl.pack(fill=tk.X, padx=12, pady=8)

        ttk.Label(ctrl, text="Watermark Text:").grid(row=0, column=0, sticky="w", pady=4)
        self.text_var = tk.StringVar(value="© Copyright 2025")
        ttk.Entry(ctrl, textvariable=self.text_var, width=35,
                  font=("Consolas", 11)).grid(row=0, column=1, padx=8)

        ttk.Label(ctrl, text="Font Size:").grid(row=1, column=0, sticky="w", pady=4)
        self.fontsize_var = tk.IntVar(value=40)
        ttk.Spinbox(ctrl, from_=12, to=120, textvariable=self.fontsize_var,
                    width=8).grid(row=1, column=1, sticky="w", padx=8)

        ttk.Label(ctrl, text="Text Color (R G B):").grid(row=2, column=0, sticky="w", pady=4)
        color_f = ttk.Frame(ctrl)
        color_f.grid(row=2, column=1, sticky="w", padx=8)
        self.r_var = tk.IntVar(value=255)
        self.g_var = tk.IntVar(value=255)
        self.b_var = tk.IntVar(value=255)
        for i, (label, var) in enumerate([("R", self.r_var), ("G", self.g_var), ("B", self.b_var)]):
            ttk.Label(color_f, text=label, foreground="#e94560").grid(row=0, column=i*2)
            ttk.Spinbox(color_f, from_=0, to=255, textvariable=var,
                        width=5).grid(row=0, column=i*2+1, padx=4)

        ttk.Label(ctrl, text="Alpha (α):").grid(row=3, column=0, sticky="w", pady=4)
        self.text_alpha_var = tk.DoubleVar(value=0.6)
        self.text_alpha_lbl = ttk.Label(ctrl, text="0.60",
                                        foreground="#e94560", font=("Consolas", 10, "bold"))
        self.text_alpha_lbl.grid(row=3, column=2)
        ttk.Scale(ctrl, from_=0.0, to=1.0, variable=self.text_alpha_var,
                  orient=tk.HORIZONTAL, length=200,
                  command=lambda v: self.text_alpha_lbl.config(
                      text=f"{float(v):.2f}")).grid(row=3, column=1, padx=8)

        btn_f = ttk.Frame(parent)
        btn_f.pack(pady=8)
        ttk.Button(btn_f, text="📂  Load Image",
                   command=self._load_original).pack(side=tk.LEFT, padx=6)
        ttk.Button(btn_f, text="▶  APPLY TEXT WATERMARK",
                   style="Accent.TButton",
                   command=self._apply_text_watermark).pack(side=tk.LEFT, padx=6)
        ttk.Button(btn_f, text="💾  Save",
                   command=self._save_result).pack(side=tk.LEFT, padx=6)

        # Preview canvas
        prev_lf = ttk.LabelFrame(parent, text="Preview", padding=6)
        prev_lf.pack(fill=tk.BOTH, expand=True, padx=12, pady=6)
        self.text_canvas = tk.Canvas(prev_lf, bg="#16213e",
                                     highlightthickness=1, highlightbackground="#0f3460")
        self.text_canvas.pack(fill=tk.BOTH, expand=True)
        self._text_photo = None

    # ═══════════════════════════════════════════════════════════════════════════
    #  TAB 4 — Alpha Comparison
    # ═══════════════════════════════════════════════════════════════════════════
    def _build_compare_tab(self, parent):
        ctrl = ttk.Frame(parent)
        ctrl.pack(fill=tk.X, padx=12, pady=8)

        ttk.Button(ctrl, text="📂  Load Original Image",
                   command=self._load_original).pack(side=tk.LEFT, padx=4)
        ttk.Button(ctrl, text="🖼  Load Watermark",
                   command=self._load_watermark).pack(side=tk.LEFT, padx=4)
        ttk.Button(ctrl, text="▶  GENERATE COMPARISON",
                   style="Accent.TButton",
                   command=self._run_comparison).pack(side=tk.LEFT, padx=12)
        ttk.Button(ctrl, text="💾  Save All 3",
                   command=self._save_comparison).pack(side=tk.LEFT, padx=4)

        lf = ttk.LabelFrame(parent, text="α = 0.2  |  α = 0.5  |  α = 0.8", padding=6)
        lf.pack(fill=tk.BOTH, expand=True, padx=12, pady=4)

        self.cmp_canvases = []
        self.cmp_photos   = []
        self._cmp_results = {}
        labels = ["α = 0.2  (Subtle)", "α = 0.5  (Medium)", "α = 0.8  (Strong)"]
        for i, lbl in enumerate(labels):
            f = tk.Frame(lf, bg="#1a1a2e")
            f.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=4)
            tk.Label(f, text=lbl, bg="#1a1a2e", fg="#e94560",
                     font=("Consolas", 9, "bold")).pack()
            c = tk.Canvas(f, bg="#16213e",
                          highlightthickness=1, highlightbackground="#0f3460")
            c.pack(fill=tk.BOTH, expand=True, pady=4)
            self.cmp_canvases.append(c)
            self.cmp_photos.append(None)

    # ═══════════════════════════════════════════════════════════════════════════
    #  TAB 5 — Performance
    # ═══════════════════════════════════════════════════════════════════════════
    def _build_perf_tab(self, parent):
        ctrl = ttk.Frame(parent)
        ctrl.pack(fill=tk.X, padx=12, pady=8)

        ttk.Button(ctrl, text="📂  Load Image",
                   command=self._load_original).pack(side=tk.LEFT, padx=4)
        ttk.Button(ctrl, text="🖼  Load Watermark",
                   command=self._load_watermark).pack(side=tk.LEFT, padx=4)
        ttk.Button(ctrl, text="▶  RUN PERFORMANCE TEST",
                   style="Accent.TButton",
                   command=self._run_perf_test).pack(side=tk.LEFT, padx=12)
        ttk.Button(ctrl, text="🗑  Clear",
                   command=lambda: self.perf_text.delete("1.0", tk.END)).pack(side=tk.LEFT)

        lf = ttk.LabelFrame(parent, text="Performance Report", padding=8)
        lf.pack(fill=tk.BOTH, expand=True, padx=12, pady=4)

        self.perf_text = scrolledtext.ScrolledText(
            lf, bg="#0d0d1a", fg="#00ff88", font=("Consolas", 10),
            insertbackground="#00ff88", wrap=tk.WORD
        )
        self.perf_text.pack(fill=tk.BOTH, expand=True)

    # ═══════════════════════════════════════════════════════════════════════════
    #  TAB 6 — Algorithm Info
    # ═══════════════════════════════════════════════════════════════════════════
    def _build_info_tab(self, parent):
        lf = ttk.LabelFrame(parent, text="Algorithm Design & Analysis", padding=12)
        lf.pack(fill=tk.BOTH, expand=True, padx=12, pady=8)

        info = scrolledtext.ScrolledText(
            lf, bg="#0d0d1a", fg="#a8dadc", font=("Consolas", 10),
            wrap=tk.WORD
        )
        info.pack(fill=tk.BOTH, expand=True)
        info.insert("1.0", ALGO_INFO)
        info.configure(state="disabled")

    # ═══════════════════════════════════════════════════════════════════════════
    #  CALLBACKS
    # ═══════════════════════════════════════════════════════════════════════════

    def _alpha_changed(self, val):
        self.alpha_lbl.config(text=f"α = {float(val):.2f}")

    def _scale_changed(self, val):
        self.scale_lbl.config(text=f"{int(float(val))}%")

    def _load_original(self):
        path = filedialog.askopenfilename(
            title="Select Image",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp *.gif *.tiff *.webp"),
                       ("All", "*.*")]
        )
        if not path:
            return
        try:
            self.orig_img = Image.open(path).convert("RGB")
            self.orig_label.config(
                text=f"{Path(path).name}  ({self.orig_img.width}×{self.orig_img.height})",
                foreground="#00ff88"
            )
            self._show_on_canvas(self.orig_canvas, self.orig_img)
            self.status_var.set(f"Loaded: {Path(path).name}")
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def _load_watermark(self):
        path = filedialog.askopenfilename(
            title="Select Watermark (PNG recommended)",
            filetypes=[("PNG", "*.png"), ("Images", "*.jpg *.jpeg *.bmp"), ("All", "*.*")]
        )
        if not path:
            return
        try:
            self.wm_img = Image.open(path).convert("RGBA")
            self.wm_label.config(
                text=f"{Path(path).name}  ({self.wm_img.width}×{self.wm_img.height})",
                foreground="#00ff88"
            )
            self.status_var.set(f"Watermark loaded: {Path(path).name}")
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def _apply_single(self):
        if not self.orig_img:
            messagebox.showwarning("No Image", "Please load an original image first.")
            return
        if not self.wm_img:
            messagebox.showwarning("No Watermark", "Please load a watermark image first.")
            return
        alpha    = self.alpha_var.get()
        position = WatermarkEngine.POSITIONS[self.pos_var.get()]
        scale    = self.scale_var.get()
        region   = self.region_var.get()

        self.status_var.set("Processing…")
        self.update()

        result, ms, ops = self.engine.apply_watermark(
            self.orig_img, self.wm_img, alpha, position, scale, region
        )
        self.result_img = result

        mode_str = f"O(w×h) Region-Only" if region else f"O(N×M) Full Image"
        self.info_var.set(
            f"α={alpha:.2f}  |  {self.pos_var.get()}  |  Scale={scale}%  |  "
            f"{mode_str}  |  {ops:,} px  |  {ms:.1f} ms"
        )
        self._show_on_canvas(self.result_canvas, result)
        self.status_var.set(f"Done — {ms:.1f} ms  |  {ops:,} pixels processed")

    def _apply_text_watermark(self):
        if not self.orig_img:
            messagebox.showwarning("No Image", "Please load an original image first.")
            return
        text     = self.text_var.get().strip() or "© Watermark"
        fsize    = self.fontsize_var.get()
        color    = (self.r_var.get(), self.g_var.get(), self.b_var.get())
        alpha    = self.text_alpha_var.get()

        text_wm = WatermarkEngine.make_text_watermark(text, self.orig_img.size, fsize, color)
        result, ms, _ = self.engine.apply_watermark(
            self.orig_img, text_wm, alpha, "center", 100, region_only=True
        )
        self.result_img = result
        self._show_on_canvas(self.text_canvas, result)
        self.status_var.set(f"Text watermark applied — {ms:.1f} ms")

    def _save_result(self):
        if not self.result_img:
            messagebox.showwarning("Nothing to save", "Apply a watermark first.")
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".png",
            filetypes=[("PNG", "*.png"), ("JPEG", "*.jpg"), ("All", "*.*")]
        )
        if path:
            self.result_img.save(path)
            self.status_var.set(f"Saved: {Path(path).name}")

    def _run_comparison(self):
        if not self.orig_img or not self.wm_img:
            messagebox.showwarning("Missing", "Load both original image and watermark.")
            return
        position = "bottom_right"
        self._cmp_results = self.engine.alpha_comparison(
            self.orig_img, self.wm_img, position, 25
        )
        for i, (alpha, (img, ms)) in enumerate(sorted(self._cmp_results.items())):
            self._show_on_canvas(self.cmp_canvases[i], img)
        self.status_var.set("Alpha comparison generated (0.2 / 0.5 / 0.8)")

    def _save_comparison(self):
        if not self._cmp_results:
            messagebox.showwarning("Nothing", "Generate comparison first.")
            return
        outdir = filedialog.askdirectory(title="Choose Output Directory")
        if not outdir:
            return
        for alpha, (img, _) in self._cmp_results.items():
            img.save(os.path.join(outdir, f"watermarked_alpha_{alpha:.1f}.png"))
        messagebox.showinfo("Saved", f"3 images saved to:\n{outdir}")

    # ── Batch callbacks ───────────────────────────────────────────────────────
    def _batch_add(self):
        paths = filedialog.askopenfilenames(
            title="Select Images",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp *.tiff"), ("All", "*.*")]
        )
        for p in paths:
            if p not in self.batch_images:
                self.batch_images.append(p)
                try:
                    img = Image.open(p)
                    res = f"{img.width}×{img.height}"
                except Exception:
                    res = "?"
                self.batch_tree.insert("", "end",
                                       values=(Path(p).name, res, "Queued", "-"))

    def _batch_clear(self):
        self.batch_images.clear()
        for row in self.batch_tree.get_children():
            self.batch_tree.delete(row)

    def _batch_set_outdir(self):
        self.batch_outdir = filedialog.askdirectory(title="Output Directory")
        if self.batch_outdir:
            self.batch_outdir_lbl.config(text=self.batch_outdir, foreground="#00ff88")

    def _run_batch(self):
        if not self.batch_images:
            messagebox.showwarning("No Files", "Add images to the queue first.")
            return
        if not self.wm_img:
            messagebox.showwarning("No Watermark", "Load a watermark image first.")
            return
        if not self.batch_outdir:
            messagebox.showwarning("No Output", "Set an output folder first.")
            return

        alpha    = self.batch_alpha_var.get()
        position = WatermarkEngine.POSITIONS[self.batch_pos_var.get()]
        scale    = int(self.batch_scale_var.get())
        rows     = self.batch_tree.get_children()

        def progress_cb(done, total, name, ms):
            pct = done / total * 100
            self.progress_var.set(pct)
            self.status_var.set(f"Batch: {done}/{total}  —  {name}  ({ms:.1f} ms)")
            if done - 1 < len(rows):
                self.batch_tree.set(rows[done - 1], "Status", "✓ Done")
                self.batch_tree.set(rows[done - 1], "Time (ms)", f"{ms:.1f}")
            self.update()

        def worker():
            self.engine.batch_process(
                self.batch_images, self.wm_img, alpha, position,
                scale, self.batch_outdir, progress_cb
            )
            self.progress_var.set(100)
            self.status_var.set(f"Batch complete — {len(self.batch_images)} images saved to {self.batch_outdir}")
            messagebox.showinfo("Batch Done",
                                f"{len(self.batch_images)} images watermarked.\nSaved to: {self.batch_outdir}")

        threading.Thread(target=worker, daemon=True).start()

    # ── Performance test ──────────────────────────────────────────────────────
    def _run_perf_test(self):
        if not self.orig_img or not self.wm_img:
            messagebox.showwarning("Missing", "Load both original and watermark images first.")
            return

        self.perf_text.delete("1.0", tk.END)
        self.perf_text.insert(tk.END, PERF_HEADER)
        self.update()

        N, M = self.orig_img.height, self.orig_img.width
        ww = int(min(N, M) * 0.25)
        wh = int(ww * self.wm_img.height / self.wm_img.width)

        results = []
        for mode_name, region_only in [("Full Image O(N×M)", False),
                                        ("Region-Only O(w×h)", True)]:
            times = []
            for run in range(5):
                _, ms, ops = self.engine.apply_watermark(
                    self.orig_img, self.wm_img, 0.5,
                    "bottom_right", 25, region_only
                )
                times.append(ms)
            avg = sum(times) / len(times)
            mn, mx = min(times), max(times)
            ops_count = (ww * wh) if region_only else (N * M)
            complexity = f"O(w×h) = O({ww}×{wh}) = {ww*wh:,}" if region_only \
                         else f"O(N×M) = O({N}×{M}) = {N*M:,}"
            results.append((mode_name, avg, mn, mx, ops_count, complexity))

        report = f"""
{'─'*60}
 IMAGE          : {N}×{M} px  ({N*M:,} total pixels)
 WATERMARK      : ~{ww}×{wh} px  ({ww*wh:,} pixels)
 RUNS PER MODE  : 5
{'─'*60}

"""
        for name, avg, mn, mx, ops, cpx in results:
            report += f" ▶ {name}\n"
            report += f"   Complexity : {cpx}\n"
            report += f"   Avg Time   : {avg:.2f} ms\n"
            report += f"   Min / Max  : {mn:.2f} / {mx:.2f} ms\n\n"

        speedup = results[0][1] / results[1][1] if results[1][1] > 0 else 1
        report += f"{'─'*60}\n"
        report += f" SPEEDUP (Region vs Full) : {speedup:.2f}×\n"
        report += f" KEY INSIGHT: Region-only is {speedup:.1f}× faster for small watermarks.\n"
        report += f"{'─'*60}\n"

        self.perf_text.insert(tk.END, report)
        self.status_var.set("Performance test complete.")

    # ── Canvas helper ─────────────────────────────────────────────────────────
    def _show_on_canvas(self, canvas, img):
        canvas.update_idletasks()
        cw = canvas.winfo_width()
        ch = canvas.winfo_height()
        if cw < 10 or ch < 10:
            cw, ch = 400, 300

        img_copy = img.copy()
        img_copy.thumbnail((cw, ch), Image.LANCZOS)
        photo = ImageTk.PhotoImage(img_copy)

        # Store to prevent GC
        if canvas is self.orig_canvas:
            self._orig_photo = photo
        elif canvas is self.result_canvas:
            self._result_photo = photo
        elif canvas is self.text_canvas:
            self._text_photo = photo
        else:
            # comparison canvases
            idx = self.cmp_canvases.index(canvas) if canvas in self.cmp_canvases else -1
            if idx >= 0:
                self.cmp_photos[idx] = photo

        canvas.delete("all")
        x = cw // 2
        y = ch // 2
        canvas.create_image(x, y, anchor=tk.CENTER, image=photo)


# ═══════════════════════════════════════════════════════════════════════════════
#  CONSTANTS — Algorithm info text
# ═══════════════════════════════════════════════════════════════════════════════

ALGO_INFO = """
╔══════════════════════════════════════════════════════════════════╗
║   VISIBLE DIGITAL WATERMARKING — Algorithm Design & Analysis     ║
╚══════════════════════════════════════════════════════════════════╝

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 WHAT IS IT?
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 Visible Digital Watermarking embeds a logo, text, or pattern
 directly onto a digital image. The watermark is perceivable to
 the human eye and clearly identifies ownership or source.

 Real-world uses:
   • Stock image websites (Shutterstock, Getty Images)
   • Photography copyright protection
   • News media & journalism
   • E-commerce product images
   • Document authentication
   • Social media content ownership

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 ALPHA BLENDING ALGORITHM
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 Formula:
   Output(x,y) = α × Watermark(x,y) + (1 – α) × Original(x,y)

 Steps:
   STEP 1 — Read Pixels
     Iterate over every pixel in the watermark region.

   STEP 2 — Apply Alpha
     For each pixel, calculate weighted combination using α ∈ [0,1].

   STEP 3 — Write Output
     Store blended pixel values into output image matrix.

 Alpha reference:
   α = 0.0  →  Invisible watermark
   α = 0.5  →  Semi-transparent (default)
   α = 1.0  →  Fully visible (opaque)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 COMPLEXITY ANALYSIS
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 ┌─────────────────────────┬──────────────────┬──────────────┐
 │ Mode                    │ Time Complexity  │ Space        │
 ├─────────────────────────┼──────────────────┼──────────────┤
 │ Full Image Processing   │ O(N × M)         │ O(N × M)     │
 │ Region-Only Processing  │ O(w × h)         │ O(N × M)     │
 └─────────────────────────┴──────────────────┴──────────────┘
 N = image height, M = image width
 w,h = watermark width and height

 KEY INSIGHT: Region-only processes just the watermark pixels,
 which is MUCH faster for small watermarks on large images.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 STEP-BY-STEP WORKFLOW
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 1. Input Images    — Load original image + watermark from disk
 2. Resize WM       — Scale watermark to desired size
 3. Select Position — Choose: corner, center, full-overlay
 4. Set Alpha       — Define transparency factor α ∈ [0.0, 1.0]
 5. Apply Blending  — Execute alpha blending pixel by pixel
 6. Save Output     — Export final watermarked image to file

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 FEATURES IMPLEMENTED
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 ✓ Adjustable Transparency   — α slider 0% to 100% opacity
 ✓ Multiple Positions        — Top-Left, Top-Right, Bottom-Left,
                               Bottom-Right, Center, Full-Overlay
 ✓ Watermark Scaling         — Auto/manual resize (5%–80%)
 ✓ Batch Processing          — Watermark many images at once
 ✓ Text Watermarking         — Custom text / copyright notice
 ✓ Output Comparison         — Side-by-side original vs output
 ✓ Alpha Comparison          — 0.2 / 0.5 / 0.8 three-way view
 ✓ Performance Report        — Execution time vs image resolution
 ✓ Region-Only Optimization  — O(w×h) vs full O(N×M)
 ✓ PNG/JPEG export

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 FUTURE SCOPE (from PPT)
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 👁  Invisible Watermarking — steganography techniques
 🎬  Video Watermarking — frame-by-frame processing
 ⚡  Real-Time GPU Processing — parallel CUDA acceleration
 🤖  AI-Powered Placement — ML for non-intrusive placement
 ☁   Cloud Integration — API-based scalable service

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 DAA ANGLE — This is a DAA project because:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
 • Pixel-by-pixel processing — core iterative algorithm design
 • Systematic matrix combination — two image matrices merged
 • Design choices: full vs region-only (optimization tradeoff)
 • Formal complexity analysis: O(N×M) vs O(w×h)
 • Blending precision & numerical stability considerations
"""

PERF_HEADER = """
╔══════════════════════════════════════════════════════════════╗
║   PERFORMANCE REPORT — Alpha Blending Watermark Algorithm    ║
╚══════════════════════════════════════════════════════════════╝
"""


# ═══════════════════════════════════════════════════════════════════════════════
#  ENTRY POINT
# ═══════════════════════════════════════════════════════════════════════════════

def check_dependencies():
    missing = []
    try:
        from PIL import Image
    except ImportError:
        missing.append("Pillow")
    try:
        import numpy
    except ImportError:
        missing.append("numpy")
    return missing


def main():
    missing = check_dependencies()
    if missing:
        import sys
        print(f"Missing dependencies: {', '.join(missing)}")
        print(f"Install with:  pip install {' '.join(missing)}")
        print("Then re-run the program.")
        sys.exit(1)

    app = WatermarkApp()
    app.mainloop()


if __name__ == "__main__":
    main()
