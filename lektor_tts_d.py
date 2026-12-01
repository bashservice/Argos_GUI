import json
import re
import shutil
import subprocess
import sys
import wave
from pathlib import Path


DEFAULT_VOICES_DIR = Path("/media/internet/Ariva_dysk/argos/piper_voices")
DEFAULT_WORK_DIR = Path("/media/internet/Ariva_dysk/argos/robocze")
MEDIA_EXTS = {
    ".mp4", ".mkv", ".avi", ".mov", ".webm",
    ".mp3", ".wav", ".m4a", ".flac", ".aac", ".ogg", ".opus",
}


def _parse_srt_time(time_str: str) -> float:
    match = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)", time_str.strip())
    if not match:
        raise ValueError(f"Nieprawidlowy znacznik czasu SRT: {time_str}")
    hours, minutes, seconds, millis = map(int, match.groups())
    return hours * 3600 + minutes * 60 + seconds + millis / 1000.0


def parse_srt_file(srt_path: Path) -> list[dict]:
    content = Path(srt_path).read_text(encoding="utf-8-sig")
    blocks = re.split(r"\r?\n\s*\r?\n", content.strip())
    entries: list[dict] = []

    for block in blocks:
        lines = [line.strip() for line in block.splitlines() if line.strip()]
        if len(lines) < 2:
            continue

        time_line_idx = 1 if "-->" in lines[1] else 0
        if "-->" not in lines[time_line_idx]:
            continue

        parts = lines[time_line_idx].split("-->")
        start_sec = _parse_srt_time(parts[0])
        end_sec = _parse_srt_time(parts[1])
        text = " ".join(lines[time_line_idx + 1 :]).strip()
        text = re.sub(r"<[^>]+>", "", text).strip()

        if text:
            entries.append({
                "start": start_sec,
                "end": max(start_sec + 0.2, end_sec),
                "text": text,
            })

    return entries


