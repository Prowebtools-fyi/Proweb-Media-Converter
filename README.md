ProWeb Media Converter
I built this because most free media converters are either ancient, stuffed with malware, or make it impossible to actually use your GPU for encoding. This is a dedicated, high-performance batch converter that gives you full control over FFmpeg without having to touch the command line.

Why I built this (Features)
Full Hardware Support
If you have a modern GPU, you should be using it. The app supports dedicated hardware acceleration for NVIDIA (NVENC), AMD (AMF), and Intel (QSV). It maps the correct encoders automatically, so you can blast through 4K transcodes using your video card instead of maxing out your CPU.

Smart Format Detection
The app probes your files on import. If you drop a mix of video and audio files, it automatically enables or disables settings based on the file type. It won't let you try to "resize" an MP3 or "change the framerate" of a WAV file.

Modern Codec Support
Full support for H.264, H.265 (HEVC), and the new AV1 standard. Whether you are looking for maximum compatibility or the smallest possible file sizes for the web, the options are there.

Batch Processing with Real-time Logs
Drop a hundred files in, set your output folder, and hit start. The app gives you a live readout of the FFmpeg process (bitrate, speed, and frame count) so you aren't just staring at a static progress bar wondering if it crashed.

Clean, Modern UI
Built using CustomTkinter, it features a consistent dark-mode interface that fits right in on a modern Windows setup. No clunky Windows 95 buttons here.

Getting Started
This tool requires Python 3.x and a working installation of FFmpeg in your system path.

1. Install the Python dependencies:
The app will try to auto-install customtkinter on the first run, but it's better to do it manually:

Bash
pip install customtkinter
2. The Engine:
Make sure you have ffmpeg and ffprobe installed and added to your Windows System Path. If you can type ffmpeg in a command prompt and see a version number, you are good to go.

3. Fire it up:

Bash
python proweb_converter.py
What it looks like
(Insert your CustomTkinter UI screenshot here)

The "Don't be a jerk" Clause (Legal)
This is a conversion tool. What you do with it is your business. I do not track your files, I do not host your data, and the software works 100% offline. Use it for your own projects, backups, or creative work. Be smart.

License
Released under the MIT License. Use it, tweak it, share it.
