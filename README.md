# 🎬 Argos GUI - Napisy, Tłumaczenia i Lektor PL (Offline Suite)

Lokalna aplikacja desktopowa (`tkinter`) do obróbki multimediów oraz dokumentów tekstowych w trybie **offline-first**. Łączy rozpoznawanie mowy (ASR), tłumaczenie na język polski, separację ścieżek dźwiękowych AI oraz syntezę mowy (TTS) z miksowaniem z materiałem wideo/audio.

---

## ✨ Główne funkcjonalności

Aplikacja działa w trzech głównych trybach w interfejsie graficznym (`napisy_gui.py`):

1. **🎙️ Robienie SRT (Transkrypcja + Tłumaczenie PL)**
   * Obsługa wideo i audio: `.mp4`, `.mkv`, `.avi`, `.mov`, `.webm`, `.mp3`, `.wav`, `.m4a`, `.flac`, `.aac`, `.ogg`, `.opus`.
   * Transkrypcja przez **Faster-Whisper** (`tiny`, `base`, `small`, `medium`, `large-v3`) z obsługą znaczników czasowych słów (`word_timestamps`).
   * Tłumaczenie z języków **EN / DE / FR -> PL** przez lokalny **Argos Translate** (wraz z zasobami **Stanza**).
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
   * **Ścieżka bez oryginalnego głosu:** wykorzystanie wyodrębnionego przez **Demucs** pliku `no_vocals.wav` (muzyka i odgłosy bez lektora oryginału) do miksu z polskim lektorem.

---

## 🔄 Schemat działania aplikacji

Skrypt startowy `napisy.sh` ustawia zmienne środowiskowe (`HF_HUB_OFFLINE=1` oraz lokalne katalogi cache) i uruchamia `napisy_gui.py`, gdzie wybierasz jeden z trzech trybów:

* **1. 🎙️ Robienie SRT**
  * `ffmpeg` dzieli materiał na kawałki i opcjonalnie stosuje filtr pasma mowy (`100–7500 Hz` + `afftdn`).
  * Opcjonalnie **Demucs** (`htdemucs` na CPU) rozdziela dźwięk na `vocals_16k.wav` oraz `no_vocals.wav`.
  * **Faster-Whisper** (`int8` na CPU, z opcjonalnym VAD i `word_timestamps`) wykonuje transkrypcję.
  * **Argos Translate** (z zasobami **Stanza**) tłumaczy tekst na język polski, a postęp zapisywany jest w `manifest.json`.
  * Na koniec składany jest plik `.pl.srt` z regułami timingu i korektą przesunięcia.

* **2. 📚 Tłumaczenie książek**
  * Moduł `tlumaczenia_tekstowe.py` wyciąga fragmenty z pliku `.txt`, `.epub` lub `.pdf`.
  * **Argos Translate** tłumaczy fragmenty na język polski z zapisem stanu w `manifest.json`.
  * Z przetłumaczonych części składany jest plik wynikowy `.pl.txt`.

* **3. 🗣️ Lektor TTS**
  * Aplikacja parsuje wpisy i znaczniki czasu z pliku `.srt`.
  * Wybrany silnik (`lektor_tts.py` w trybie stabilnym albo `lektor_tts_d.py` w trybie dynamicznym) generuje kwestie przez **Piper TTS** (`*.onnx`).
  * `ffmpeg` (`adelay` + `amix`) układa kwestie w czasie i zapisuje `.pl_lektor.wav`.
  * Opcjonalnie ścieżka lektora jest miksowana z oryginalnym nagraniem lub z `no_vocals.wav` (z obsługą sidechain duckingu w trybie dynamicznym).

---

## 💻 Architektura i poziom lokalny (Offline-First)

Projekt jest przystosowany do pracy lokalnej bez konieczności stałego połączenia z internetem po pobraniu zasobów:

* **Katalog bazowy:** domyślnie `/media/internet/Ariva_dysk/argos` (do dostosowania w `napisy.sh`, `napisy_gui.py`, `lektor_tts.py` oraz `lektor_tts_d.py`).
* **Lokalne katalogi cache i plików roboczych:**
  * `XDG_DATA_HOME` -> `.../data` (pakiety Argos Translate)
  * `HF_HOME` -> `.../huggingface` (modele Faster-Whisper)
  * `TORCH_HOME` -> `.../torch_home` (modele Demucs)
  * `STANZA_RESOURCES_DIR` -> `.../stanza_resources` (zasoby językowe Stanza)
  * `TMPDIR` oraz `PIP_CACHE_DIR` -> `.../tmp` oraz `.../pip_cache`
  * `piper_voices/` -> modele głosowe Piper (`*.onnx`)
  * `robocze/` -> katalogi zadań z `manifest.json`, kawałkami audio i wynikami separacji
* **Kontrola dostępu do sieci:** zmienne `HF_HUB_OFFLINE=1` i `TRANSFORMERS_OFFLINE=1` wymuszają tryb offline, a tymczasowe przełączenie na tryb online następuje tylko przy brakującym modelu, gdy wykryte jest połączenie z internetem.
* **Logi i stan GUI:** ustawienia zapisywane są w `napisy_settings.json`, historia ścieżek w `recent_files.json`, a przebieg pracy i pomiary CPU/RAM (`psutil`) w `napisy.log`.

---

## 🛠️ Co musi być zainstalowane

### 1. Narzędzia systemowe
```bash
sudo apt update
sudo apt install -y ffmpeg python3-venv python3-tk
```
Pakiet `ffmpeg` dostarcza również `ffprobe` używany do wykrywania ścieżek audio i pomiaru głośności.

### 2. Środowisko wirtualne Pythona i pakiety
```bash
python3 -m venv /media/internet/Ariva_dysk/argos/venv
source /media/internet/Ariva_dysk/argos/venv/bin/activate

pip install --upgrade pip
pip install faster-whisper argostranslate stanza psutil piper-tts demucs
```
*(W przypadku plików `.epub` i `.pdf` upewnij się, że w środowisku są doinstalowane biblioteki używane przez moduł `tlumaczenia_tekstowe.py`).*

### 3. Modele głosowe Piper TTS
Umieść pliki modeli głosowych `*.onnx` (wraz z odpowiadającymi im plikami `*.onnx.json`) w katalogu:
```text
/media/internet/Ariva_dysk/argos/piper_voices/
```

### 4. Uruchomienie
```bash
chmod +x napisy.sh
./napisy.sh
```

Wywołanie samego skryptu lektora z terminala:
```bash
python lektor_tts.py /sciezka/do/napisow.pl.srt [plik_wideo_lub_audio]
python lektor_tts_d.py /sciezka/do/napisow.pl.srt [plik_wideo_lub_audio]
```
```bash
sudo apt update
sudo apt install -y ffmpeg python3-venv python3-tk
