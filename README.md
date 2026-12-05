<div align="center">

<img src="https://capsule-render.vercel.app/api?type=waving&color=0:0f172a,50:1e3a8a,100:0284c7&height=170&section=header&text=Argos%20GUI&fontSize=42&fontColor=ffffff&animation=twinkling&desc=Lokalny%20pakiet%20ASR%2C%20t%C5%82umacze%C5%84%20PL%20i%20lektora%20TTS%20(Offline-First)&descAlign=50&descAlignY=72" alt="Argos GUI Banner" />

<br />

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Tkinter](https://img.shields.io/badge/GUI-Tkinter-2563EB?style=for-the-badge)
![Faster-Whisper](https://img.shields.io/badge/ASR-Faster--Whisper-0F766E?style=for-the-badge)
![Argos Translate](https://img.shields.io/badge/Translation-Argos%20Translate-4338CA?style=for-the-badge)
![Piper TTS](https://img.shields.io/badge/TTS-Piper%20%26%20Demucs-7C3AED?style=for-the-badge)
![FFmpeg](https://img.shields.io/badge/Audio%20%2F%20Video-FFmpeg-007808?style=for-the-badge&logo=ffmpeg&logoColor=white)
![Mode](https://img.shields.io/badge/Mode-Offline--First-16A34A?style=for-the-badge)

</div>

**Lokalny pakiet desktopowy do automatycznych napisów, tłumaczeń na język polski oraz syntezy mowy lektorskiej (TTS) bez konieczności stałego połączenia z chmurą.**

[Główne funkcje](#główne-funkcje) •
[Schemat działania](#schemat-działania-aplikacji) •
[Architektura offline](#architektura-i-poziom-lokalny-offline-first) •
[Instalacja i start](#instalacja-i-uruchomienie) •
[Tryb CLI](#uruchamianie-z-terminala-cli)

## Główne funkcje

Aplikacja integruje narzędzia przetwarzania mowy, tłumaczenia oraz syntezy głosu we wspólnym interfejsie graficznym (`napisy_gui.py`) zorientowanym na pracę **offline-first**:

### 1. Robienie SRT (Transkrypcja + Tłumaczenie PL)

* **Szeroka obsługa formatów:** przetwarzanie plików wideo (`.mp4`, `.mkv`, `.avi`, `.mov`, `.webm`) oraz audio (`.mp3`, `.wav`, `.m4a`, `.flac`, `.aac`, `.ogg`, `.opus`).
* **Rozpoznawanie mowy (ASR):** transkrypcja przez **Faster-Whisper** (`tiny`, `base`, `small`, `medium`, `large-v3`) z obsługą znaczników czasowych słów (`word_timestamps`).
* **Lokalne tłumaczenie na język polski:** tłumaczenie z języków **EN / DE / FR -> PL** przy użyciu **Argos Translate** (wraz z zasobami **Stanza**).
* **Wznawianie i przeliczanie zadań:** podział materiału na fragmenty (np. co `600 s`), zapis postępu w `manifest.json` oraz możliwość ponownego przeliczenia wybranej części bez utraty reszty pracy.
* **Obróbka audio i separacja ścieżek:** filtr pasma mowy i odszumianie `ffmpeg` (`100–7500 Hz` + `afftdn`), filtr **VAD** oraz rozdzielanie ścieżek przez **Demucs** (`htdemucs`).
* **Precyzyjny timing napisów:** start od pierwszego słowa z marginesem, doliczanie `+0.45 s` na doczytanie, zachowanie minimalnego odstępu między planszami oraz globalna korekta przesunięcia w milisekundach.

### 2. Tłumaczenie książek i tekstów

* **Przetwarzanie dokumentów:** obsługa plików `.txt`, `.epub` oraz `.pdf` za pośrednictwem modułu `tlumaczenia_tekstowe.py`.
* **Bezpieczne składanie wyniku:** podział na fragmenty, zapis stanu w `manifest.json` i generowanie wynikowego pliku `.pl.txt`.

### 3. Polski Lektor Offline (TTS)

* **Synteza mowy w języku polskim:** generowanie ścieżki lektorskiej (`.pl_lektor.wav`) na podstawie plików `.srt` z wykorzystaniem **Piper TTS** (lokalne modele `*.onnx`).
* **Dwa silniki lektora:**
  * **Lektor stabilny (`lektor_tts.py`):** synteza Pipera z dopasowaniem tempa (`atempo`, domyślnie maks. `1.30x`) oraz miksem z oryginalnym materiałem wideo/audio.
  * **Lektor dynamiczny (`lektor_tts_d.py`):** dostosowanie parametrów prozodycznych do interpunkcji (`!`, `?`, `...`), korekcja EQ, kompresor i limiter, automatyczny pomiar głośności tła (`volumedetect`) oraz **sidechain ducking** (ściszanie tła pod mową lektora).
* **Ścieżka bez oryginalnego głosu:** możliwość wykorzystania wyodrębnionej przez **Demucs** ścieżki `no_vocals.wav` (muzyka i efekty dźwiękowe bez głosu oryginalnego lektora) do miksu z polskim lektorem.

## Schemat działania aplikacji

Skrypt startowy `napisy.sh` konfiguruje zmienne środowiskowe (w tym `HF_HUB_OFFLINE=1` oraz lokalne katalogi cache) i uruchamia `napisy_gui.py`, udostępniając trzy główne ścieżki przetwarzania:

```text
                        +-----------------------+
                        |       napisy.sh       |
                        |  (env offline + GUI)  |
                        +-----------+-----------+
                                    |
                                    v
                        +-----------------------+
                        |     napisy_gui.py     |
                        +-----+-----+-----+-----+
                              |     |     |
         +--------------------+     |     +--------------------+
         |                          |                          |
         v                          v                          v
+-----------------+        +-----------------+        +-----------------+
| 1. Robienie SRT |        | 2. Tłumaczenie  |        |  3. Lektor TTS  |
+--------+--------+        +--------+--------+        +--------+--------+
         |                          |                          |
         v                          v                          v
 ffmpeg (cięcie/filtr)     tlumaczenia_tekstowe.py    Parsowanie *.srt
         |                          |                          |
         v                          v                          v
 Demucs (vocals /           Argos Translate +          Piper TTS (*.onnx)
 no_vocals - opcjonalnie)     manifest.json             (stabilny / dyn.)
         |                          |                          |
         v                          v                          v
 Faster-Whisper             Składanie do *.pl.txt      ffmpeg (adelay,
 (int8, VAD, timestamps)                               amix, ducking)
         |                                                     |
         v                                                     v
 Argos Translate + Stanza                               *.pl_lektor.wav +
 + manifest.json -> *.pl.srt                            miksy audio/wideo
```

### Przebieg w poszczególnych trybach

* **Robienie SRT:** podział nagrania przez `ffmpeg` i opcjonalne filtrowanie pasma mowy (`100–7500 Hz` + `afftdn`), opcjonalna separacja na `vocals_16k.wav` i `no_vocals.wav` w **Demucs** (`htdemucs` na CPU), transkrypcja w **Faster-Whisper** (`int8` na CPU z opcjonalnym VAD i `word_timestamps`), tłumaczenie na język polski w **Argos Translate** (z zasobami **Stanza**) z zapisem postępu w `manifest.json` oraz złożenie końcowego pliku `.pl.srt`.
* **Tłumaczenie książek:** ekstrakcja treści z `.txt`, `.epub` lub `.pdf` w `tlumaczenia_tekstowe.py`, tłumaczenie fragmentów w **Argos Translate** z kontrolą stanu w `manifest.json` i zapis do `.pl.txt`.
* **Lektor TTS:** wczytanie wpisów i znaczników czasu z `.srt`, wygenerowanie kwestii głosowych przez `lektor_tts.py` lub `lektor_tts_d.py` w **Piper TTS**, ułożenie ścieżki na osi czasu przez `ffmpeg` (`adelay` + `amix`) do `.pl_lektor.wav` oraz opcjonalny miks z oryginałem lub `no_vocals.wav`.

## Architektura i poziom lokalny (Offline-First)

Projekt jest zaprojektowany pod kątem pracy na własnym dysku po wstępnym pobraniu modeli i pakietów językowych:

* **Katalog bazowy:** ustawiany np. przez zmienną środowiskową `ARGOS_BASE_DIR` lub domyślny katalog roboczy projektu / dysku lokalnego (np. `/path/to/argos_workspace` — zaktualizuj ścieżkę pod własne środowisko w `napisy.sh` oraz skryptach Pythona).
* **Lokalne katalogi cache i danych:**
  * `XDG_DATA_HOME` -> `<BASE_DIR>/data` (pakiety **Argos Translate**)
  * `HF_HOME` -> `<BASE_DIR>/huggingface` (modele **Faster-Whisper**)
  * `TORCH_HOME` -> `<BASE_DIR>/torch_home` (modele **Demucs**)
  * `STANZA_RESOURCES_DIR` -> `<BASE_DIR>/stanza_resources` (zasoby językowe **Stanza**)
  * `TMPDIR` oraz `PIP_CACHE_DIR` -> `<BASE_DIR>/tmp` oraz `<BASE_DIR>/pip_cache`
  * `<BASE_DIR>/piper_voices/` -> modele głosowe **Piper TTS** (`*.onnx` oraz `*.onnx.json`)
  * `<BASE_DIR>/robocze/` -> katalogi zadań zawierające `manifest.json`, kawałki audio i pliki separacji
* **Tryb offline i awaryjny dostęp do sieci:** zmienne `HF_HUB_OFFLINE=1` oraz `TRANSFORMERS_OFFLINE=1` wymuszają pracę offline; dostęp do sieci jest uruchamiany tymczasowo wyłącznie wtedy, gdy brakuje wymaganego modelu i aktywne jest połączenie internetowe.
* **Stan aplikacji i logi:** konfiguracja GUI zapisywana jest w `napisy_settings.json`, historia ostatnich plików w `recent_files.json`, a logi działania wraz z monitorowaniem CPU/RAM (`psutil`) w `napisy.log`.

## Instalacja i uruchomienie

### 1. Narzędzia systemowe

```bash
sudo apt update
sudo apt install -y ffmpeg python3-venv python3-tk
```

Pakiet `ffmpeg` dostarcza również `ffprobe` wykorzystywany do inspekcji ścieżek audio oraz pomiaru głośności.

### 2. Środowisko wirtualne Pythona i zależności

```bash
export ARGOS_BASE_DIR="/path/to/argos_workspace"
mkdir -p "$ARGOS_BASE_DIR"

python3 -m venv "$ARGOS_BASE_DIR/venv"
source "$ARGOS_BASE_DIR/venv/bin/activate"

pip install --upgrade pip
pip install faster-whisper argostranslate stanza psutil piper-tts demucs
```

> Dla plików `.epub` oraz `.pdf` doinstaluj biblioteki obsługiwane przez moduł `tlumaczenia_tekstowe.py` w Twoim środowisku.

### 3. Modele głosowe Piper TTS

Umieść pliki modeli głosowych `*.onnx` wraz z odpowiadającymi im plikami `*.onnx.json` w katalogu:

```text
<ARGOS_BASE_DIR>/piper_voices/
```

### 4. Uruchomienie aplikacji

```bash
git clone https://github.com/bashservice/Argos_GUI.git
cd Argos_GUI

chmod +x napisy.sh
./napisy.sh
```

## Uruchamianie z terminala (CLI)

Skrypty lektora można uruchamiać bezpośrednio z linii poleceń:

```bash
python lektor_tts.py /path/to/napisy.pl.srt [/path/to/wideo_lub_audio]
python lektor_tts_d.py /path/to/napisy.pl.srt [/path/to/wideo_lub_audio]
```
