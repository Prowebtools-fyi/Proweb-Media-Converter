import os
import sys
import json
import threading
import subprocess
import platform
import re
from pathlib import Path
import tkinter as tk
from tkinter import filedialog

# ---------- AUTO INSTALL ----------
def ensure_dependencies():
    try:
        import customtkinter
    except ImportError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "customtkinter"])

ensure_dependencies()
import customtkinter as ctk

# ---------- CONFIG & DEFAULTS ----------
CONFIG_FILE = Path.home() / ".ProWeb_Media_Converter.json"

def load_settings():
    default = {
        "output_folder": str(Path.home() / "Downloads"),
        "v_container": "MKV",
        "a_container": "MP3",
        "codec": "AV1",
        "gpu_mode": "CPU (Software)",
        "resolution": "Original",
        "fps": "Auto",
        "audio_bitrate": "192k"
    }
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r") as f:
                return {**default, **json.load(f)}
        except: pass
    return default

# ---------- MEDIA CORE ----------
class MediaProcessor:
    def get_file_info(self, input_file):
        """Probes file to detect streams and duration."""
        try:
            cmd = ['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-show_streams', '-of', 'json', input_file]
            info = json.loads(subprocess.check_output(cmd).decode())
            has_video = any(s['codec_type'] == 'video' for s in info['streams'])
            has_audio = any(s['codec_type'] == 'audio' for s in info['streams'])
            duration = float(info.get('format', {}).get('duration', 0))
            return has_video, has_audio, duration
        except:
            return False, False, 0

    def build_command(self, input_file, output_file, codec, mode, res, fps, bitrate, is_video_task):
        cmd = ["ffmpeg", "-y", "-hide_banner", "-i", input_file]
        
        if is_video_task:
            # Hardware Acceleration placement (before -i is also possible, but here for stability)
            if mode == "Nvidia (NVENC)": cmd.insert(1, "-hwaccel") ; cmd.insert(2, "cuda")
            elif mode == "AMD (AMF)": cmd.insert(1, "-hwaccel") ; cmd.insert(2, "d3d11va")
            elif mode == "Intel (QSV)": cmd.insert(1, "-hwaccel") ; cmd.insert(2, "qsv")

            v_map = {
                "Nvidia (NVENC)": {"H.264": "h264_nvenc", "H.265": "hevc_nvenc", "AV1": "av1_nvenc"},
                "AMD (AMF)": {"H.264": "h264_amf", "H.265": "hevc_amf", "AV1": "av1_amf"},
                "Intel (QSV)": {"H.264": "h264_qsv", "H.265": "hevc_qsv", "AV1": "av1_qsv"},
                "CPU (Software)": {"H.264": "libx264", "H.265": "libx265", "AV1": "libaom-av1"}
            }
            encoder = v_map.get(mode, v_map["CPU (Software)"]).get(codec, "libx264")
            cmd += ["-c:v", encoder]
            
            if encoder == "libaom-av1":
                cmd += ["-cpu-used", "4", "-crf", "30"]

            if fps != "Auto": cmd += ["-r", str(fps)]
            if res != "Original": cmd += ["-vf", f"scale=-2:{res.replace('p','')}"]
            cmd += ["-pix_fmt", "yuv420p"]
        else:
            cmd += ["-vn"]

        ext = os.path.splitext(output_file)[1].lower()
        if ext == ".webm":
            a_encoder = "libopus"
        else:
            a_map = {".mp3": "libmp3lame", ".wav": "pcm_s16le", ".ogg": "libvorbis", ".m4a": "aac"}
            a_encoder = a_map.get(ext, "aac")
            
        cmd += ["-c:a", a_encoder]
        if bitrate != "Auto": cmd += ["-b:a", bitrate]
        else: cmd += ["-b:a", "192k"]

        cmd += ["-progress", "pipe:1", output_file]
        return cmd

