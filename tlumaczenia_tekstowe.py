import re
from pathlib import Path

TEXT_EXTENSIONS = {".txt", ".epub", ".pdf"}
MAX_CHUNK_CHARS = 1800


def is_text_file(file_path: Path) -> bool:
    return file_path.suffix.lower() in TEXT_EXTENSIONS


def _split_paragraph(paragraph: str, max_chars: int = MAX_CHUNK_CHARS) -> list[str]:
    paragraph = paragraph.strip()
    if not paragraph:
        return []
    if len(paragraph) <= max_chars:
        return [paragraph]

    sentences = re.split(r"(?<=[.!?…])\s+", paragraph)
    chunks: list[str] = []
    current = ""

    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue

        if len(sentence) > max_chars:
            if current:
                chunks.append(current)
                current = ""
            for start in range(0, len(sentence), max_chars):
                part = sentence[start : start + max_chars].strip()
                if part:
                    chunks.append(part)
            continue

        candidate = f"{current} {sentence}".strip() if current else sentence
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                chunks.append(current)
            current = sentence

    if current:
        chunks.append(current)

    return chunks


def split_into_chunks(text: str, max_chars: int = MAX_CHUNK_CHARS) -> list[str]:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    paragraphs = re.split(r"\n\s*\n+", normalized)
    chunks: list[str] = []

    for para in paragraphs:
        chunks.extend(_split_paragraph(para, max_chars=max_chars))

    return chunks


def _read_txt(file_path: Path) -> list[str]:
    last_error = None
    for encoding in ("utf-8", "utf-8-sig", "cp1250", "latin-1"):
        try:
            content = file_path.read_text(encoding=encoding)
            return split_into_chunks(content)
        except UnicodeDecodeError as exc:
            last_error = exc
    raise RuntimeError(f"Nie udało się odczytać pliku TXT ({file_path.name}): {last_error}")


def _read_epub(file_path: Path, log_cb=None) -> list[str]:
    try:
        import ebooklib
        from ebooklib import epub
        from bs4 import BeautifulSoup
    except ImportError as exc:
        raise RuntimeError(
            "Do obsługi EPUB zainstaluj: pip install ebooklib beautifulsoup4"
        ) from exc

    book = epub.read_epub(str(file_path))
    all_chunks: list[str] = []

    for item in book.get_items():
        if item.get_type() == ebooklib.ITEM_DOCUMENT:
            html_bytes = item.get_content()
            soup = BeautifulSoup(html_bytes, "html.parser")
            for tag in soup(["script", "style"]):
                tag.decompose()
            text = soup.get_text(separator="\n")
            chunks = split_into_chunks(text)
            all_chunks.extend(chunks)

    if not all_chunks:
        raise RuntimeError(f"Plik EPUB nie zawiera tekstu do przetłumaczenia: {file_path.name}")

    if log_cb:
        log_cb(f"EPUB ({file_path.name}): podzielono na {len(all_chunks)} fragmentów.")

    return all_chunks


def _read_pdf_no_ocr(file_path: Path, log_cb=None) -> list[str]:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError(
            "Do obsługi PDF zainstaluj: pip install pypdf"
        ) from exc

    reader = PdfReader(str(file_path))
    pages_text: list[str] = []
    empty_pages = 0

    for idx, page in enumerate(reader.pages, start=1):
        extracted = (page.extract_text() or "").strip()
        if extracted:
            pages_text.append(extracted)
        else:
            empty_pages += 1

    full_text = "\n\n".join(pages_text).strip()
    if not full_text:
        raise RuntimeError(
            f"PDF ({file_path.name}) nie zawiera warstwy tekstowej (prawdopodobnie skan; OCR jest wyłączony)."
        )

    if empty_pages > 0 and log_cb:
        log_cb(
            f"PDF ({file_path.name}): pominięto {empty_pages} stron bez warstwy tekstowej."
        )

    chunks = split_into_chunks(full_text)
    if log_cb:
        log_cb(f"PDF ({file_path.name}): wyciągnięto tekst, {len(chunks)} fragmentów.")

    return chunks


def extract_chunks(file_path: Path, log_cb=None) -> list[str]:
    suffix = file_path.suffix.lower()
    if suffix == ".txt":
        chunks = _read_txt(file_path)
        if log_cb:
            log_cb(f"TXT ({file_path.name}): {len(chunks)} fragmentów.")
        return chunks
    if suffix == ".epub":
        return _read_epub(file_path, log_cb=log_cb)
    if suffix == ".pdf":
        return _read_pdf_no_ocr(file_path, log_cb=log_cb)
    raise ValueError(f"Nieobsługiwany format tekstowy: {file_path.suffix}")


def translate_text_file(
    file_path: Path,
    translate_fn,
    progress_callback=None,
    log_cb=None,
) -> Path:
    """
    Tłumaczy plik tekstowy (.txt, .epub, .pdf bez OCR) za pomocą funkcji translate_fn(text)
    i zapisuje wynik jako `<nazwa>.pl.txt` obok pliku źródłowego.
    """
    path = Path(file_path)
    chunks = extract_chunks(path, log_cb=log_cb)
    total_chunks = max(len(chunks), 1)
    translated_parts: list[str] = []
    translated_chars = 0

    for idx, chunk in enumerate(chunks, start=1):
        cleaned = chunk.strip()
        if not cleaned:
            continue

        pl_chunk = translate_fn(cleaned).strip()
        translated_parts.append(pl_chunk)
        translated_chars += len(cleaned)

        if log_cb and (idx == 1 or idx % 20 == 0 or idx == total_chunks):
            log_cb(
                f"{path.name}: fragment {idx}/{total_chunks} "
                f"(znaki źródłowe: {translated_chars})"
            )

        if progress_callback:
            fraction = min(idx / total_chunks, 0.99)
            progress_callback(fraction, idx, translated_chars)

    output_path = path.with_name(f"{path.stem}.pl.txt")
    output_path.write_text("\n\n".join(translated_parts) + "\n", encoding="utf-8")
    return output_path