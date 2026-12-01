# 🎬 Argos GUI - Napisy, Tłumaczenia i Lektor PL (Offline Suite)

Lokalna aplikacja desktopowa (`tkinter`) do obróbki multimediów oraz dokumentów tekstowych w trybie **offline-first**[cite: 3, 4]. Łączy rozpoznawanie mowy (ASR), tłumaczenie na język polski, separację ścieżek dźwiękowych AI oraz syntezę mowy (TTS) z miksowaniem z materiałem wideo/audio[cite: 1, 2, 3, 4].

---

## ✨ Główne funkcjonalności

Aplikacja działa w trzech głównych trybach w interfejsie graficznym (`napisy_gui.py`):

1. **🎙️ Robienie SRT (Transkrypcja + Tłumaczenie PL)**
   * Obsługa wideo i audio: `.mp4`, `.mkv`, `.avi`, `.mov`, `.webm`, `.mp3`, `.wav`, `.m4a`, `.flac`, `.aac`, `.ogg`, `.opus`.
   * Transkrypcja przez **Faster-Whisper** (`tiny`, `base`, `small`, `medium`, `large-v3`) z obsługą znaczników czasowych słów (`word_timestamps`).
   * Tłumaczenie z języków **EN / DE / FR → PL** przez lokalny **Argos Translate** (wraz z zasobami **Stanza**).
   * **Wznawianie pracy (Resumable):** podział na kawałki (np. co 600 s) i zapis postępu w `manifest.json` z możliwością ponownego przeliczenia wybranej części.
   * **Obróbka audio i separacja ścieżek:** filtr pasma mowy i odszumianie `ffmpeg` (`100–7500 Hz` + `afftdn`), filtr **VAD** oraz separacja mowy i tła przez **Demucs** (`htdemucs`).
   * **Timing napisów:** start od pierwszego słowa z marginesem, doliczanie `+0.45 s` na doczytanie, pilnowanie minimalnego odstępu między planszami oraz globalna korekta w milisekundach.

2. **📚 Tłumaczenie książek i tekstów**
   * Tłumaczenie plików tekstowych (`.txt`, `.epub`, `.pdf` przez moduł `tlumaczenia_tekstowe.py`) z podziałem na fragmenty, zapisem postępu w `manifest.json` i składaniem wyniku do `.pl.txt`.

3. **🗣️ Polski Lektor Offline (TTS)**
   * Generowanie ścieżki lektorskiej (`.pl_lektor.wav`) z napisów `.srt` za pomocą **Piper TTS** (lokalne modele `*.onnx`).
   * **Dwa silniki lektora:**
     * **Lektor stabilny (`lektor_tts.py`):** synteza Pipera z dopasowaniem tempa (`atempo`, domyślnie maks. `1.30x`) i miksem ze ścieżką wideo/audio.
     * **Lektor dynamiczny (`lektor_tts_d.py`):** dobór parametrów prozodycznych wg interpunkcji (`!`, `?`, `...`), korekcja EQ/kompresor/limiter, automatyczny dobór głośności tła (`volumedetect`) oraz **sidechain ducking** (ściszanie tła pod mową lektora).
   * **Ścieżka bez oryginalnego głosu:** wykorzystanie wyodrębnionego przez **Demucs** pliku `no_vocals.wav` (muzyka i odgłosy bez lektora oryginału) do miksu z polskim lektorem[cite: 1, 2, 4].

---

## 🔄 Schemat działania aplikacji

```text
[Skrypt startowy napisy.sh]
       │
       ▼
[Zmienne środowiskowe (HF_HUB_OFFLINE=1, lokalne katalogi cache) + napisy_gui.py]
       │
       ├──▶ 1. 🎙️ Robienie SRT
       │        ├─▶ ffmpeg (podział na kawałki + opcjonalny filtr 100-7500 Hz / afftdn)
       │        ├─▶ [Opcjonalnie] Demucs (htdemucs CPU) -> vocals_16k.wav + no_vocals.wav
       │        ├─▶ Faster-Whisper (int8 CPU, VAD, word_timestamps)
       │        ├─▶ Argos Translate + Stanza (EN/DE/FR -> PL) + zapis manifest.json
       │        └─▶ Składanie i timing SRT -> plik.pl.srt
       │
       ├──▶ 2. 📚 Tłumaczenie książek
       │        ├─▶ Ekstrakcja fragmentów (.txt / .epub / .pdf)
       │        ├─▶ Argos Translate -> PL + zapis manifest.json
       │        └─▶ Złożenie wyniku -> plik.pl.txt
       │
       └──▶ 3. 🗣️ Lektor TTS
                ├─▶ Parsowanie napisów .srt
                ├─▶ Piper TTS (*.onnx): lektor_tts.py (stabilny) lub lektor_tts_d.py (dynamiczny)
                ├─▶ ffmpeg adelay + amix -> plik.pl_lektor.wav
                └─▶ [Opcjonalnie] Miks z oryginałem lub no_vocals.wav (z sidechain duckingiem)
```[cite: 1, 2, 3, 4]

---

## 💻 Architektura i poziom lokalny (Offline-First)

Projekt jest przystosowany do pracy lokalnej bez konieczności stałego połączenia z internetem po pobraniu zasobów:

* **Katalog bazowy:** domyślnie `/media/internet/Ariva_dysk/argos` (do dostosowania w `napisy.sh`, `napisy_gui.py`, `lektor_tts.py` oraz `lektor_tts_d.py`).
* **Lokalne katalogi cache i plików roboczych:**
  * `XDG_DATA_HOME` → `.../data` (pakiety Argos Translate)
  * `HF_HOME` → `.../huggingface` (modele Faster-Whisper)
  * `TORCH_HOME` → `.../torch_home` (modele Demucs)
  * `STANZA_RESOURCES_DIR` → `.../stanza_resources` (zasoby językowe Stanza)
  * `TMPDIR` oraz `PIP_CACHE_DIR` → `.../tmp` oraz `.../pip_cache`
  * `piper_voices/` → modele głosowe Piper (`*.onnx`)
  * `robocze/` → katalogi zadań z `manifest.json`, kawałkami audio i wynikami separacji
* **Kontrola dostępu do sieci:** zmienne `HF_HUB_OFFLINE=1` i `TRANSFORMERS_OFFLINE=1` wymuszają tryb offline[cite: 3, 4], a tymczasowe przełączenie na tryb online następuje tylko przy brakującym modelu, gdy wykryte jest połączenie z internetem[cite: 4].
* **Logi i stan GUI:** ustawienia zapisywane są w `napisy_settings.json`, historia ścieżek w `recent_files.json`, a przebieg pracy i pomiary CPU/RAM (`psutil`) w `napisy.log`[cite: 4].

---

## 🛠️ Co musi być zainstalowane

### 1. Narzędzia systemowe
```bash
sudo apt update
sudo apt install -y ffmpeg python3-venv python3-tk