def get_wav_duration(wav_path: Path) -> float:
    with wave.open(str(wav_path), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        return frames / float(rate) if rate > 0 else 0.0


def find_piper_binary() -> str | None:
    exe = shutil.which("piper")
    if exe:
        return exe

    probe = subprocess.run(
        [sys.executable, "-m", "piper", "--help"],
        capture_output=True,
        text=True,
    )
    if probe.returncode == 0:
        return "python-module:piper"

    return None


def find_default_voice_model(voices_dir: Path = DEFAULT_VOICES_DIR) -> Path | None:
    if not voices_dir.is_dir():
        return None
    models = sorted(voices_dir.glob("*.onnx"))
    return models[0] if models else None


def _build_atempo_chain(tempo: float) -> str:
    tempo = max(0.5, min(2.0, float(tempo)))
    return f"atempo={tempo:.4f}"


def _analyze_media_loudness(media_path: Path) -> dict[str, float]:
    """Odczytuje mean_volume i max_volume z pliku audio/wideo przez ffmpeg volumedetect."""
    proc = subprocess.run(
        [
            "ffmpeg", "-hide_banner",
            "-i", str(media_path),
            "-vn",
            "-af", "volumedetect",
            "-f", "null", "-",
        ],
        capture_output=True,
        text=True,
    )
    output = (proc.stderr or "") + "\n" + (proc.stdout or "")
    mean_match = re.search(r"mean_volume:\s*([-0-9.]+)\s*dB", output)
    max_match = re.search(r"max_volume:\s*([-0-9.]+)\s*dB", output)

    mean_db = float(mean_match.group(1)) if mean_match else -22.0
    max_db = float(max_match.group(1)) if max_match else -3.0
    return {"mean_db": mean_db, "max_db": max_db}


def _compute_adaptive_bg_gain(base_bg_volume: float, mean_db: float) -> float:
    """Dopasowuje wzmocnienie tla na podstawie sredniej glosnosci filmu (cel: ok. -26 dB przed duckingiem)."""
    base = max(0.0, min(1.0, float(base_bg_volume)))
    if base <= 0.0:
        return 0.0

    # Jesli film jest bardzo glosny (np. -14 dB), lekko przycisz tlo; jesli cichy (-32 dB), podbij.
    target_mean_db = -26.0
    diff_db = target_mean_db - mean_db
    auto_factor = 10.0 ** (max(-8.0, min(8.0, diff_db)) / 20.0)
    # Laczymy ustawienie bazowe uzytkownika z korekta z volumedetect (50/50 dla stabilnosci)
    blended = base * (0.5 + 0.5 * auto_factor)
    return round(max(0.08, min(0.85, blended)), 4)


def _run_piper_synthesis(
    piper_runner: str,
    model_path: Path,
    text: str,
    raw_wav: Path,
    length_scale: float = 1.0,
    noise_scale: float = 0.667,
    noise_w_scale: float = 0.8,
) -> None:
    common_args = [
        "--model", str(model_path),
        "--output_file", str(raw_wav),
        "--length_scale", f"{length_scale:.3f}",
        "--noise_scale", f"{noise_scale:.3f}",
        "--noise_w_scale", f"{noise_w_scale:.3f}",
    ]
    if piper_runner == "python-module:piper":
        cmd = [sys.executable, "-m", "piper", *common_args]
    else:
        cmd = [piper_runner, *common_args]

    subprocess.run(
        cmd,
        input=text + "\n",
        text=True,
        capture_output=True,
        check=True,
    )


def _detect_line_prosody(text: str) -> tuple[float, float, float]:
    """Lekko roznicuje ekspresje Pipera na podstawie interpunkcji (!, ?, ...)."""
    stripped = text.strip()
    if stripped.endswith("!"):
        return 0.94, 0.78, 0.90  # nieco szybsze, bardziej ekspresyjne
    if stripped.endswith("?"):
        return 0.98, 0.74, 0.86  # lekko zywsza intonacja pytajaca
    if "..." in stripped or "…" in stripped:
        return 1.05, 0.64, 0.78  # spokojniejsze, wolniejsze tempo
    return 0.98, 0.70, 0.84


def synthesize_line_piper(
    text: str,
    out_wav: Path,
    model_path: Path,
    piper_bin: str,
    max_duration: float | None = None,
    max_speedup: float = 1.30,
    enhance_voice: bool = True,
) -> Path:
    raw_wav = out_wav.with_suffix(".raw.wav")
    length_scale, noise_scale, noise_w_scale = _detect_line_prosody(text)
    _run_piper_synthesis(
        piper_bin,
        model_path,
        text,
        raw_wav,
        length_scale=length_scale,
        noise_scale=noise_scale,
        noise_w_scale=noise_w_scale,
    )

    if not raw_wav.is_file():
        raise RuntimeError(f"Piper nie wygenerowal pliku audio dla tekstu: {text[:40]}")

    current_dur = get_wav_duration(raw_wav)
    filters: list[str] = []

    if max_duration is not None and max_duration > 0.1 and current_dur > max_duration:
        needed_speed = current_dur / max_duration
        clamped_speed = min(needed_speed, max_speedup)
        filters.append(_build_atempo_chain(clamped_speed))

    if enhance_voice:
        # Czyszczenie dolu, lekkie podbicie prezencji glosu (2.8 kHz) i wyrownanie dynamiki
        filters.extend([
            "highpass=f=85",
            "equalizer=f=2800:t=q:w=1.4:g=2.5",
            "acompressor=threshold=-20dB:ratio=2.8:attack=12:release=140:makeup=2",
            "alimiter=limit=0.95",
        ])

    af_args = ["-af", ",".join(filters)] if filters else []

    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(raw_wav),
            *af_args,
            "-ar", "22050", "-ac", "1", "-c:a", "pcm_s16le",
            str(out_wav),
        ],
        check=True,
    )
    raw_wav.unlink(missing_ok=True)
    return out_wav


