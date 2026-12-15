import os
import shutil
import subprocess
import tempfile
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

app = FastAPI(title="Majelis Qalam YouTube Worker")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

SECRET_COOKIES_PATH = "/etc/secrets/cookies.txt"


class ExtractRequest(BaseModel):
    url: str


def prepare_cookies_file(tmp_dir: str) -> str | None:
    """Salin cookies ke folder sementara yang writable agar yt-dlp tidak error read-only."""
    target = os.path.join(tmp_dir, "cookies.txt")

    if os.path.exists(SECRET_COOKIES_PATH) and os.path.getsize(SECRET_COOKIES_PATH) > 0:
        shutil.copyfile(SECRET_COOKIES_PATH, target)
        return target

    env_cookies = os.environ.get("YOUTUBE_COOKIES", "").strip()
    if env_cookies:
        cleaned = env_cookies.replace("\\n", "\n").replace("\r\n", "\n")
        with open(target, "w", encoding="utf-8", newline="\n") as f:
            f.write(cleaned + "\n")
        return target

    return None


def has_cookies() -> bool:
    if os.path.exists(SECRET_COOKIES_PATH) and os.path.getsize(SECRET_COOKIES_PATH) > 0:
        return True
    return bool(os.environ.get("YOUTUBE_COOKIES", "").strip())


@app.get("/")
def health():
    return {
        "status": "ok",
        "service": "Majelis Qalam YouTube Worker",
        "cookiesConfigured": has_cookies(),
    }


@app.post("/extract-audio")
def extract_audio(req: ExtractRequest):
    url = req.url.strip()
    if not url or ("youtube.com" not in url and "youtu.be" not in url):
        raise HTTPException(
            status_code=400,
            detail="Tautan tidak valid. Masukkan link YouTube (youtube.com atau youtu.be).",
        )

    tmp_dir = tempfile.mkdtemp(prefix="mq_yt_")
    output_template = os.path.join(tmp_dir, "audio.%(ext)s")
    mp3_path = os.path.join(tmp_dir, "audio.mp3")
    cookies_path = prepare_cookies_file(tmp_dir)

    cmd = [
        "yt-dlp",
        "--force-ipv4",
        "--no-playlist",
        "--no-warnings",
        "--js-runtimes",
        "deno",
        "-f",
        "bestaudio/best",
        "--extract-audio",
        "--audio-format",
        "mp3",
        "--postprocessor-args",
        "ffmpeg:-ac 1 -ar 16000 -b:a 48k",
        "-o",
        output_template,
    ]

    if cookies_path:
        cmd.extend(["--cookies", cookies_path])
        cmd.extend(["--extractor-args", "youtube:player_client=tv_samsung,web_embedded,web"])

    cmd.append(url)

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=240,
        )
        if result.returncode != 0 or not os.path.exists(mp3_path):
            shutil.rmtree(tmp_dir, ignore_errors=True)
            err_tail = (result.stderr or result.stdout or "").strip()[-320:]
            raise HTTPException(
                status_code=502,
                detail=f"Gagal menarik audio YouTube. {err_tail or 'Coba perbarui cookies.txt di Render.'}",
            )

        return FileResponse(
            path=mp3_path,
            media_type="audio/mpeg",
            filename="kajian.mp3",
            background=BackgroundTask(shutil.rmtree, tmp_dir, True),
        )
    except subprocess.TimeoutExpired:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise HTTPException(
            status_code=504,
            detail="Proses unduh terlalu lama (>4 menit). Untuk kajian sangat panjang, gunakan Tangkap Audio Tab atau upload MP3.",
        )
    except HTTPException:
        raise
    except Exception as e:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"Kesalahan worker: {str(e)}")
