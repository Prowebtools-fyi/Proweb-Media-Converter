import os
import sys
import json
import threading
import subprocess
import platform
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
        "codec": "H.265",
        "gpu_mode": "CPU (Software)",
        "resolution": "Original",
        "fps": "Auto",
        "audio_bitrate": "auto",
        "video_bitrate": "Auto"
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
        try:
            cmd = ['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                   '-show_streams', '-of', 'json', input_file]
            info = json.loads(subprocess.check_output(cmd, timeout=10,
                              stderr=subprocess.DEVNULL).decode('utf-8', errors='replace'))
            has_video = any(s['codec_type'] == 'video' for s in info['streams'])
            has_audio = any(s['codec_type'] == 'audio' for s in info['streams'])
            duration = float(info.get('format', {}).get('duration', 0))
            return has_video, has_audio, duration
        except:
            return False, False, 0

    def get_video_bitrate(self, input_file):
        """Returns the video stream bitrate in kbps."""
        try:
            cmd = ['ffprobe', '-v', 'error', '-select_streams', 'v:0',
                   '-show_entries', 'stream=bit_rate', '-of', 'json', input_file]
            info = json.loads(subprocess.check_output(cmd, timeout=10,
                              stderr=subprocess.DEVNULL).decode('utf-8', errors='replace'))
            bitrate = info['streams'][0].get('bit_rate')
            return int(bitrate) // 1000 if bitrate else None
        except:
            return None

    def get_extended_metadata(self, input_file):
        """Fetches all specific original metadata for display in the log."""
        try:
            cmd = ['ffprobe', '-v', 'error', '-show_format', '-show_streams',
                   '-of', 'json', input_file]
            info = json.loads(subprocess.check_output(cmd, timeout=10,
                              stderr=subprocess.DEVNULL).decode('utf-8', errors='replace'))

            format_info = info.get('format', {})
            streams = info.get('streams', [])

            v_stream = next((s for s in streams if s.get('codec_type') == 'video'), None)
            a_stream = next((s for s in streams if s.get('codec_type') == 'audio'), None)

            meta = {}
            meta["Container"] = format_info.get('format_name', 'Unknown').upper()

            overall_bitrate = format_info.get('bit_rate')

            if v_stream:
                meta["Video Codec"] = v_stream.get('codec_name', 'Unknown').upper()
                meta["Resolution"] = f"{v_stream.get('width', '?')}x{v_stream.get('height', '?')}"

                fps_str = v_stream.get('r_frame_rate', '0/0')
                if '/' in fps_str:
                    num, den = fps_str.split('/')
                    if int(den) > 0:
                        meta["Framerate"] = f"{round(int(num) / int(den), 2)} FPS"
                    else:
                        meta["Framerate"] = "Unknown"
                else:
                    meta["Framerate"] = fps_str

                v_bitrate = v_stream.get('bit_rate') or overall_bitrate
                if v_bitrate:
                    meta["Bitrate (Quality)"] = f"{int(v_bitrate) // 1000} kbps"
                else:
                    meta["Bitrate (Quality)"] = "Unknown"

            if a_stream:
                meta["Audio Codec"] = a_stream.get('codec_name', 'Unknown').upper()

            return meta
        except Exception as e:
            return {"Error": "Could not read metadata successfully."}

    def build_command(self, input_file, output_file, codec, mode, res, fps,
                      a_bit, is_video, v_bit, has_audio=True):
        # -nostdin blocks waiting on input; -hide_banner reduces noise
        cmd = ["ffmpeg", "-y", "-nostdin", "-hide_banner", "-i", input_file]
        ext = os.path.splitext(output_file)[1].lower()

        if is_video:
            # FIX 1: WebM only supports VP9/AV1 — remap incompatible codecs
            effective_codec = codec
            if ext == ".webm" and codec in ("H.264", "H.265"):
                effective_codec = "AV1"

            # FIX 2: Use explicit stream mapping so correct tracks are always picked.
            # MKV: copy all streams including subtitles.
            # Others: map video + optional audio (-map 0:a? = skip if absent), strip subs.
            if ext == ".mkv":
                cmd += ["-map", "0", "-c:s", "copy"]
            else:
                cmd += ["-map", "0:v:0", "-map", "0:a?", "-sn"]

            # Hardware acceleration
            if mode == "Nvidia (NVENC)":
                cmd.insert(1, "-hwaccel"); cmd.insert(2, "cuda")
            elif mode == "AMD (AMF)":
                cmd.insert(1, "-hwaccel"); cmd.insert(2, "d3d11va")
            elif mode == "Intel (QSV)":
                cmd.insert(1, "-hwaccel"); cmd.insert(2, "qsv")

            v_map = {
                "Nvidia (NVENC)": {"H.264": "h264_nvenc", "H.265": "hevc_nvenc", "AV1": "av1_nvenc"},
                "AMD (AMF)":      {"H.264": "h264_amf",   "H.265": "hevc_amf",   "AV1": "av1_amf"},
                "Intel (QSV)":    {"H.264": "h264_qsv",   "H.265": "hevc_qsv",   "AV1": "av1_qsv"},
                "CPU (Software)": {"H.264": "libx264",     "H.265": "libx265",    "AV1": "libaom-av1"}
            }
            encoder = v_map.get(mode, v_map["CPU (Software)"]).get(effective_codec, "libx264")
            cmd += ["-c:v", encoder]

            # FIX 3: libaom-av1 is unusably slow without speed flags; also use CRF mode
            # when no manual bitrate is set (much better quality/size trade-off)
            if encoder == "libaom-av1":
                cmd += ["-cpu-used", "8", "-row-mt", "1"]
                if v_bit == "Auto":
                    cmd += ["-crf", "35", "-b:v", "0"]
            
            if v_bit != "Auto":
                cmd += ["-b:v", v_bit, "-maxrate", v_bit, "-bufsize", "2M"]

            if fps != "Auto":
                cmd += ["-r", str(fps)]
            if res != "Original":
                cmd += ["-vf", f"scale=-2:{res.replace('p', '')}"]
            cmd += ["-pix_fmt", "yuv420p"]

            # FIX 4: Only add audio args when the source actually has an audio stream
            if has_audio:
                if ext == ".webm":
                    a_encoder = "libopus"
                else:
                    a_encoder = {
                        ".mp3": "libmp3lame",
                        ".wav": "pcm_s16le",
                        ".ogg": "libvorbis",
                        ".m4a": "aac",
                    }.get(ext, "aac")
                # FIX 5: pcm_s16le (WAV) does not accept -b:a — omit it
                if a_encoder == "pcm_s16le":
                    cmd += ["-c:a", a_encoder]
                else:
                    cmd += ["-c:a", a_encoder, "-b:a", a_bit if a_bit != "Auto" else "192k"]
            else:
                cmd += ["-an"]

        else:
            # Audio-only output
            cmd += ["-vn"]
            a_encoder = {
                ".mp3":  "libmp3lame",
                ".wav":  "pcm_s16le",
                ".ogg":  "libvorbis",
                ".m4a":  "aac",
                ".webm": "libopus",
            }.get(ext, "aac")
            # FIX 5 (audio branch): skip -b:a for WAV/PCM
            if a_encoder == "pcm_s16le":
                cmd += ["-c:a", a_encoder]
            else:
                cmd += ["-c:a", a_encoder, "-b:a", a_bit if a_bit != "Auto" else "192k"]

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

        icon_path = "icon.ico"
        if os.path.exists(icon_path):
            self.iconbitmap(icon_path)
            if platform.system() == "Windows":
                import ctypes
                myappid = 'proweb.mediaconverter.1.0'
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)

    def build_ui(self):
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=1)

        sidebar = ctk.CTkFrame(self, width=200, corner_radius=0)
        sidebar.grid(row=0, column=0, sticky="nsew")
        ctk.CTkLabel(sidebar, text="CONTROLS", font=("Arial", 16, "bold")).pack(pady=20)
        ctk.CTkButton(sidebar, text="Import Media", command=self.select_files).pack(pady=10, padx=20)
        ctk.CTkButton(sidebar, text="Output Folder", command=self.select_output).pack(pady=10, padx=20)

        self.start_btn = ctk.CTkButton(sidebar, text="START", fg_color="#2fa572",
                                       command=self.start, state="disabled")
        self.start_btn.pack(pady=(50, 10), padx=20)
        self.stop_btn = ctk.CTkButton(sidebar, text="STOP", fg_color="#d35b5b",
                                      command=self.stop_conversion, state="disabled")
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
        self.v_container_menu = ctk.CTkOptionMenu(
            s_frame, values=["MKV", "MP4", "WEBM", "MOV"], variable=self.v_container)
        self.v_container_menu.grid(row=2, column=0, **g_cfg)

        self.codec = ctk.StringVar(value=self.settings["codec"])
        self.codec_menu = ctk.CTkOptionMenu(
            s_frame, values=["AV1", "H.265", "H.264"], variable=self.codec)
        self.codec_menu.grid(row=2, column=1, **g_cfg)

        self.gpu_mode = ctk.StringVar(value=self.settings["gpu_mode"])
        self.gpu_menu = ctk.CTkOptionMenu(
            s_frame,
            values=["CPU (Software)", "Nvidia (NVENC)", "AMD (AMF)", "Intel (QSV)"],
            variable=self.gpu_mode)
        self.gpu_menu.grid(row=2, column=2, **g_cfg)

        self.res = ctk.StringVar(value=self.settings["resolution"])
        self.res_menu = ctk.CTkOptionMenu(
            s_frame, values=["Original", "2160p", "1080p", "720p", "480p"], variable=self.res)
        self.res_menu.grid(row=4, column=0, **g_cfg)

        self.fps = ctk.StringVar(value=self.settings["fps"])
        self.fps_menu = ctk.CTkOptionMenu(
            s_frame, values=["Auto", "60", "30", "24"], variable=self.fps)
        self.fps_menu.grid(row=4, column=1, **g_cfg)

        self.v_bitrate_var = ctk.StringVar(value="Auto")
        self.v_bitrate_menu = ctk.CTkOptionMenu(
            s_frame, values=["Auto", "12M", "8M", "4M", "2M", "1M", "500k"],
            variable=self.v_bitrate_var)
        self.v_bitrate_menu.grid(row=4, column=2, **g_cfg)

        # --- AUDIO SECTION ---
        self.a_header = ctk.CTkLabel(s_frame, text="2. AUDIO SETTINGS", font=("Arial", 14, "bold"))
        self.a_header.grid(row=5, column=0, columnspan=3, padx=15, pady=(25, 10), sticky="w")
        self.a_container = ctk.StringVar(value=self.settings["a_container"])
        ctk.CTkOptionMenu(s_frame, values=["MP3", "WAV", "OGG", "M4A"],
                          variable=self.a_container).grid(row=7, column=0, **g_cfg)
        self.audio_bitrate = ctk.StringVar(value=self.settings["audio_bitrate"])
        ctk.CTkOptionMenu(s_frame, values=["Auto", "320k", "192k", "128k"],
                          variable=self.audio_bitrate).grid(row=7, column=1, **g_cfg)

        self.log_box = ctk.CTkTextbox(main_frame, height=400, font=("Consolas", 11),
                                      text_color="#00FF00")
        self.log_box.pack(fill="both", expand=True, pady=10)

        self.progress = ctk.CTkProgressBar(main_frame, height=20)
        self.progress.pack(fill="x")
        self.progress.set(0)

        self.v_widgets = [self.v_container_menu, self.codec_menu, self.gpu_menu,
                          self.res_menu, self.fps_menu, self.v_bitrate_menu]

    def lock_ui(self):
        for w in self.v_widgets: w.configure(state="disabled")
        self.v_header.configure(text_color="gray40")

    def select_files(self):
        files = filedialog.askopenfilenames()
        if files:
            self.files = list(files)
            v_count = 0
            min_bit = float('inf')

            self.log(f"--- {len(self.files)} Files Selected ---")

            for f in self.files:
                v, a, _ = self.processor.get_file_info(f)
                if v:
                    v_count += 1
                    b = self.processor.get_video_bitrate(f)
                    if b and b < min_bit: min_bit = b

                filename = os.path.basename(f)
                meta = self.processor.get_extended_metadata(f)
                self.log(f"Original Metadata: {filename}")
                for key, value in meta.items():
                    self.log(f"  - {key}: {value}")
                self.log("-" * 30)

            if v_count > 0 and min_bit != float('inf'):
                target = f"{min_bit}k"
                if target not in self.v_bitrate_menu.cget("values"):
                    self.v_bitrate_menu.configure(
                        values=[target] + list(self.v_bitrate_menu.cget("values")))
                self.v_bitrate_var.set(target)
                self.log(f"Lowest video bitrate detected and set to: {target}")

            self.start_btn.configure(state="normal")
            if v_count > 0:
                for w in self.v_widgets: w.configure(state="normal")
                self.v_header.configure(text_color="white")

    def log(self, msg):
        self.after(0, lambda: (
            self.log_box.insert("end", f"> {msg}\n"),
            self.log_box.see("end")
        ))

    def select_output(self):
        f = filedialog.askdirectory()
        if f: self.settings["output_folder"] = f

    def stop_conversion(self):
        if self.current_process: self.current_process.terminate()

    def start(self):
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.progress.set(0)
        threading.Thread(target=self.run_batch, daemon=True).start()

    def run_batch(self):
        out_dir = self.settings["output_folder"]
        v_bit = self.v_bitrate_var.get()

        for i, f_path in enumerate(self.files):
            # FIX 6: Pass has_audio so build_command knows whether to add -an or audio args
            has_v, has_a, duration = self.processor.get_file_info(f_path)
            ext = self.v_container.get().lower() if has_v else self.a_container.get().lower()
            output = os.path.join(out_dir, f"{Path(f_path).stem}_PRO.{ext}")

            cmd = self.processor.build_command(
                f_path, output,
                self.codec.get(), self.gpu_mode.get(),
                self.res.get(), self.fps.get(),
                self.audio_bitrate.get(),
                has_v, v_bit,
                has_a          # pass has_audio to build_command
            )

            self.log(f"Starting conversion: {os.path.basename(f_path)}")

            # FIX 7: Use encoding + errors='replace' instead of universal_newlines so that
            # non-UTF-8 bytes in FFmpeg output (e.g. special chars in filenames) never
            # crash the progress reader
            self.current_process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                encoding='utf-8',
                errors='replace',
                creationflags=0x08000000 if platform.system() == "Windows" else 0
            )

            for line in self.current_process.stdout:
                if "out_time_ms=" in line:
                    try:
                        time_s = int(line.split('=')[1]) / 1000000
                        if duration > 0:
                            progress_val = (i + (time_s / duration)) / len(self.files)
                            self.after(0, lambda v=progress_val: self.progress.set(v))
                    except: pass

            self.current_process.wait()

        self.log("Batch complete!")
        self.after(0, lambda: (
            self.progress.set(1),
            self.start_btn.configure(state="normal"),
            self.stop_btn.configure(state="disabled")
        ))


if __name__ == "__main__":
    app = Converter()
    app.mainloop()
