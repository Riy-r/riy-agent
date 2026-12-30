"""Background voice renderer: turns a script into an audio file in the owner's own cloned voice.

Run with the Chatterbox environment, in the background:
  nohup ~/chatterbox_env/bin/python voice_jobs.py script.txt my_episode > voice.log 2>&1 &

Input: a plain English text file (Chatterbox Turbo is English only).
Output: ~/riy-agent/voice_out/<name>.wav and <name>.mp3, then a Telegram message.
On CPU this is slow (roughly 17 times the audio length), so it always runs in the background.
Uses the owner's own voice sample: voice_samples/me.wav.
"""
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

BASE = Path(os.environ.get("RIYAGENT_DIR", Path.home() / "riy-agent"))
REF = BASE / "voice_samples" / "me.wav"
OUT = BASE / "voice_out"
PAUSE_S = 0.35  # silence between sentences


def _env_file():
    """Read agent_ops/.env for the Telegram settings (the job runs outside the web service)."""
    f = BASE / "agent_ops" / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


def notify(text):
    _env_file()
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN", ""), os.environ.get("TELEGRAM_CHAT_ID", "")
    if not (token and chat):
        return
    data = urllib.parse.urlencode({"chat_id": chat, "text": text[:3900]}).encode()
    try:
        urllib.request.urlopen(f"https://api.telegram.org/bot{token}/sendMessage", data=data, timeout=30)
    except Exception as e:
        print(f"notify failed: {e}", flush=True)


def sentences(text):
    """Split into sentences, keeping each one short enough for the model."""
    flat = " ".join(text.split())
    parts = re.split(r"(?<=[.!?])\s+", flat)
    out = []
    for p in parts:
        p = p.strip()
        while len(p) > 300:  # very long sentence: cut at the last comma or space before 300 chars
            cut = max(p.rfind(",", 0, 300), p.rfind(" ", 0, 300))
            cut = cut if cut > 0 else 300
            out.append(p[:cut + 1].strip())
            p = p[cut + 1:].strip()
        if p:
            out.append(p)
    return out


def main(script_path, name):
    import torch
    import torchaudio

    # Checkpoints were saved on CUDA; this machine has none, so force CPU loading.
    _orig_load = torch.load

    def _cpu_load(*a, **k):
        k["map_location"] = torch.device("cpu")
        return _orig_load(*a, **k)

    torch.load = _cpu_load
    from chatterbox.tts_turbo import ChatterboxTurboTTS

    if not REF.exists():
        raise SystemExit(f"missing voice sample: {REF}")
    OUT.mkdir(parents=True, exist_ok=True)
    text = Path(script_path).read_text(encoding="utf-8")
    parts = sentences(text)
    print(f"{len(parts)} sentences", flush=True)
    model = ChatterboxTurboTTS.from_pretrained("cpu")
    silence = torch.zeros(1, int(PAUSE_S * model.sr))
    chunks = []
    for i, s in enumerate(parts, 1):
        wav = model.generate(s, audio_prompt_path=str(REF)).cpu()
        if wav.dim() == 1:
            wav = wav.unsqueeze(0)
        chunks += [wav, silence]
        print(f"[{i}/{len(parts)}] done", flush=True)
    full = torch.cat(chunks, dim=-1)
    wav_path = OUT / f"{name}.wav"
    torchaudio.save(str(wav_path), full, model.sr)
    mp3_path = OUT / f"{name}.mp3"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(wav_path), "-codec:a", "libmp3lame", "-q:a", "2", str(mp3_path)], check=True)
    secs = full.shape[-1] / model.sr
    print(f"saved {mp3_path} ({secs:.1f}s)", flush=True)
    notify(f"🎙 انتهى تسجيل «{name}» بصوتك: {secs:.0f} ثانية.\nالملف: {mp3_path}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: voice_jobs.py script.txt name")
    main(sys.argv[1], sys.argv[2])