# ---------- GUI ----------
class Converter(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.processor = MediaProcessor()
        self.settings = load_settings()
        self.files = []
        self.current_process = None
        
        self.title("ProWeb Media Converter")
        self.geometry("1200x900")
        ctk.set_appearance_mode("dark")
        
        self.build_ui()
        self.lock_ui()

    def build_ui(self):
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        sidebar = ctk.CTkFrame(self, width=200, corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        
        ctk.CTkLabel(sidebar, text="CONTROLS", font=("Arial", 16, "bold")).pack(pady=20)
        ctk.CTkButton(sidebar, text="Import Media", command=self.select_files).pack(pady=10, padx=20)
        ctk.CTkButton(sidebar, text="Output Folder", command=self.select_output).pack(pady=10, padx=20)
        
        self.start_btn = ctk.CTkButton(sidebar, text="START", fg_color="#2fa572", command=self.start, state="disabled")
        self.start_btn.pack(pady=(50, 10), padx=20)
        self.stop_btn = ctk.CTkButton(sidebar, text="STOP", fg_color="#d35b5b", command=self.stop_conversion, state="disabled")
        self.stop_btn.pack(pady=10, padx=20)

        main_frame = ctk.CTkFrame(self, fg_color="transparent")
        main_frame.grid(row=0, column=1, sticky="nsew", padx=20, pady=20)

        s_frame = ctk.CTkFrame(main_frame)
        s_frame.pack(fill="x", pady=(0, 20))
        g_cfg = {'padx': 15, 'pady': 5, 'sticky': 'w'}

        # --- VIDEO SECTION ---
        self.v_header = ctk.CTkLabel(s_frame, text="1. VIDEO SETTINGS", font=("Arial", 14, "bold"))
        self.v_header.grid(row=0, column=0, columnspan=3, padx=15, pady=(10, 10), sticky="w")
        
        self.v_container = ctk.StringVar(value=self.settings["v_container"])
        self.v_container_menu = ctk.CTkOptionMenu(s_frame, values=["MKV", "MP4", "WEBM", "MOV"], variable=self.v_container)
        self.v_container_menu.grid(row=2, column=0, **g_cfg)

        self.codec = ctk.StringVar(value=self.settings["codec"])
        self.codec_menu = ctk.CTkOptionMenu(s_frame, values=["AV1", "H.265", "H.264"], variable=self.codec)
        self.codec_menu.grid(row=2, column=1, **g_cfg)

        self.gpu_mode = ctk.StringVar(value=self.settings["gpu_mode"])
        self.gpu_menu = ctk.CTkOptionMenu(s_frame, values=["CPU (Software)", "Nvidia (NVENC)", "AMD (AMF)", "Intel (QSV)"], variable=self.gpu_mode)
        self.gpu_menu.grid(row=2, column=2, **g_cfg)

        self.res = ctk.StringVar(value=self.settings["resolution"])
        res_opts = ["Original", "2160p", "1440p", "1080p", "720p", "480p", "360p", "240p", "144p"]
        self.res_menu = ctk.CTkOptionMenu(s_frame, values=res_opts, variable=self.res)
        self.res_menu.grid(row=4, column=0, **g_cfg)

        self.fps = ctk.StringVar(value=self.settings["fps"])
        fps_opts = ["Auto", "60", "55", "50", "45", "40", "35", "30", "25", "20", "15", "10", "5"]
        self.fps_menu = ctk.CTkOptionMenu(s_frame, values=fps_opts, variable=self.fps)
        self.fps_menu.grid(row=4, column=1, **g_cfg)

        # --- AUDIO SECTION ---
        self.a_header = ctk.CTkLabel(s_frame, text="2. AUDIO SETTINGS", font=("Arial", 14, "bold"))
        self.a_header.grid(row=5, column=0, columnspan=3, padx=15, pady=(25, 10), sticky="w")

        self.a_container = ctk.StringVar(value=self.settings["a_container"])
        self.a_container_menu = ctk.CTkOptionMenu(s_frame, values=["MP3", "WAV", "OGG", "M4A"], variable=self.a_container)
        self.a_container_menu.grid(row=7, column=0, **g_cfg)

        self.audio_bitrate = ctk.StringVar(value=self.settings["audio_bitrate"])
        self.audio_menu = ctk.CTkOptionMenu(s_frame, values=["Auto", "320k", "256k", "192k", "128k", "96k"], variable=self.audio_bitrate)
        self.audio_menu.grid(row=7, column=1, **g_cfg)

        self.log_box = ctk.CTkTextbox(main_frame, height=400, font=("Consolas", 11), text_color="#00FF00")
        self.log_box.pack(fill="both", expand=True, pady=10)
        self.progress = ctk.CTkProgressBar(main_frame, height=20)
        self.progress.pack(fill="x")
        self.progress.set(0)

        self.v_widgets = [self.v_container_menu, self.codec_menu, self.gpu_menu, self.res_menu, self.fps_menu]
        self.a_widgets = [self.a_container_menu, self.audio_menu]

    def lock_ui(self):
        for w in self.v_widgets + self.a_widgets: w.configure(state="disabled")
        self.v_header.configure(text_color="gray40")
        self.a_header.configure(text_color="gray40")

    def select_files(self):
        files = filedialog.askopenfilenames()
        if files:
            self.files = list(files)
            v_count, a_count = 0, 0
            for f in self.files:
                v, a, _ = self.processor.get_file_info(f)
                if v: v_count += 1
                elif a: a_count += 1
            
            self.log(f"--- Import Summary ---")
            self.log(f"Total: {len(self.files)} files.")
            if v_count > 0: self.log(f"VIDEO SELECTED: {v_count} files")
            if a_count > 0: self.log(f"AUDIO SELECTED: {a_count} files")
            
            self.start_btn.configure(state="normal")
            if v_count > 0:
                for w in self.v_widgets: w.configure(state="normal")
                self.v_header.configure(text_color="white")
            if a_count > 0 or v_count > 0:
                for w in self.a_widgets: w.configure(state="normal")
                self.a_header.configure(text_color="white")

    def log(self, msg):
        self.after(0, lambda: (self.log_box.insert("end", f"> {msg}\n"), self.log_box.see("end")))

    def select_output(self):
        f = filedialog.askdirectory()
        if f: self.settings["output_folder"] = f

    def stop_conversion(self):
        if self.current_process: self.current_process.terminate()

    def start(self):
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        threading.Thread(target=self.run_batch, daemon=True).start()

    def run_batch(self):
        out_dir = self.settings["output_folder"]
        for i, f_path in enumerate(self.files):
            has_v, _, duration = self.processor.get_file_info(f_path)
            is_video = has_v
            target_ext = self.v_container.get().lower() if is_video else self.a_container.get().lower()
            output = os.path.join(out_dir, f"{Path(f_path).stem}_PRO.{target_ext}")
            
            cmd = self.processor.build_command(f_path, output, self.codec.get(), self.gpu_mode.get(),
                                               self.res.get(), self.fps.get(), self.audio_bitrate.get(), is_video)

            self.log(f"\n[Task {i+1}/{len(self.files)}] Processing: {os.path.basename(f_path)}")
            
            self.current_process = subprocess.Popen(
                cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                universal_newlines=True, creationflags=0x08000000 if platform.system() == "Windows" else 0
            )

            for line in self.current_process.stdout:
                line = line.strip()
                if not line: continue
                
                if "out_time_ms=" in line:
                    try:
                        time_ms = int(line.split('=')[1]) / 1000000
                        if duration > 0:
                            file_prog = time_ms / duration
                            self.progress.set((i + file_prog) / len(self.files))
                    except: pass
                elif any(x in line for x in ["frame=", "fps=", "speed=", "bitrate="]):
                    self.log(line)

            self.current_process.wait()
            self.progress.set((i + 1) / len(self.files))

        self.log("\n--- Done ---")
        self.after(0, lambda: self.start_btn.configure(state="normal"))
        self.after(0, lambda: self.stop_btn.configure(state="disabled"))

if __name__ == "__main__":
    app = Converter()
    app.mainloop()