def _load_tts_state(state_path: Path, total_lines: int) -> dict:
    if state_path.is_file():
        try:
            data = json.loads(state_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and int(data.get("total_lines", -1)) == total_lines:
                completed = data.get("completed", [])
                if isinstance(completed, list):
                    return {
                        "total_lines": total_lines,
                        "completed": [int(i) for i in completed if isinstance(i, int)],
                        "last_index": int(data.get("last_index", 0)),
                    }
        except (OSError, json.JSONDecodeError, ValueError):
            pass
    return {"total_lines": total_lines, "completed": [], "last_index": 0}


def _save_tts_state(state_path: Path, state: dict) -> None:
    tmp_path = state_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(state_path)


def render_voiceover_from_srt(
    srt_path: Path,
    output_wav: Path | None = None,
    model_path: Path | None = None,
    voices_dir: Path = DEFAULT_VOICES_DIR,
    work_dir: Path = DEFAULT_WORK_DIR,
    max_speedup: float = 1.30,
    keep_temp: bool = False,
    resume: bool = True,
    enhance_voice: bool = True,
    on_line_progress=None,
    log_cb=None,
) -> Path:
    srt_file = Path(srt_path)
    if not srt_file.is_file():
        raise FileNotFoundError(f"Brak pliku SRT: {srt_file}")

    piper_bin = find_piper_binary()
    if not piper_bin:
        raise RuntimeError(
            "Nie znaleziono programu ani modulu 'piper'. Zainstaluj piper-tts w srodowisku venv."
        )

    voice_model = Path(model_path) if model_path else find_default_voice_model(voices_dir)
    if not voice_model or not voice_model.is_file():
        raise FileNotFoundError(
            f"Brak modelu glosu Piper (*.onnx) w katalogu: {voices_dir}"
        )

    entries = parse_srt_file(srt_file)
    if not entries:
        raise ValueError(f"Plik SRT nie zawiera zadnych wpisow tekstowych: {srt_file.name}")

    total_lines = len(entries)
    stem = srt_file.stem
    base_stem = stem[:-3] if stem.endswith(".pl") else stem

    out_path = Path(output_wav) if output_wav else srt_file.with_name(f"{base_stem}.pl_lektor.wav")
    temp_dir = Path(work_dir) / f"tts_{base_stem}"
    temp_dir.mkdir(parents=True, exist_ok=True)
    state_path = temp_dir / "tts_progress.json"

    state = _load_tts_state(state_path, total_lines) if resume else {"total_lines": total_lines, "completed": [], "last_index": 0}
    completed_set = set(state["completed"])

    if log_cb:
        log_cb(
            f"Lektor TTS: generowanie {total_lines} kwestii z {srt_file.name} "
            f"(glos: {voice_model.name}, wznowiono: {len(completed_set)}, dynamika glosu={'ON' if enhance_voice else 'OFF'})."
        )

    placed_clips: list[tuple[float, Path]] = []
    for idx, entry in enumerate(entries):
        line_num = idx + 1
        start_sec = float(entry["start"])
        next_start = float(entries[idx + 1]["start"]) if idx + 1 < total_lines else None
        slot_limit = (next_start - start_sec - 0.05) if next_start is not None else None

        clip_path = temp_dir / f"line_{idx:05d}.wav"
        already_done = (idx in completed_set) and clip_path.is_file() and clip_path.stat().st_size > 44

        if not already_done:
            synthesize_line_piper(
                text=entry["text"],
                out_wav=clip_path,
                model_path=voice_model,
                piper_bin=piper_bin,
                max_duration=slot_limit,
                max_speedup=max_speedup,
                enhance_voice=enhance_voice,
            )
            completed_set.add(idx)
            state["completed"] = sorted(completed_set)
            state["last_index"] = line_num
            _save_tts_state(state_path, state)

            if log_cb:
                log_cb(f"Lektor TTS: linia {line_num}/{total_lines} -> {clip_path.name}")

        if on_line_progress:
            on_line_progress(line_num / total_lines, line_num, total_lines, clip_path.name)

        placed_clips.append((start_sec, clip_path))

    if log_cb:
        log_cb(f"Lektor TTS: skladanie {len(placed_clips)} plikow WAV w {out_path.name}...")

    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    filter_parts: list[str] = []
    mix_inputs: list[str] = []

    for i, (start_sec, clip_path) in enumerate(placed_clips):
        cmd.extend(["-i", str(clip_path)])
        delay_ms = max(0, int(round(start_sec * 1000)))
        label = f"v{i}"
        filter_parts.append(f"[{i}:a]adelay={delay_ms}|{delay_ms}[{label}]")
        mix_inputs.append(f"[{label}]")

    filter_parts.append(
        f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:duration=longest:normalize=0[outa]"
    )

    cmd.extend([
        "-filter_complex", ";".join(filter_parts),
        "-map", "[outa]",
        "-ar", "22050", "-ac", "1", "-c:a", "pcm_s16le",
        str(out_path),
    ])
    subprocess.run(cmd, check=True)

    if not keep_temp:
        shutil.rmtree(temp_dir, ignore_errors=True)

    if log_cb:
        log_cb(f"Lektor TTS: zapisano sciezke {out_path.name}.")

    return out_path


def mix_voiceover_with_media(
    media_path: Path,
    voiceover_wav: Path,
    output_path: Path | None = None,
    bg_volume: float = 0.25,
    voice_boost: float = 1.35,
    use_dynamic_ducking: bool = True,
    auto_bg_level: bool = True,
    log_cb=None,
) -> Path:
    src = Path(media_path)
    tts_wav = Path(voiceover_wav)
    is_video = src.suffix.lower() in {".mp4", ".mkv", ".avi", ".mov", ".webm"}

    if output_path is None:
        output_path = (
            src.with_name(f"{src.stem}.pl_lektor.mp4")
            if is_video
            else src.with_name(f"{src.stem}.pl_lektor_mix.wav")
        )

    out = Path(output_path)

    probe = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-select_streams", "a",
            "-show_entries", "stream=index",
            "-of", "csv=p=0",
            str(src),
        ],
        capture_output=True,
        text=True,
    )
    has_audio = bool(probe.stdout.strip())

    effective_bg_vol = max(0.0, min(1.0, float(bg_volume)))
    if has_audio and auto_bg_level:
        stats = _analyze_media_loudness(src)
        effective_bg_vol = _compute_adaptive_bg_gain(effective_bg_vol, stats["mean_db"])
        if log_cb:
            log_cb(
                f"Lektor TTS: analiza glosnosci {src.name} -> mean={stats['mean_db']:.1f} dB, "
                f"max={stats['max_db']:.1f} dB, wzmocnienie tla={effective_bg_vol:.2f}."
            )

    fg_gain = max(0.5, min(2.5, float(voice_boost)))

    def _build_mix_filter() -> str:
        if use_dynamic_ducking:
            # Rozdzielamy sygnal lektora na sterujacy sidechainem [sc] i glowny tor mowy [fg].
            # Gdy lektor mowi, tlo [bg] dynamicznie przycicha, a w przerwach wraca glosniej.
            return (
                f"[0:a]aformat=sample_rates=44100:channel_layouts=stereo,volume={effective_bg_vol}[bg];"
                f"[1:a]aformat=sample_rates=44100:channel_layouts=stereo,"
                f"highpass=f=85,equalizer=f=2800:t=q:w=1.4:g=2.0,"
                f"acompressor=threshold=-18dB:ratio=2.5:attack=10:release=120:makeup=1.5,"
                f"volume={fg_gain},asplit=2[fg][sc];"
                f"[bg][sc]sidechaincompress=threshold=0.025:ratio=6:attack=25:release=320:makeup=1[ducked];"
                f"[ducked][fg]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,"
                f"alimiter=limit=0.96[aout]"
            )
        return (
            f"[0:a]volume={effective_bg_vol}[bg];"
            f"[1:a]volume={fg_gain}[fg];"
            f"[bg][fg]amix=inputs=2:duration=first:dropout_transition=2:normalize=0[aout]"
        )

    if is_video:
        if has_audio:
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(src),
                "-i", str(tts_wav),
                "-filter_complex", _build_mix_filter(),
                "-map", "0:v:0",
                "-map", "[aout]",
                "-c:v", "copy",
                "-c:a", "aac", "-b:a", "192k",
                str(out),
            ]
        else:
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(src),
                "-i", str(tts_wav),
                "-map", "0:v:0",
                "-map", "1:a:0",
                "-c:v", "copy",
                "-c:a", "aac", "-b:a", "192k",
                str(out),
            ]
    else:
        if has_audio:
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-i", str(src),
                "-i", str(tts_wav),
                "-filter_complex", _build_mix_filter(),
                "-map", "[aout]",
                str(out),
            ]
        else:
            shutil.copy2(tts_wav, out)
            return out

    subprocess.run(cmd, check=True)
    if log_cb:
        log_cb(
            f"Lektor TTS: utworzono plik wynikowy {out.name} "
            f"(ducking={'ON' if use_dynamic_ducking else 'OFF'})."
        )
    return out


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Uzycie: python lektor_tts.py /sciezka/do/napisow.pl.srt [plik_wideo_lub_audio]")
        raise SystemExit(1)

    srt_input = Path(sys.argv[1])
    wav_out = render_voiceover_from_srt(srt_path=srt_input, log_cb=print)
    print("Gotowe audio lektora:", wav_out)

    if len(sys.argv) >= 3:
        media_input = Path(sys.argv[2])
        mix_out = mix_voiceover_with_media(
            media_input,
            wav_out,
            bg_volume=0.25,
            voice_boost=1.35,
            use_dynamic_ducking=True,
            auto_bg_level=True,
            log_cb=print,
        )
        print("Gotowy miks:", mix_out)
