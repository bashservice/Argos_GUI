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
 <img src="https://img.shields.io/badge/Platform-Linux-FCC624?style=for-the-badge&logo=linux&logoColor=black" alt="Linux" />

<p>
  <a href="#szybki-start">Szybki start</a> •
  <a href="#architektura-i-funkcje">Architektura i funkcje</a> •
  <a href="#przeplywy-pracy">Przepływy pracy</a> •
  <a href="#pliki-i-konfiguracja">Pliki i konfiguracja</a> •
  <a href="#licencja-i-zaleznosci-zewnetrzne">Licencja</a>
</p>

</div>

---

## Przegląd projektu

**Argos GUI** to lokalny pakiet narzędziowy oparty na **Pythonie i Tkinterze**, zaprojektowany do automatycznego generowania napisów, tłumaczenia na język polski oraz tworzenia ścieżek lektorskich (TTS) bez wysyłania danych do chmury.

Projekt składa się z dwóch głównych aplikacji desktopowych oraz skryptu pomocniczego:

1. **Menadżer napisów, tłumaczeń i lektora (`napisy_gui.py`)** — kompletny potok pracy nad materiałami wideo/audio i plikami `.srt`: separacja wokalu (`Demucs`), transkrypcja (`Faster-Whisper`), tłumaczenie (`Argos Translate`), korekta czasów, generowanie mowy lektorskiej (`Piper TTS`) oraz miksowanie ścieżki audio/wideo (`FFmpeg`).
2. **Tłumacz tekstów i dokumentów (`tlumaczenia_tekstowe.py`)** — narzędzie do tłumaczenia plików **`.txt`**, **`.epub`** oraz **`.pdf`** na język polski (lub inny wybrany język) z podziałem na fragmenty, podglądem na żywo, wznowieniem przerwanej pracy (`manifest.json`) i eksportem wyniku.
3. **Skrypt startowy (`napisy.sh`)** — wygodne uruchomienie środowiska lokalnego.

---

## Szybki start

### 1. Wymagania systemowe i środowiska wirtualne

W projekcie wykorzystuje się środowisko wirtualne Pythona (np. `.venv_napisy`) oraz narzędzia zewnętrzne (np. `ffmpeg`, `ffprobe`, `piper` oraz modele głosowe `.onnx`).

Przykładowa konfiguracja środowiska i ścieżek roboczych (zanonimizowana — dopasuj ją do własnego katalogu domowego i dysków):

```bash
export ARGOS_BASE_DIR="${HOME}/Argos_GUI"
export ARGOS_WORK_DIR="/path/to/workspace/napisy_work"
export ARGOS_VENV_PYTHON="/path/to/venvs/.venv_napisy/bin/python"
export PIPER_BIN="/path/to/piper/piper"
export PIPER_MODEL_PL="/path/to/piper/models/pl_PL-gosia-medium.onnx"
```

### 2. Uruchomienie aplikacji

```bash
# Uruchomienie głównego interfejsu napisów i lektora
python3 napisy_gui.py

# Uruchomienie modułu tłumaczenia plików tekstowych / EPUB / PDF
python3 tlumaczenia_tekstowe.py
```

---

## Architektura i funkcje

### 1. Potok napisów, tłumaczeń i lektora (`napisy_gui.py`)

* **Etapy przetwarzania:**
  * separacja muzyki/tła i głosu przez **Demucs** (`htdemucs` lub inne modele),
  * rozpoznawanie mowy i generowanie napisów przez **Faster-Whisper** (wybór modelu, języka, urządzenia `cuda`/`cpu`, typu obliczeń),
  * tłumaczenie segmentów napisów przez **Argos Translate**,
  * ręczna edycja i korekta napisów oraz synchronizacja czasów.
* **Praca na fragmentach i wznawianie (`manifest.json`):**
  * podział długich materiałów na segmenty/chunki,
  * zapisywanie postępu każdego etapu w `manifest.json`,
  * możliwość wznowienia przerwanej pracy lub ponownego przeliczenia wybranych fragmentów.
