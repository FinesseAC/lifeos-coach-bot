import os
import subprocess
import tempfile
import shutil
from pathlib import Path


def is_ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def convert_ogg_to_mp3(ogg_path: str) -> tuple[str | None, str | None]:
    if not is_ffmpeg_available():
        return None, "ffmpeg is not installed. Cannot process voice notes."
    
    try:
        mp3_path = ogg_path.replace(".ogg", ".mp3").replace(".oga", ".mp3")
        if not mp3_path.endswith(".mp3"):
            mp3_path = ogg_path + ".mp3"
        
        result = subprocess.run(
            ["ffmpeg", "-y", "-i", ogg_path, "-vn", "-ar", "16000", "-ac", "1", "-b:a", "64k", mp3_path],
            capture_output=True,
            text=True,
            timeout=60
        )
        
        if result.returncode != 0:
            return None, f"ffmpeg conversion failed: {result.stderr}"
        
        return mp3_path, None
    except subprocess.TimeoutExpired:
        return None, "Audio conversion timed out."
    except Exception as e:
        return None, f"Audio conversion error: {str(e)}"


def cleanup_temp_files(*paths: str) -> None:
    for path in paths:
        try:
            if path and os.path.exists(path):
                os.remove(path)
        except Exception:
            pass


def get_temp_path(suffix: str = ".ogg") -> str:
    fd, path = tempfile.mkstemp(suffix=suffix, dir="/tmp")
    os.close(fd)
    return path


def check_voice_limits(duration_seconds: int | None, file_size_bytes: int | None, 
                       max_duration: int = 90, max_size_mb: float = 5.0) -> str | None:
    if duration_seconds and duration_seconds > max_duration:
        return f"Voice note too long ({duration_seconds}s). Maximum is {max_duration} seconds. Please shorten it."
    
    if file_size_bytes:
        size_mb = file_size_bytes / (1024 * 1024)
        if size_mb > max_size_mb:
            return f"Voice note too large ({size_mb:.1f}MB). Maximum is {max_size_mb}MB."
    
    return None
