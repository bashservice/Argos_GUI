import contextlib
import gc
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

import psutil

BASE_DIR = Path("/media/internet/Ariva_dysk/argos")
DATA_DIR = BASE_DIR / "data"
HF_DIR = BASE_DIR / "huggingface"
TORCH_HOME_DIR = BASE_DIR / "torch_home"
STANZA_DIR = BASE_DIR / "stanza_resources"
TMP_DIR = BASE_DIR / "tmp"
PIP_CACHE_DIR = BASE_DIR / "pip_cache"
WORK_DIR = BASE_DIR / "robocze"
VOICES_DIR = BASE_DIR / "piper_voices"
HISTORY_FILE = BASE_DIR / "recent_files.json"
SETTINGS_FILE = BASE_DIR / "napisy_settings.json"
LOG_FILE = BASE_DIR / "napisy.log"

for folder in (
    DATA_DIR,
    HF_DIR,
    TORCH_HOME_DIR,
    STANZA_DIR,
    TMP_DIR,
    PIP_CACHE_DIR,
    WORK_DIR,
    VOICES_DIR,
):
    folder.mkdir(parents=True, exist_ok=True)

os.environ["XDG_DATA_HOME"] = str(DATA_DIR)
os.environ["HF_HOME"] = str(HF_DIR)
os.environ["TORCH_HOME"] = str(TORCH_HOME_DIR)
os.environ["STANZA_RESOURCES_DIR"] = str(STANZA_DIR)
os.environ["TMPDIR"] = str(TMP_DIR)
os.environ["PIP_CACHE_DIR"] = str(PIP_CACHE_DIR)
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

from argostranslate import package as argos_package
from argostranslate import translate as argos_translate
from faster_whisper import WhisperModel
import lektor_tts as lektor_stabilny_mod
import lektor_tts_d as lektor_dynamiczny_mod
from tlumaczenia_tekstowe import TEXT_EXTENSIONS, extract_chunks, is_text_file


MEDIA_EXTENSIONS = {
    ".mp4", ".mkv", ".avi", ".mov", ".webm",
    ".mp3", ".wav", ".m4a", ".flac", ".aac", ".ogg", ".opus",
}
SRT_EXTENSIONS = {".srt"}
WHISPER_MODELS = ("tiny", "base", "small", "medium", "large-v3")
SOURCE_LANGUAGES = ("en", "de", "fr")
CHUNK_SECONDS_OPTIONS = (300, 600, 900, 1200)
TARGET_LANGUAGE = "pl"
MAX_RECENT_FILES = 10

TWO_FRAMES_SEC = 0.08
HALF_SECOND_SEC = 0.45
MIN_SUB_DURATION_SEC = 0.90
AUDIO_LEAD_IN_SEC = 0.06


def get_active_lektor_module(engine_mode: str):
    if engine_mode == "dynamic":
        return lektor_dynamiczny_mod
    return lektor_stabilny_mod


def has_internet_connection(timeout: float = 3.0) -> bool:
    endpoints = [
        ("huggingface.co", 443),
        ("1.1.1.1", 53),
        ("8.8.8.8", 53),
    ]
    for host, port in endpoints:
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except OSError:
            continue
    return False


@contextlib.contextmanager
def temporary_online_mode():
    prev_hf = os.environ.get("HF_HUB_OFFLINE")
    prev_tr = os.environ.get("TRANSFORMERS_OFFLINE")
    os.environ["HF_HUB_OFFLINE"] = "0"
    os.environ["TRANSFORMERS_OFFLINE"] = "0"
    try:
        yield
    finally:
        if prev_hf is None:
            os.environ.pop("HF_HUB_OFFLINE", None)
        else:
            os.environ["HF_HUB_OFFLINE"] = prev_hf

        if prev_tr is None:
            os.environ.pop("TRANSFORMERS_OFFLINE", None)
        else:
            os.environ["TRANSFORMERS_OFFLINE"] = prev_tr


def format_srt_time(seconds: float) -> str:
    safe_seconds = max(0.0, float(seconds))
    milliseconds = int(round(safe_seconds * 1000))
    hours, milliseconds = divmod(milliseconds, 3_600_000)
    minutes, milliseconds = divmod(milliseconds, 60_000)
    secs, milliseconds = divmod(milliseconds, 1_000)
    return f"{hours:02}:{minutes:02}:{secs:02},{milliseconds:03}"


def list_available_voices() -> list[str]:
    if not VOICES_DIR.is_dir():
        return []
    return [p.name for p in sorted(VOICES_DIR.glob("*.onnx"))]


def load_settings():
    try:
        settings = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        engine = str(settings.get("tts_engine", "stable"))
        if engine not in ("stable", "dynamic"):
            engine = "stable"
        return {
            "active_mode": str(settings.get("active_mode", "srt")),
            "tts_engine": engine,
            "monitor_psutil": bool(settings.get("monitor_psutil", True)),
            "resume_enabled": bool(settings.get("resume_enabled", True)),
            "vad_enabled": bool(settings.get("vad_enabled", True)),
            "denoise_enabled": bool(settings.get("denoise_enabled", True)),
            "pro_timing_enabled": bool(settings.get("pro_timing_enabled", True)),
            "demucs_enabled": bool(settings.get("demucs_enabled", False)),
            "strip_orig_voice": bool(settings.get("strip_orig_voice", True)),
            "tts_mix_bg": bool(settings.get("tts_mix_bg", False)),
            "voice_model": str(settings.get("voice_model", "")),
            "chunk_seconds": int(settings.get("chunk_seconds", 600)),
            "offset_ms": int(settings.get("offset_ms", 0)),
        }
    except (OSError, json.JSONDecodeError, AttributeError, ValueError):
        return {
            "active_mode": "srt",
            "tts_engine": "stable",
            "monitor_psutil": True,
            "resume_enabled": True,
            "vad_enabled": True,
            "denoise_enabled": True,
            "pro_timing_enabled": True,
            "demucs_enabled": False,
            "strip_orig_voice": True,
            "tts_mix_bg": False,
            "voice_model": "",
            "chunk_seconds": 600,
            "offset_ms": 0,
        }