* **Lektor TTS i miksowanie (`Piper` + `FFmpeg`):**
  * synteza mowy w języku polskim z wykorzystaniem modeli `.onnx` (`piper`),
  * dopasowanie tempa / długości kwestii lektorskich,
  * miksowanie lektora z podkładem/ścieżką oryginalną i eksport do pliku audio lub wideo poprzez `FFmpeg`.
* **Monitorowanie i stabilność:**
  * podgląd logów w czasie rzeczywistym,
  * kontrola użycia zasobów systemowych (`psutil`, jeśli zainstalowane),
  * bezpieczne zatrzymywanie zadań w tle.

### 2. Tłumacz tekstów i dokumentów (`tlumaczenia_tekstowe.py`)

* **Obsługiwane formaty wejściowe:**
  * pliki tekstowe **`.txt`**,
  * książki elektroniczne **`.epub`**,
  * dokumenty **`.pdf`**.
* **Funkcje pracy z tekstem:**
  * automatyczny lub ręczny podział tekstu na fragmenty,
  * obsługa i podział zdań (z opcjonalnym wsparciem `Stanza` / `nltk` / reguł interpunkcyjnych, jeśli dostępne),
  * podgląd tekstu źródłowego i przetłumaczonego w interfejsie GUI,
  * zapis stanu w `manifest.json` z możliwością kontynuacji tłumaczenia od ostatniego gotowego fragmentu,
  * zapis gotowego tłumaczenia do pliku wynikowego.

---

## Przepływy pracy

```text
[Wideo / Audio / SRT]
        │
        ▼
 (Demucs - separacja) ──► (Faster-Whisper - transkrypcja/SRT)
                                   │
                                   ▼
                        (Argos Translate - PL)
                                   │
                    ┌──────────────┴──────────────┐
                    ▼                             ▼
           [Gotowe napisy SRT]           (Piper TTS - głos PL)
                                                  │
                                                  ▼
                                      (FFmpeg - miks / eksport)
```

```text
[Plik .txt / .epub / .pdf]
        │
        ▼
 (Ekstrakcja i podział na fragmenty)
        │
        ▼
 (Argos Translate -> PL) ◄──► [manifest.json - postęp i wznowienie]
        │
        ▼
 [Eksport przetłumaczonego pliku]
```

---

## Pliki i konfiguracja

```text
Argos_GUI/
├── napisy_gui.py            # Główny interfejs GUI (napisy, tłumaczenia SRT, lektor TTS, miks)
├── tlumaczenia_tekstowe.py  # Interfejs GUI do tłumaczenia plików .txt, .epub i .pdf
├── napisy.sh                # Skrypt pomocniczy uruchamiający środowisko
└── README.md                # Dokumentacja projektu

Katalog roboczy (np. /path/to/workspace/<projekt>/):
├── manifest.json            # Stan przetwarzania, lista fragmentów i statusy etapów
├── napisy_settings.json     # Zapisane ustawienia interfejsu i parametrów modeli
├── recent_files.json        # Historia ostatnio otwieranych plików i projektów
└── napisy.log               # Log działania potoku i komunikatów diagnostycznych
```

> **Uwaga dotycząca ścieżek:** Wszelkie lokalne ścieżki do katalogów roboczych, pamięci podręcznej modeli, środowisk wirtualnych czy plików `.onnx` należy traktować jako przykładowe i dostosować do własnej konfiguracji systemu.

---

## Licencja i zależności zewnętrzne

Kod samego interfejsu GUI w tym repozytorium jest udostępniany na licencji **MIT** (zobacz plik `LICENSE`).

Pozostałe narzędzia, biblioteki i modele (m.in. *FFmpeg*, *Faster-Whisper*, *Argos Translate*, *Stanza*, *Demucs*, *Piper TTS* oraz modele głosowe `.onnx`) nie są częścią tego repozytorium i podlegają własnym licencjom — użytkownik instaluje je i wykorzystuje we własnym zakresie zgodnie z ich warunkami.