def save_settings():
    try:
        chunk_val = int(chunk_seconds_choice.get())
    except (ValueError, tk.TclError):
        chunk_val = 600

    try:
        offset_val = int(offset_ms_choice.get())
    except (ValueError, tk.TclError):
        offset_val = 0

    try:
        SETTINGS_FILE.write_text(
            json.dumps(
                {
                    "active_mode": str(active_mode.get()),
                    "tts_engine": str(tts_engine_mode.get()),
                    "monitor_psutil": bool(monitor_enabled.get()),
                    "resume_enabled": bool(resume_enabled.get()),
                    "vad_enabled": bool(vad_enabled.get()),
                    "denoise_enabled": bool(denoise_enabled.get()),
                    "pro_timing_enabled": bool(pro_timing_enabled.get()),
                    "demucs_enabled": bool(demucs_enabled.get()),
                    "strip_orig_voice": bool(strip_orig_voice.get()),
                    "tts_mix_bg": bool(tts_mix_bg.get()),
                    "voice_model": str(voice_choice.get()),
                    "chunk_seconds": chunk_val,
                    "offset_ms": offset_val,
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
    except OSError as exc:
        log_message(f"Nie udalo sie zapisac ustawien: {exc}")


def is_demucs_available() -> bool:
    if shutil.which("demucs") is not None:
        return True
    try:
        proc = subprocess.run(
            [sys.executable, "-c", "import demucs"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return proc.returncode == 0
    except OSError:
        return False


def is_model_cached(model_name):
    repo_dir = (
        HF_DIR / "hub" /
        f"models--Systran--faster-whisper-{model_name}"
    )
    snapshots_dir = repo_dir / "snapshots"

    if not snapshots_dir.is_dir():
        return False

    try:
        return any(
            (snapshot / "model.bin").is_file()
            for snapshot in snapshots_dir.iterdir()
            if snapshot.is_dir()
        )
    except OSError:
        return False


def is_stanza_lang_cached(lang_code: str) -> bool:
    lang_dir = STANZA_DIR / lang_code
    if not lang_dir.is_dir():
        return False
    return any(lang_dir.rglob("*.pt"))


def refresh_cache_labels():
    cached = [name for name in WHISPER_MODELS if is_model_cached(name)]
    stanza_cached = [lang for lang in SOURCE_LANGUAGES if is_stanza_lang_cached(lang)]
    active_mod = get_active_lektor_module(tts_engine_mode.get() if "tts_engine_mode" in globals() else "stable")
    voice_path = active_mod.find_default_voice_model(VOICES_DIR)
    piper_ok = active_mod.find_piper_binary() is not None
    demucs_ok = is_demucs_available()

    chosen_voice = voice_choice.get().strip() if "voice_choice" in globals() else ""
    voice_info = chosen_voice if chosen_voice else (voice_path.name if voice_path else "brak modelu *.onnx")
    piper_info = "Piper: OK" if piper_ok else "Piper: brak"
    demucs_info = "Demucs: OK" if demucs_ok else "Demucs: brak"
    stanza_info = "Stanza: " + (", ".join(stanza_cached) if stanza_cached else "brak")
    engine_tag = "dynamiczny [TTS]" if ("tts_engine_mode" in globals() and tts_engine_mode.get() == "dynamic") else "stabilny"

    cache_label.config(
        text="Whisper: "
        + (", ".join(cached) if cached else "brak")
        + f" | {stanza_info} | {piper_info} ({voice_info}, {engine_tag}) | {demucs_info}"
    )


def _has_translation_route(from_code: str, to_code: str = TARGET_LANGUAGE) -> bool:
    installed_languages = argos_translate.get_installed_languages()
    by_code = {lang.code: lang for lang in installed_languages}
    src_lang = by_code.get(from_code)
    dst_lang = by_code.get(to_code)
    if src_lang is None or dst_lang is None:
        return False
    return src_lang.get_translation(dst_lang) is not None


def _install_argos_package_pair(from_code: str, to_code: str):
    available = argos_package.get_available_packages()
    matches = [
        p for p in available
        if p.from_code == from_code and p.to_code == to_code
    ]
    if not matches:
        raise RuntimeError(f"Brak paczki Argos {from_code} -> {to_code} w repozytorium.")

    archive_path = matches[0].download()
    argos_package.install_from_path(archive_path)


def _patch_stanza_offline():
    try:
        import stanza
        from stanza.resources import common as stanza_common

        def _local_download_resources_json(dir, *args, **kwargs):
            target_dir = Path(dir) if dir else STANZA_DIR
            local_json = target_dir / "resources.json"
            if not local_json.exists():
                local_json = STANZA_DIR / "resources.json"
            if local_json.exists():
                try:
                    return json.loads(local_json.read_text(encoding="utf-8"))
                except Exception:
                    return {}
            return {}

        def _blocked_download_file(*args, **kwargs):
            raise RuntimeError("Tryb offline: brak lokalnego pliku i zablokowano pobieranie z sieci.")

        stanza_common.download_resources_json = _local_download_resources_json
        stanza_common.download_file = _blocked_download_file
        if hasattr(stanza, "Pipeline"):
            orig_init = stanza.Pipeline.__init__

            def _offline_pipeline_init(self, *args, **kwargs):
                kwargs.setdefault("download_method", None)
                return orig_init(self, *args, **kwargs)

            stanza.Pipeline.__init__ = _offline_pipeline_init
    except Exception:
        pass


def _ensure_stanza_resources(source_lang: str):
    _patch_stanza_offline()
    needed_langs = [source_lang]
    if source_lang != "en" and not _has_translation_route(source_lang, TARGET_LANGUAGE):
        needed_langs.append("en")

    missing = [lang for lang in needed_langs if not is_stanza_lang_cached(lang)]
    if not missing:
        return

    if not has_internet_connection():
        raise RuntimeError(
            f"Brak lokalnych zasobow Stanza ({', '.join(missing)}) w {STANZA_DIR}. Polacz internet"
        )

    import stanza
    for lang in missing:
        log_message(f"Pobieranie zasobow Stanza ({lang}) do {STANZA_DIR}...")
        set_status(f"Pobieranie zasobow Stanza ({lang})...")
        stanza.download(lang, model_dir=str(STANZA_DIR))


def _ensure_argos_route_to_pl(source_lang: str):
    _ensure_stanza_resources(source_lang)

    if _has_translation_route(source_lang, TARGET_LANGUAGE):
        return

    if not has_internet_connection():
        raise RuntimeError("Polacz internet")

    log_message(
        f"Brak kompletnej sciezki Argos {source_lang} -> {TARGET_LANGUAGE}. "
        "Wykryto internet - pobieranie paczek..."
    )
    set_status(f"Pobieranie pakietow Argos ({source_lang} -> {TARGET_LANGUAGE})...")

    with temporary_online_mode():
        argos_package.update_package_index()
        if not _has_translation_route("en", TARGET_LANGUAGE):
            _install_argos_package_pair("en", TARGET_LANGUAGE)
        if source_lang != "en" and not _has_translation_route(source_lang, "en"):
            _install_argos_package_pair(source_lang, "en")

    if not _has_translation_route(source_lang, TARGET_LANGUAGE):
        raise RuntimeError("Polacz internet")

    log_message(f"Zainstalowano na stale paczki dla {source_lang} -> {TARGET_LANGUAGE}.")


def build_translator_to_pl(source_lang: str):
    _ensure_argos_route_to_pl(source_lang)

    def translate_to_polish(text: str) -> str:
        return argos_translate.translate(text, source_lang, TARGET_LANGUAGE)

    return translate_to_polish


def load_whisper_model_offline_first(model_name):
    if is_model_cached(model_name):
        log_message(f"Model {model_name} jest juz w lokalnym cache - tryb offline.")
        return WhisperModel(
            model_name,
            device="cpu",
            compute_type="int8",
            local_files_only=True,
        )

    log_message(f"Model {model_name} nie jest w lokalnym cache.")
    if not has_internet_connection():
        raise RuntimeError("Polacz internet")

    log_message(f"Wykryto internet - pobieranie modelu {model_name} do stalego cache...")
    set_status(f"Pobieranie modelu Whisper '{model_name}'...")

    with temporary_online_mode():
        model = WhisperModel(
            model_name,
            device="cpu",
            compute_type="int8",
            local_files_only=False,
        )

    log_message(f"Model Whisper {model_name} zapisany na stale w cache.")
    return model


def reset_memory_after_chunk(model_holder=None):
    if model_holder is not None and "model" in model_holder:
        model_holder["model"] = None
    gc.collect()


def has_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None


def get_media_duration_seconds(file_path: Path) -> float | None:
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        try:
            proc = subprocess.run(
                [
                    ffprobe,
                    "-v", "error",
                    "-show_entries", "format=duration",
                    "-of", "default=noprint_wrappers=1:nokey=1",
                    str(file_path),
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return float(proc.stdout.strip())
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return None


def separate_stems_with_demucs(
    input_audio_or_media: Path,
    out_dir: Path,
    model_name: str = "htdemucs",
    log_cb=None,
) -> tuple[Path, Path]:
    if not is_demucs_available():
        raise RuntimeError(
            "Brak biblioteki 'demucs' w srodowisku. Zainstaluj ja w venv z cache w katalogu argos."
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    demucs_raw_dir = out_dir / "demucs_raw"
    demucs_raw_dir.mkdir(parents=True, exist_ok=True)

    if shutil.which("demucs") is not None:
        cmd = [
            "demucs",
            "-n", model_name,
            "--device", "cpu",
            "-o", str(demucs_raw_dir),
            str(input_audio_or_media),
        ]
    else:
        cmd = [
            sys.executable, "-m", "demucs",
            "-n", model_name,
            "--device", "cpu",
            "-o", str(demucs_raw_dir),
            str(input_audio_or_media),
        ]

    if log_cb:
        log_cb(f"Demucs ({model_name} on CPU): separacja mowy, muzyki i odglosow dla {input_audio_or_media.name}...")

    subprocess.run(cmd, check=True)

    track_dirs = [
        p for p in (demucs_raw_dir / model_name).iterdir()
        if p.is_dir()
    ] if (demucs_raw_dir / model_name).is_dir() else []

    if not track_dirs:
        raise RuntimeError("Demucs nie utworzyl katalogu z rozdzielonymi sciezkami.")

    stems_dir = track_dirs[0]
    vocals_src = stems_dir / "vocals.wav"
    if not vocals_src.is_file():
        raise RuntimeError("Demucs nie wygenerowal sciezki vocals.wav.")

    accompaniment_files = [
        p for p in ("drums.wav", "bass.wav", "other.wav")
        if (stems_dir / p).is_file()
    ]
    if not accompaniment_files:
        raise RuntimeError("Demucs nie wygenerowal sciezek tla (drums/bass/other).")

    vocals_16k = out_dir / "vocals_16k.wav"
    bg_no_voice = out_dir / "no_vocals.wav"

    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(vocals_src),
            "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
            str(vocals_16k),
        ],
        check=True,
    )

    bg_cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    mix_labels = []
    for idx, stem_name in enumerate(accompaniment_files):
        bg_cmd.extend(["-i", str(stems_dir / stem_name)])
        mix_labels.append(f"[{idx}:a]")

    bg_cmd.extend([
        "-filter_complex",
        f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=longest:normalize=0[bgout]",
        "-map", "[bgout]",
        "-ar", "22050", "-ac", "1", "-c:a", "pcm_s16le",
        str(bg_no_voice),
    ])
    subprocess.run(bg_cmd, check=True)

    shutil.rmtree(demucs_raw_dir, ignore_errors=True)
    gc.collect()

    return vocals_16k, bg_no_voice


def split_media_into_parts(
    file_path: Path,
    part_dir: Path,
    chunk_seconds: int,
    use_denoise: bool = True,
    use_demucs: bool = False,
    log_cb=None,
) -> list[dict]:
    part_dir.mkdir(parents=True, exist_ok=True)
    duration = get_media_duration_seconds(file_path)

    if not has_ffmpeg():
        if log_cb:
            log_cb("Brak ffmpeg w systemie - przetwarzanie pliku jako jednej calosci.")
        return [{
            "index": 0,
            "offset": 0.0,
            "media_path": str(file_path),
            "bg_path": None,
            "json_path": str(part_dir / "part_0000.json"),
            "done": False,
            "tokens": 0,
        }]

    pattern = str(part_dir / "chunk_%04d.wav")
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel", "error",
        "-i", str(file_path),
        "-vn",
    ]

    if use_denoise and not use_demucs:
        cmd.extend([
            "-af",
            "highpass=f=100,lowpass=f=7500,afftdn=nf=-25",
        ])

    cmd.extend([
        "-ac", "1",
        "-ar", "16000",
        "-c:a", "pcm_s16le",
        "-f", "segment",
        "-segment_time", str(chunk_seconds),
        "-reset_timestamps", "1",
        pattern,
    ])
    subprocess.run(cmd, check=True)

    wav_files = sorted(part_dir.glob("chunk_*.wav"))
    if not wav_files:
        return [{
            "index": 0,
            "offset": 0.0,
            "media_path": str(file_path),
            "bg_path": None,
            "json_path": str(part_dir / "part_0000.json"),
            "done": False,
            "tokens": 0,
        }]

    parts = []
    for idx, wav_file in enumerate(wav_files):
        offset = float(idx * chunk_seconds)
        whisper_input = str(wav_file)
        bg_no_voice_path = None

        if use_demucs:
            stem_out_dir = part_dir / f"stems_{idx:04d}"
            vocals_wav, bg_wav = separate_stems_with_demucs(
                input_audio_or_media=wav_file,
                out_dir=stem_out_dir,
                model_name="htdemucs",
                log_cb=log_cb,
            )
            whisper_input = str(vocals_wav)
            bg_no_voice_path = str(bg_wav)

        parts.append({
            "index": idx,
            "offset": offset,
            "media_path": whisper_input,
            "bg_path": bg_no_voice_path,
            "json_path": str(part_dir / f"part_{idx:04d}.json"),
            "done": False,
            "tokens": 0,
        })

    if log_cb:
        dur_info = f" ({duration:.0f} s)" if duration else ""
        mode_tag = " + Demucs (wokal / tlo bez mowy)" if use_demucs else (" + filtr pasma mowy" if use_denoise else "")
        log_cb(
            f"{file_path.name}{dur_info}: podzielono na {len(parts)} czesci "
            f"(po {chunk_seconds} s{mode_tag})."
        )

    return parts


def make_job_dir(file_path: Path, source_lang: str, chunk_seconds: int, use_denoise: bool, use_demucs: bool = False) -> Path:
    try:
        stat = file_path.stat()
        sig = (
            f"{file_path.resolve()}|{stat.st_size}|{int(stat.st_mtime)}|"
            f"{source_lang}|{chunk_seconds}|denoise={int(use_denoise)}|demucs={int(use_demucs)}"
        )
    except OSError:
        sig = f"{file_path}|{source_lang}|{chunk_seconds}|denoise={int(use_denoise)}|demucs={int(use_demucs)}"

    digest = hashlib.sha1(sig.encode("utf-8")).hexdigest()[:12]
    safe_stem = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in file_path.stem)[:32]
    return WORK_DIR / f"{safe_stem}_{digest}"


def find_latest_job_bg_track(file_path: Path) -> Path | None:
    if not WORK_DIR.is_dir():
        return None

    matching_dirs = []
    for candidate_dir in WORK_DIR.iterdir():
        if not candidate_dir.is_dir():
            continue
        manifest = load_manifest(candidate_dir / "manifest.json")
        if manifest and manifest.get("source_file") == str(file_path.resolve()):
            bg_parts = [
                Path(p["bg_path"])
                for p in sorted(manifest.get("parts", []), key=lambda item: item["index"])
                if p.get("bg_path") and Path(p["bg_path"]).is_file()
            ]
            if bg_parts:
                matching_dirs.append((candidate_dir.stat().st_mtime, candidate_dir, bg_parts))

    if not matching_dirs:
        return None

    matching_dirs.sort(key=lambda item: item[0], reverse=True)
    _, job_dir, bg_parts = matching_dirs[0]
    merged_bg = job_dir / "merged_no_vocals.wav"

    if len(bg_parts) == 1:
        return bg_parts[0]

    list_file = job_dir / "bg_concat.txt"
    list_file.write_text(
        "\n".join(f"file '{p.as_posix()}'" for p in bg_parts) + "\n",
        encoding="utf-8",
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "concat", "-safe", "0",
            "-i", str(list_file),
            "-ar", "22050", "-ac", "1", "-c:a", "pcm_s16le",
            str(merged_bg),
        ],
        check=True,
    )
    return merged_bg if merged_bg.is_file() else None


def load_manifest(manifest_path: Path) -> dict | None:
    if not manifest_path.is_file():
        return None
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("parts"), list):
            return data
    except (OSError, json.JSONDecodeError):
        pass
    return None


def save_manifest(manifest_path: Path, data: dict):
    tmp_path = manifest_path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(manifest_path)


def _clean_hallucinated_text(text: str) -> str:
    cleaned = " ".join(text.split()).strip()
    if not cleaned:
        return ""
    words = cleaned.split()
    if len(words) >= 12 and len(set(words)) <= 2:
        return ""
    return cleaned


def _extract_accurate_speech_bounds(segment) -> tuple[float, float]:
    seg_start = float(segment.start)
    seg_end = float(segment.end)
    words = getattr(segment, "words", None)

    if words:
        valid_starts = [float(w.start) for w in words if getattr(w, "start", None) is not None]
        valid_ends = [float(w.end) for w in words if getattr(w, "end", None) is not None]
        if valid_starts and valid_ends:
            first_word_start = min(valid_starts)
            last_word_end = max(valid_ends)
            precise_start = max(seg_start, first_word_start - AUDIO_LEAD_IN_SEC)
            precise_end = max(precise_start + 0.1, last_word_end)
            return precise_start, precise_end

    return seg_start, seg_end


def transcribe_and_translate_part(
    part_info: dict,
    model: WhisperModel,
    source_lang: str,
    translate_to_polish,
    use_vad: bool = True,
    progress_callback=None,
) -> int:
    offset = float(part_info["offset"])
    media_path = part_info["media_path"]
    json_path = Path(part_info["json_path"])

    transcribe_kwargs = {
        "language": source_lang,
        "beam_size": 5,
        "condition_on_previous_text": False,
        "word_timestamps": True,
    }
    if use_vad:
        transcribe_kwargs["vad_filter"] = True
        transcribe_kwargs["vad_parameters"] = {
            "threshold": 0.6,
            "min_speech_duration_ms": 250,
            "min_silence_duration_ms": 600,
            "speech_pad_ms": 350,
        }

    segments, info = model.transcribe(media_path, **transcribe_kwargs)

    duration = getattr(info, "duration", None)
    entries = []
    segment_count = 0
    token_count = 0

    for segment in segments:
        segment_count += 1
        source_text = _clean_hallucinated_text(segment.text)
        segment_tokens = getattr(segment, "tokens", ())
        token_count += len(segment_tokens)

        if source_text:
            polish_text = _clean_hallucinated_text(translate_to_polish(source_text))
            if polish_text:
                speech_start, speech_end = _extract_accurate_speech_bounds(segment)
                start_sec = offset + speech_start
                end_sec = max(start_sec + 0.2, offset + speech_end)
                entries.append({
                    "start": start_sec,
                    "end": end_sec,
                    "text": polish_text,
                })

        if progress_callback:
            local_frac = min(segment.end / duration, 0.99) if duration else 0.0
            progress_callback(local_frac, segment_count, token_count)

    json_path.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
    part_info["done"] = True
    part_info["entries_count"] = len(entries)
    part_info["tokens"] = token_count

    del segments
    del entries
    gc.collect()
    return token_count


def apply_professional_timing_rules(
    entries: list[dict],
    use_pro_timing: bool = True,
    global_offset_sec: float = 0.0,
) -> list[dict]:
    if not entries:
        return []

    adjusted = []
    for item in entries:
        start = max(0.0, float(item["start"]) + global_offset_sec)
        end = max(start + 0.2, float(item["end"]) + global_offset_sec)
        adjusted.append({
            "start": start,
            "end": end,
            "text": item["text"],
        })

    adjusted.sort(key=lambda x: x["start"])

    if not use_pro_timing:
        for i in range(len(adjusted) - 1):
            max_end = adjusted[i + 1]["start"] - TWO_FRAMES_SEC
            if adjusted[i]["end"] > max_end:
                adjusted[i]["end"] = max(adjusted[i]["start"] + 0.2, max_end)
        return adjusted

    total = len(adjusted)
    for i in range(total):
        cur = adjusted[i]
        target_end = max(cur["end"] + HALF_SECOND_SEC, cur["start"] + MIN_SUB_DURATION_SEC)

        if i + 1 < total:
            next_start = adjusted[i + 1]["start"]
            hard_limit = next_start - TWO_FRAMES_SEC

            if target_end >= hard_limit:
                cur["end"] = max(cur["start"] + 0.25, hard_limit)
            else:
                gap = next_start - target_end
                if gap < HALF_SECOND_SEC:
                    cur["end"] = max(cur["start"] + 0.25, hard_limit)
                else:
                    cur["end"] = target_end
        else:
            cur["end"] = target_end

    return adjusted


def assemble_srt_from_parts(
    parts: list[dict],
    output_path: Path,
    use_pro_timing: bool = True,
    global_offset_sec: float = 0.0,
):
    raw_entries = []
    for part in sorted(parts, key=lambda item: item["index"]):
        json_path = Path(part["json_path"])
        if not json_path.is_file():
            continue
        entries = json.loads(json_path.read_text(encoding="utf-8"))
        raw_entries.extend(entries)

    final_entries = apply_professional_timing_rules(
        raw_entries,
        use_pro_timing=use_pro_timing,
        global_offset_sec=global_offset_sec,
    )

    srt_lines = []
    for subtitle_index, entry in enumerate(final_entries, start=1):
        srt_lines.extend([
            str(subtitle_index),
            f"{format_srt_time(entry['start'])} --> {format_srt_time(entry['end'])}",
            entry["text"],
            "",
        ])

    output_path.write_text("\n".join(srt_lines), encoding="utf-8")
    return output_path


def parse_target_part_index(part_selector: str, total_parts: int) -> int | None:
    val = (part_selector or "").strip().lower()
    if not val or val in ("wszystkie", "all", "*"):
        return None
    try:
        num = int(val)
    except ValueError as exc:
        raise ValueError(
            "Numer kawalka musi byc slowem 'wszystkie' albo liczba od 1."
        ) from exc
    if num < 1 or num > total_parts:
        raise ValueError(
            f"Wybrano kawalek {num}, a dostepnych jest 1..{total_parts}."
        )
    return num - 1


def process_media_resumable(
    file_path: Path,
    model_name: str,
    source_lang: str,
    translate_to_polish,
    chunk_seconds: int,
    allow_resume: bool,
    use_vad: bool,
    use_denoise: bool,
    use_demucs: bool,
    use_pro_timing: bool,
    global_offset_sec: float,
    part_selector: str = "wszystkie",
    on_part_progress=None,
    log_cb=None,
) -> Path:
    job_dir = make_job_dir(file_path, source_lang, chunk_seconds, use_denoise, use_demucs=use_demucs)
    manifest_path = job_dir / "manifest.json"
    output_path = file_path.with_name(file_path.stem + ".pl.srt")

    manifest = load_manifest(manifest_path) if allow_resume else None
    if manifest is None:
        if job_dir.exists():
            shutil.rmtree(job_dir, ignore_errors=True)
        job_dir.mkdir(parents=True, exist_ok=True)
        parts = split_media_into_parts(
            file_path,
            job_dir,
            chunk_seconds,
            use_denoise=use_denoise,
            use_demucs=use_demucs,
            log_cb=log_cb,
        )
        manifest = {
            "source_file": str(file_path.resolve()),
            "source_lang": source_lang,
            "chunk_seconds": chunk_seconds,
            "use_demucs": bool(use_demucs),
            "parts": parts,
        }
        save_manifest(manifest_path, manifest)
    else:
        parts = manifest["parts"]
        done_count = sum(1 for p in parts if p.get("done"))
        if log_cb:
            log_cb(
                f"{file_path.name}: uzywam katalogu roboczego ({done_count}/{len(parts)} czesci ma zapisany wynik)."
            )

    total_parts = max(len(parts), 1)
    forced_idx = parse_target_part_index(part_selector, total_parts)

    if forced_idx is not None:
        parts[forced_idx]["done"] = False
        parts[forced_idx]["tokens"] = 0
        parts_to_run = [parts[forced_idx]]
        if log_cb:
            log_cb(
                f"{file_path.name}: ponowne przeliczanie kawalka {forced_idx + 1}/{total_parts} modelem '{model_name}'."
            )
    else:
        parts_to_run = [p for p in parts if not p.get("done")]

    base_tokens = sum(int(p.get("tokens", 0)) for p in parts if p.get("done"))

    if parts_to_run:
        for part in parts_to_run:
            part_idx = int(part["index"])
            if log_cb:
                log_cb(
                    f"{file_path.name}: kawalek {part_idx + 1}/{total_parts} "
                    f"(model {model_name}, VAD={'ON' if use_vad else 'OFF'})..."
                )

            last_part_tokens = 0
            model_holder = {"model": load_whisper_model_offline_first(model_name)}
            try:
                def local_cb(local_frac, seg_num, tok_num, idx=part_idx):
                    nonlocal last_part_tokens
                    last_part_tokens = int(tok_num)
                    if on_part_progress:
                        overall_frac = (idx + float(local_frac)) / total_parts
                        on_part_progress(
                            overall_frac,
                            last_part_tokens,
                            base_tokens + last_part_tokens,
                            idx + 1,
                            total_parts,
                            seg_num,
                        )

                last_part_tokens = transcribe_and_translate_part(
                    part,
                    model_holder["model"],
                    source_lang,
                    translate_to_polish,
                    use_vad=use_vad,
                    progress_callback=local_cb,
                )
                base_tokens += last_part_tokens
                save_manifest(manifest_path, manifest)
            finally:
                reset_memory_after_chunk(model_holder)

            if log_cb:
                log_cb(
                    f"{file_path.name}: ukonczono czesc {part_idx + 1}/{total_parts} "
                    f"(tokeny w czesci: {last_part_tokens}, lacznie: {base_tokens})."
                )

            if on_part_progress:
                on_part_progress(
                    (part_idx + 1) / total_parts,
                    last_part_tokens,
                    base_tokens,
                    part_idx + 1,
                    total_parts,
                    None,
                )
    else:
        if on_part_progress:
            on_part_progress(1.0, 0, base_tokens, total_parts, total_parts, None)

    if log_cb:
        log_cb(
            f"{file_path.name}: skladanie {total_parts} czesci w plik {output_path.name} "
            f"(lacznie tokenow: {base_tokens}, pro-timing={'ON' if use_pro_timing else 'OFF'})..."
        )
    assemble_srt_from_parts(
        parts,
        output_path,
        use_pro_timing=use_pro_timing,
        global_offset_sec=global_offset_sec,
    )
    gc.collect()
    return output_path


def process_text_resumable(
    file_path: Path,
    source_lang: str,
    translate_to_polish,
    allow_resume: bool,
    part_selector: str = "wszystkie",
    on_part_progress=None,
    log_cb=None,
) -> Path:
    job_dir = make_job_dir(file_path, source_lang, 0, False, use_demucs=False)
    manifest_path = job_dir / "manifest.json"
    output_path = file_path.with_name(f"{file_path.stem}.pl.txt")

    manifest = load_manifest(manifest_path) if allow_resume else None
    chunks = extract_chunks(file_path, log_cb=log_cb)
    total_chunks = max(len(chunks), 1)

    if manifest is None or len(manifest.get("parts", [])) != len(chunks):
        if job_dir.exists():
            shutil.rmtree(job_dir, ignore_errors=True)
        job_dir.mkdir(parents=True, exist_ok=True)
        parts = [
            {
                "index": idx,
                "txt_path": str(job_dir / f"chunk_{idx:05d}.txt"),
                "done": False,
                "chars": len(ch.strip()),
            }
            for idx, ch in enumerate(chunks)
        ]
        manifest = {
            "source_file": str(file_path.resolve()),
            "source_lang": source_lang,
            "parts": parts,
        }
        save_manifest(manifest_path, manifest)
    else:
        parts = manifest["parts"]

    forced_idx = parse_target_part_index(part_selector, total_chunks)
    if forced_idx is not None:
        parts[forced_idx]["done"] = False

    translated_chars = sum(int(p.get("chars", 0)) for p in parts if p.get("done"))

    for idx, (chunk, part) in enumerate(zip(chunks, parts), start=1):
        if part.get("done"):
            continue

        cleaned = chunk.strip()
        pl_chunk = translate_to_polish(cleaned).strip() if cleaned else ""

        Path(part["txt_path"]).write_text(pl_chunk, encoding="utf-8")
        part["done"] = True
        part_chars = len(cleaned)
        part["chars"] = part_chars
        translated_chars += part_chars
        save_manifest(manifest_path, manifest)

        if idx % 20 == 0 or idx == total_chunks or forced_idx is not None:
            gc.collect()
            if log_cb:
                log_cb(
                    f"{file_path.name}: fragment {idx}/{total_chunks} "
                    f"(znaki: {part_chars} / {translated_chars} lacznie)"
                )

        if on_part_progress:
            on_part_progress(
                min(idx / total_chunks, 0.99),
                part_chars,
                translated_chars,
                idx,
                total_chunks,
                None,
            )

    merged_parts = []
    for part in sorted(parts, key=lambda item: item["index"]):
        p_file = Path(part["txt_path"])
        if p_file.is_file():
            content = p_file.read_text(encoding="utf-8").strip()
            if content:
                merged_parts.append(content)

    output_path.write_text("\n\n".join(merged_parts) + "\n", encoding="utf-8")
    del chunks
    del merged_parts
    gc.collect()
    return output_path


def find_matching_media_for_srt(srt_path: Path) -> Path | None:
    stem = srt_path.stem
    candidate_stems = [stem]
    if stem.endswith(".pl"):
        candidate_stems.append(stem[:-3])

    for st in candidate_stems:
        for ext in MEDIA_EXTENSIONS:
            candidate = srt_path.with_name(st + ext)
            if candidate.is_file():
                return candidate
    return None


def find_matching_srt_for_media(media_path: Path) -> Path | None:
    for suffix in (".pl.srt", ".srt"):
        candidate = media_path.with_name(media_path.stem + suffix)
        if candidate.is_file():
            return candidate
    return None


def get_extensions_for_mode(mode_name: str) -> set[str]:
    if mode_name == "text":
        return TEXT_EXTENSIONS
    if mode_name == "tts":
        return SRT_EXTENSIONS
    return MEDIA_EXTENSIONS


def get_files_for_mode(path: Path, mode_name: str) -> list[Path]:
    allowed = get_extensions_for_mode(mode_name)
    if path.is_file():
        if path.suffix.lower() in allowed:
            return [path]
        if mode_name == "tts" and path.suffix.lower() in MEDIA_EXTENSIONS:
            matched_srt = find_matching_srt_for_media(path)
            return [matched_srt] if matched_srt else []
        return []

    return sorted(
        item
        for item in path.rglob("*")
        if item.is_file() and item.suffix.lower() in allowed
    )


def load_history():
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [str(item) for item in data]
    except (OSError, json.JSONDecodeError):
        pass
    return []


recent_paths = load_history()


def save_history():
    try:
        HISTORY_FILE.write_text(
            json.dumps(recent_paths, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except OSError as exc:
        log_message(f"Nie udalo sie zapisac historii: {exc}")


def refresh_history():
    recent_combo["values"] = recent_paths


def remember_path(path):
    path_string = str(path)
    if path_string in recent_paths:
        recent_paths.remove(path_string)
    recent_paths.insert(0, path_string)
    del recent_paths[MAX_RECENT_FILES:]
    save_history()
    refresh_history()
    recent_combo.set(path_string)


def use_recent_path(event=None):
    value = recent_combo.get()
    if value:
        selected_path.set(value)
        start_button.config(state="normal")
        status.set("Wybrano pozycje z historii.")


def choose_file():
    mode = active_mode.get()
    if mode == "text":
        title = "Wybierz plik tekstowy (.txt, .epub, .pdf)"
        filetypes = [("Teksty i ksiazki", "*.txt *.epub *.pdf"), ("Wszystkie pliki", "*.*")]
    elif mode == "tts":
        title = "Wybierz plik napisow (.srt)"
        filetypes = [("Napisy SRT", "*.srt"), ("Wszystkie pliki", "*.*")]
    else:
        title = "Wybierz plik audio lub wideo"
        filetypes = [
            ("Audio i wideo", "*.mp4 *.mkv *.avi *.mov *.webm *.mp3 *.wav *.m4a *.flac *.aac *.ogg *.opus"),
            ("Wszystkie pliki", "*.*"),
        ]

    filename = filedialog.askopenfilename(title=title, filetypes=filetypes)
    if filename:
        selected_path.set(filename)
        remember_path(Path(filename))
        start_button.config(state="normal")
        status.set("Wybrano plik.")


def choose_folder():
    folder = filedialog.askdirectory(title="Wybierz katalog z plikami")
    if folder:
        selected_path.set(folder)
        remember_path(Path(folder))
        start_button.config(state="normal")
        status.set("Wybrano katalog.")


def set_status(text):
    root.after(0, status.set, text)


def log_message(text):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    line = f"[{timestamp}] {text}"

    def update_log():
        log_box.configure(state="normal")
        log_box.insert("end", line + "\n")
        log_box.see("end")
        log_box.configure(state="disabled")

        try:
            with LOG_FILE.open("a", encoding="utf-8") as logfile:
                logfile.write(line + "\n")
        except OSError:
            pass

    root.after(0, update_log)


def set_progress(percent: float, details: str = ""):
    def update():
        clamped = min(max(float(percent), 0.0), 100.0)
        progress_bar["maximum"] = 100.0
        progress_value.set(clamped)
        progress_label.set(f"Postep: {int(round(clamped))}%{details}")

    root.after(0, update)


def toggle_monitoring():
    if monitor_enabled.get():
        monitor_enabled_event.set()
        log_message("Monitor CPU/RAM wlaczony.")
    else:
        monitor_enabled_event.clear()
        log_message("Monitor CPU/RAM wylaczony.")
    save_settings()


def on_option_changed(event=None):
    refresh_cache_labels()
    save_settings()


def select_tts_engine(engine_name: str):
    chosen = "dynamic" if engine_name == "dynamic" else "stable"
    tts_engine_mode.set(chosen)
    btn_tts_stable.config(relief="sunken" if chosen == "stable" else "raised")
    btn_tts_dynamic.config(relief="sunken" if chosen == "dynamic" else "raised")
    refresh_cache_labels()
    save_settings()
    if active_mode.get() == "tts":
        label_txt = (
            "Generuj polskiego lektora z .srt [Lektor dynamiczny / lektor_tts_d.py]"
            if chosen == "dynamic"
            else "Generuj polskiego lektora z .srt [Lektor stabilny / lektor_tts.py]"
        )
        start_button.config(text=label_txt)
        log_message(
            f"Wybrano silnik lektora: {'Lektor dynamiczny [TTS] (lektor_tts_d.py)' if chosen == 'dynamic' else 'Lektor stabilny (lektor_tts.py)'}."
        )


def apply_mode_ui(mode_name: str):
    active_mode.set(mode_name)

    btn_srt.config(relief="sunken" if mode_name == "srt" else "raised")
    btn_text.config(relief="sunken" if mode_name == "text" else "raised")
    btn_tts.config(relief="sunken" if mode_name == "tts" else "raised")

    srt_options_frame.pack_forget()
    text_options_frame.pack_forget()
    tts_options_frame.pack_forget()

    if mode_name == "srt":
        srt_options_frame.pack(fill="x", padx=12, pady=(4, 4), before=common_options_frame)
        start_button.config(text="Robienie SRT (transkrypcja + tlumaczenie PL)")
    elif mode_name == "text":
        text_options_frame.pack(fill="x", padx=12, pady=(4, 4), before=common_options_frame)
        start_button.config(text="Tlumacz ksiazke / tekst na PL")
    else:
        voices_now = list_available_voices()
        voice_combo["values"] = voices_now
        if voices_now and voice_choice.get() not in voices_now:
            voice_choice.set(voices_now[0])
        btn_tts_stable.config(relief="sunken" if tts_engine_mode.get() == "stable" else "raised")
        btn_tts_dynamic.config(relief="sunken" if tts_engine_mode.get() == "dynamic" else "raised")
        refresh_cache_labels()
        tts_options_frame.pack(fill="x", padx=12, pady=(4, 4), before=common_options_frame)
        start_button.config(
            text=(
                "Generuj polskiego lektora z .srt [Lektor dynamiczny / lektor_tts_d.py]"
                if tts_engine_mode.get() == "dynamic"
                else "Generuj polskiego lektora z .srt [Lektor stabilny / lektor_tts.py]"
            )
        )

    save_settings()


def monitor_process(stop_event):
    try:
        process = psutil.Process(os.getpid())

        while not stop_event.is_set():
            if not monitor_enabled_event.wait(timeout=0.5):
                continue

            process.cpu_percent(interval=None)
            started_at = time.monotonic()

            while not stop_event.wait(5):
                if not monitor_enabled_event.is_set():
                    break

                cpu_percent = process.cpu_percent(interval=None)
                memory_mb = process.memory_info().rss / (1024 * 1024)
                elapsed = int(time.monotonic() - started_at)

                log_message(
                    f"MONITOR - czas: {elapsed} s, "
                    f"CPU programu: {cpu_percent:.0f}%, "
                    f"RAM programu: {memory_mb:.0f} MB"
                )

    except (psutil.Error, OSError) as exc:
        log_message(f"Nie udalo sie odczytac uzycia CPU/RAM: {exc}")


def set_controls_enabled(enabled):
    state = "normal" if enabled else "disabled"
    btn_srt.config(state=state)
    btn_text.config(state=state)
    btn_tts.config(state=state)
    btn_tts_stable.config(state=state)
    btn_tts_dynamic.config(state=state)
    file_button.config(state=state)
    folder_button.config(state=state)
    recent_combo.config(state="readonly" if enabled else "disabled")
    model_combo.config(state="readonly" if enabled else "disabled")
    lang_combo.config(state="readonly" if enabled else "disabled")
    text_lang_combo.config(state="readonly" if enabled else "disabled")
    chunk_combo.config(state="readonly" if enabled else "disabled")
    voice_combo.config(state="readonly" if enabled else "disabled")
    part_entry.config(state=state)
    text_part_entry.config(state=state)
    offset_entry.config(state=state)
    demucs_checkbox.config(state=state)
    strip_voice_checkbox.config(state=state)
    denoise_checkbox.config(state=state)
    vad_checkbox.config(state=state)
    pro_timing_checkbox.config(state=state)
    tts_mix_checkbox.config(state=state)
    resume_checkbox.config(state=state)
    start_button.config(state=state)


def start_processing():
    path = Path(selected_path.get()).expanduser()

    if not path.exists():
        messagebox.showerror("Blad", "Wybrany plik lub katalog juz nie istnieje.")
        return

    mode_name = active_mode.get()
    engine_name = tts_engine_mode.get()
    model_name = model_choice.get()
    source_lang = source_lang_choice.get() if mode_name == "srt" else text_lang_choice.get()
    allow_resume = bool(resume_enabled.get())
    use_vad = bool(vad_enabled.get())
    use_denoise = bool(denoise_enabled.get())
    use_demucs = bool(demucs_enabled.get())
    use_pro_timing = bool(pro_timing_enabled.get())
    no_orig_voice = bool(strip_orig_voice.get())
    mix_tts_bg = bool(tts_mix_bg.get())
    part_selector = (part_choice.get() if mode_name == "srt" else text_part_choice.get()).strip() or "wszystkie"

    try:
        chunk_seconds = int(chunk_seconds_choice.get())
    except ValueError:
        chunk_seconds = 600

    try:
        global_offset_sec = int(offset_ms_choice.get().strip() or "0") / 1000.0
    except ValueError:
        messagebox.showerror("Blad", "Korekta (ms) musi byc liczba calkowita (np. 0, 250, -300).")
        return

    save_settings()
    set_controls_enabled(False)
    set_progress(0.0)
    status.set("Przygotowywanie...")
    engine_info = f" | silnik TTS: {'dynamiczny (lektor_tts_d.py)' if engine_name == 'dynamic' else 'stabilny (lektor_tts.py)'}" if mode_name == "tts" else ""
    log_message(
        f"Tryb: {mode_name.upper()}{engine_info} | sciezka: {path} | "
        f"Demucs: {'ON' if use_demucs else 'OFF'}"
    )

    def worker():
        monitor_stop = threading.Event()
        monitor_thread = threading.Thread(
            target=monitor_process,
            args=(monitor_stop,),
            daemon=True,
        )
        monitor_thread.start()

        try:
            files = get_files_for_mode(path, mode_name)
            if not files:
                if mode_name == "tts":
                    raise ValueError(
                        "W trybie Lektor wybierz plik napisow (.srt) lub katalog z plikami .srt."
                    )
                raise ValueError(
                    "Nie znaleziono plikow pasujacych do wybranego klawisza na otwarcie."
                )

            total = len(files)
            set_progress(0.0)
            log_message(f"Znaleziono plikow do przetworzenia: {total}")

            translate_to_polish = None
            if mode_name in ("srt", "text"):
                set_status("Wczytywanie tlumacza Argos...")
                translate_to_polish = build_translator_to_pl(source_lang)
                log_message(f"Tlumacz Argos gotowy ({source_lang} -> {TARGET_LANGUAGE}).")

            if mode_name == "srt":
                test_model = load_whisper_model_offline_first(model_name)
                del test_model
                gc.collect()
                root.after(0, refresh_cache_labels)

            outputs = []

            for number, file_path in enumerate(files, start=1):
                log_message(f"Przetwarzanie {number}/{total}: {file_path}")
                set_status(f"Przetwarzanie {number}/{total}: {file_path.name}")

                def update_progress(
                    fraction,
                    part_metric,
                    total_metric,
                    part_cur,
                    part_tot,
                    seg_num=None,
                    current=number,
                    is_txt=(mode_name == "text"),
                ):
                    file_fraction = ((current - 1) + float(fraction)) / max(total, 1)
                    overall_pct = file_fraction * 100.0

                    if is_txt:
                        details = (
                            f" | plik {current}/{total}"
                            f" | fragment {part_cur}/{part_tot}"
                            f" | znaki: {part_metric} / {total_metric} lacznie"
                        )
                    else:
                        seg_part = f" | seg: {seg_num}" if seg_num is not None else ""
                        details = (
                            f" | plik {current}/{total}"
                            f" | czesc {part_cur}/{part_tot}"
                            f"{seg_part}"
                            f" | tokeny: {part_metric} / {total_metric} lacznie"
                        )

                    set_progress(overall_pct, details)

                if mode_name == "srt":
                    output = process_media_resumable(
                        file_path=file_path,
                        model_name=model_name,
                        source_lang=source_lang,
                        translate_to_polish=translate_to_polish,
                        chunk_seconds=chunk_seconds,
                        allow_resume=allow_resume,
                        use_vad=use_vad,
                        use_denoise=use_denoise,
                        use_demucs=use_demucs,
                        use_pro_timing=use_pro_timing,
                        global_offset_sec=global_offset_sec,
                        part_selector=part_selector,
                        on_part_progress=update_progress,
                        log_cb=log_message,
                    )
                    outputs.append(output)

                elif mode_name == "text":
                    output = process_text_resumable(
                        file_path=file_path,
                        source_lang=source_lang,
                        translate_to_polish=translate_to_polish,
                        allow_resume=allow_resume,
                        part_selector=part_selector,
                        on_part_progress=update_progress,
                        log_cb=log_message,
                    )
                    outputs.append(output)

                else:
                    lektor_mod = get_active_lektor_module(engine_name)
                    chosen_voice = voice_choice.get().strip()
                    selected_voice_path = (
                        VOICES_DIR / chosen_voice
                        if chosen_voice and (VOICES_DIR / chosen_voice).is_file()
                        else None
                    )

                    def tts_line_cb(line_frac, line_cur, line_tot, wav_name, current=number):
                        file_fraction = ((current - 1) + float(line_frac)) / max(total, 1)
                        overall_pct = file_fraction * 100.0
                        set_progress(
                            overall_pct,
                            f" | plik {current}/{total} | linia {line_cur}/{line_tot} ({wav_name})",
                        )
                        set_status(f"Lektor: linia {line_cur}/{line_tot} ({wav_name})")

                    render_kwargs = {
                        "srt_path": file_path,
                        "model_path": selected_voice_path,
                        "voices_dir": VOICES_DIR,
                        "work_dir": WORK_DIR,
                        "resume": allow_resume,
                        "on_line_progress": tts_line_cb,
                        "log_cb": log_message,
                    }
                    if engine_name == "dynamic":
                        render_kwargs["enhance_voice"] = True

                    tts_wav = lektor_mod.render_voiceover_from_srt(**render_kwargs)
                    outputs.append(tts_wav)

                    if mix_tts_bg:
                        media_match = find_matching_media_for_srt(file_path)
                        bg_source = None
                        if no_orig_voice and media_match is not None:
                            bg_source = find_latest_job_bg_track(media_match)

                        if bg_source is not None:
                            log_message(
                                f"Uzywam sciezki bez oryginalnego glosu (muzyka + odglosy): {bg_source.name}"
                            )
                            mix_out_path = file_path.with_name(
                                f"{file_path.stem.removesuffix('.pl')}.pl_lektor_bez_glosu.wav"
                            )
                            if engine_name == "dynamic":
                                mixed_out = lektor_mod.mix_voiceover_with_media(
                                    media_path=bg_source,
                                    voiceover_wav=tts_wav,
                                    output_path=mix_out_path,
                                    bg_volume=0.35,
                                    voice_boost=1.35,
                                    use_dynamic_ducking=True,
                                    auto_bg_level=True,
                                    log_cb=log_message,
                                )
                            else:
                                mixed_out = lektor_mod.mix_voiceover_with_media(
                                    media_path=bg_source,
                                    voiceover_wav=tts_wav,
                                    output_path=mix_out_path,
                                    bg_volume=0.35,
                                    log_cb=log_message,
                                )
                            outputs.append(mixed_out)
                        elif media_match is not None:
                            if engine_name == "dynamic":
                                mixed_out = lektor_mod.mix_voiceover_with_media(
                                    media_path=media_match,
                                    voiceover_wav=tts_wav,
                                    bg_volume=0.25,
                                    voice_boost=1.35,
                                    use_dynamic_ducking=True,
                                    auto_bg_level=True,
                                    log_cb=log_message,
                                )
                            else:
                                mixed_out = lektor_mod.mix_voiceover_with_media(
                                    media_path=media_match,
                                    voiceover_wav=tts_wav,
                                    bg_volume=0.20,
                                    log_cb=log_message,
                                )
                            outputs.append(mixed_out)
                        else:
                            log_message(
                                f"Nie znaleziono pliku wideo/audio obok {file_path.name} - pominieto miks tla."
                            )

                set_progress((number / max(total, 1)) * 100.0, f" | plik {number}/{total}")
                log_message(f"Gotowe dla: {file_path.name}")
                gc.collect()

            root.after(0, lambda: finished(outputs))

        except Exception as exc:
            error_text = str(exc)
            if "Polacz internet" in error_text:
                error_text = "Polacz internet"
            log_message(f"BLAD: {error_text}\n{traceback.format_exc()}")
            root.after(0, lambda: failed(error_text))

        finally:
            monitor_stop.set()
            monitor_thread.join(timeout=2)
            gc.collect()

    threading.Thread(target=worker, daemon=True).start()


def finished(outputs):
    set_controls_enabled(True)
    refresh_cache_labels()
    status.set(f"Gotowe - utworzono {len(outputs)} plikow.")
    set_progress(100.0)
    log_message(f"Zakonczono. Utworzono plikow: {len(outputs)}")
    messagebox.showinfo("Zakonczono", "Utworzone pliki:\n" + "\n".join(str(item) for item in outputs))


def failed(error):
    set_controls_enabled(True)
    refresh_cache_labels()
    status.set("Polacz internet" if error == "Polacz internet" else "Wystapil blad. Szczegoly sa w logach.")
    messagebox.showerror("Blad", error)


initial_settings = load_settings()

root = tk.Tk()
root.title("Napisy, tlumaczenia i lektor PL")
root.geometry("940x860")
root.minsize(780, 680)

available_voices = list_available_voices()
default_voice = initial_settings["voice_model"]
if default_voice not in available_voices:
    default_voice = available_voices[0] if available_voices else ""

active_mode = tk.StringVar(value=initial_settings["active_mode"])
tts_engine_mode = tk.StringVar(value=initial_settings["tts_engine"])
selected_path = tk.StringVar()
status = tk.StringVar(value="Wybierz tryb i plik albo katalog.")
progress_value = tk.DoubleVar(value=0.0)
progress_label = tk.StringVar(value="Postep: 0%")
model_choice = tk.StringVar(value="small")
source_lang_choice = tk.StringVar(value="en")
text_lang_choice = tk.StringVar(value="en")
voice_choice = tk.StringVar(value=default_voice)
chunk_seconds_choice = tk.StringVar(value=str(initial_settings["chunk_seconds"]))
part_choice = tk.StringVar(value="wszystkie")
text_part_choice = tk.StringVar(value="wszystkie")
offset_ms_choice = tk.StringVar(value=str(initial_settings["offset_ms"]))
demucs_enabled = tk.BooleanVar(value=initial_settings["demucs_enabled"])
strip_orig_voice = tk.BooleanVar(value=initial_settings["strip_orig_voice"])
denoise_enabled = tk.BooleanVar(value=initial_settings["denoise_enabled"])
vad_enabled = tk.BooleanVar(value=initial_settings["vad_enabled"])
pro_timing_enabled = tk.BooleanVar(value=initial_settings["pro_timing_enabled"])
tts_mix_bg = tk.BooleanVar(value=initial_settings["tts_mix_bg"])
resume_enabled = tk.BooleanVar(value=initial_settings["resume_enabled"])
monitor_enabled = tk.BooleanVar(value=initial_settings["monitor_psutil"])
monitor_enabled_event = threading.Event()

if monitor_enabled.get():
    monitor_enabled_event.set()

menu_frame = tk.Frame(root)
menu_frame.pack(fill="x", padx=12, pady=(12, 6))

btn_srt = tk.Button(
    menu_frame,
    text="1. Robienie SRT",
    font=("TkDefaultFont", 10, "bold"),
    padx=14,
    pady=8,
    command=lambda: apply_mode_ui("srt"),
)
btn_srt.pack(side="left", padx=(0, 8))

btn_text = tk.Button(
    menu_frame,
    text="2. Tlumaczenie ksiazek",
    font=("TkDefaultFont", 10, "bold"),
    padx=14,
    pady=8,
    command=lambda: apply_mode_ui("text"),
)
btn_text.pack(side="left", padx=(0, 8))

btn_tts = tk.Button(
    menu_frame,
    text="3. Lektor",
    font=("TkDefaultFont", 10, "bold"),
    padx=14,
    pady=8,
    command=lambda: apply_mode_ui("tts"),
)
btn_tts.pack(side="left")

tk.Label(root, text="Wybrany plik lub katalog:").pack(pady=(6, 2))
tk.Entry(root, textvariable=selected_path, width=100, state="readonly").pack(fill="x", padx=12)

tk.Label(root, text="Ostatnio otwierane:").pack(pady=(8, 2))
recent_combo = ttk.Combobox(root, values=recent_paths, state="readonly")
recent_combo.pack(fill="x", padx=12)
recent_combo.bind("<<ComboboxSelected>>", use_recent_path)

srt_options_frame = tk.LabelFrame(root, text="Opcje robienia SRT i separacji sciezek", padx=8, pady=6)

srt_row1 = tk.Frame(srt_options_frame)
srt_row1.pack(fill="x", pady=(0, 4))

tk.Label(srt_row1, text="Model Whisper:").pack(side="left")
model_combo = ttk.Combobox(srt_row1, textvariable=model_choice, values=WHISPER_MODELS, state="readonly", width=10)
model_combo.pack(side="left", padx=(5, 10))

tk.Label(srt_row1, text="Jezyk -> PL:").pack(side="left")
lang_combo = ttk.Combobox(srt_row1, textvariable=source_lang_choice, values=SOURCE_LANGUAGES, state="readonly", width=5)
lang_combo.pack(side="left", padx=(5, 10))

tk.Label(srt_row1, text="Kawalek (s):").pack(side="left")
chunk_combo = ttk.Combobox(srt_row1, textvariable=chunk_seconds_choice, values=[str(v) for v in CHUNK_SECONDS_OPTIONS], state="readonly", width=6)
chunk_combo.pack(side="left", padx=(5, 10))
chunk_combo.bind("<<ComboboxSelected>>", on_option_changed)

tk.Label(srt_row1, text="Czesc:").pack(side="left")
part_entry = tk.Entry(srt_row1, textvariable=part_choice, width=9)
part_entry.pack(side="left", padx=(5, 10))

tk.Label(srt_row1, text="Korekta (ms):").pack(side="left")
offset_entry = tk.Entry(srt_row1, textvariable=offset_ms_choice, width=6)
offset_entry.pack(side="left", padx=5)

demucs_checkbox = tk.Checkbutton(
    srt_options_frame,
    text="Demucs: oddziel mowe (vocals) od muzyki i odglosow (no_vocals - zapisuje tlo w robocze/)",
    variable=demucs_enabled,
    command=on_option_changed,
)
demucs_checkbox.pack(anchor="w")

denoise_checkbox = tk.Checkbutton(
    srt_options_frame,
    text="Izoluj pasmo mowy i odszumiaj tlo w ffmpeg (100-7500 Hz + afftdn)",
    variable=denoise_enabled,
    command=on_option_changed,
)
denoise_checkbox.pack(anchor="w")

vad_checkbox = tk.Checkbutton(
    srt_options_frame,
    text="Filtr mowy VAD z marginesem (chroni poczatki zdan przed ucieciem)",
    variable=vad_enabled,
    command=on_option_changed,
)
vad_checkbox.pack(anchor="w")

pro_timing_checkbox = tk.Checkbutton(
    srt_options_frame,
    text="Profesjonalny timing SRT (start od slowa, +0.45 s na doczytanie, zamykanie luk)",
    variable=pro_timing_enabled,
    command=on_option_changed,
)
pro_timing_checkbox.pack(anchor="w")

text_options_frame = tk.LabelFrame(root, text="Opcje tlumaczenia ksiazek / tekstow", padx=8, pady=6)

tk.Label(text_options_frame, text="Jezyk -> PL:").pack(side="left")
text_lang_combo = ttk.Combobox(text_options_frame, textvariable=text_lang_choice, values=SOURCE_LANGUAGES, state="readonly", width=6)
text_lang_combo.pack(side="left", padx=(5, 14))

tk.Label(text_options_frame, text="Fragment (np. wszystkie lub 5):").pack(side="left")
text_part_entry = tk.Entry(text_options_frame, textvariable=text_part_choice, width=12)
text_part_entry.pack(side="left", padx=5)

tts_options_frame = tk.LabelFrame(root, text="Opcje lektora offline (z gotowego pliku .srt)", padx=8, pady=6)

engine_row = tk.Frame(tts_options_frame)
engine_row.pack(fill="x", pady=(0, 6))

tk.Label(engine_row, text="Tryb lektora:").pack(side="left", padx=(0, 8))

btn_tts_stable = tk.Button(
    engine_row,
    text="Lektor stabilny",
    font=("TkDefaultFont", 9, "bold"),
    padx=12,
    pady=4,
    command=lambda: select_tts_engine("stable"),
)
btn_tts_stable.pack(side="left", padx=(0, 8))

btn_tts_dynamic = tk.Button(
    engine_row,
    text="Lektor dynamiczny [TTS]",
    font=("TkDefaultFont", 9, "bold"),
    padx=12,
    pady=4,
    command=lambda: select_tts_engine("dynamic"),
)
btn_tts_dynamic.pack(side="left")

voice_row = tk.Frame(tts_options_frame)
voice_row.pack(fill="x", pady=(0, 4))

tk.Label(voice_row, text="Glos lektora PL:").pack(side="left")
voice_combo = ttk.Combobox(
    voice_row,
    textvariable=voice_choice,
    values=available_voices,
    state="readonly",
    width=36,
)
voice_combo.pack(side="left", padx=(6, 8))
voice_combo.bind("<<ComboboxSelected>>", on_option_changed)

tts_mix_checkbox = tk.Checkbutton(
    tts_options_frame,
    text="Miksuj lektora z tlem dzwiekowym (muzyka i odglosy)",
    variable=tts_mix_bg,
    command=on_option_changed,
)
tts_mix_checkbox.pack(anchor="w")

strip_voice_checkbox = tk.Checkbutton(
    tts_options_frame,
    text="Bez oryginalnego glosu: uzyj sciezki no_vocals z Demucs (muzyka + odglosy bez lektora oryginalu)",
    variable=strip_orig_voice,
    command=on_option_changed,
)
strip_voice_checkbox.pack(anchor="w")

common_options_frame = tk.Frame(root)
common_options_frame.pack(fill="x", padx=12, pady=(2, 4))

cache_label = tk.Label(common_options_frame, text="")
cache_label.pack(anchor="w", pady=(2, 2))
refresh_cache_labels()

resume_checkbox = tk.Checkbutton(
    common_options_frame,
    text="Kontynuuj od zapisanych kawalkow (ochrona przy zawieszeniu)",
    variable=resume_enabled,
    command=on_option_changed,
)
resume_checkbox.pack(anchor="w")

monitor_checkbox = tk.Checkbutton(
    common_options_frame,
    text="Monitoruj CPU i RAM - zapisuj pomiary do logu",
    variable=monitor_enabled,
    command=toggle_monitoring,
)
monitor_checkbox.pack(anchor="w")

button_frame = tk.Frame(root)
button_frame.pack(pady=6)

file_button = tk.Button(button_frame, text="Wybierz plik...", command=choose_file)
file_button.pack(side="left", padx=5)

folder_button = tk.Button(button_frame, text="Wybierz katalog...", command=choose_folder)
folder_button.pack(side="left", padx=5)

start_button = tk.Button(
    root,
    text="Robienie SRT (transkrypcja + tlumaczenie PL)",
    command=start_processing,
    state="disabled",
)
start_button.pack(pady=(0, 6))

progress_bar = ttk.Progressbar(root, variable=progress_value, maximum=100.0, mode="determinate")
progress_bar.pack(fill="x", padx=12)

tk.Label(root, textvariable=progress_label).pack(pady=(2, 3))
tk.Label(root, textvariable=status).pack(pady=(2, 6))

tk.Label(root, text="Logi:").pack(anchor="w", padx=12)
log_box = ScrolledText(root, height=11, state="disabled", wrap="word")
log_box.pack(fill="both", expand=True, padx=12, pady=(2, 12))

apply_mode_ui(active_mode.get() if active_mode.get() in ("srt", "text", "tts") else "srt")
root.mainloop()