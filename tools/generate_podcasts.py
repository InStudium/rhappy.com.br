#!/usr/bin/env python3
import argparse
import concurrent.futures
import dataclasses
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
import time
import urllib.parse

try:
    import docx  # python-docx
except Exception as exc:
    print("Missing dependency python-docx. Install with: pip install python-docx", file=sys.stderr)
    raise

try:
    import mammoth  # DOCX -> HTML
except Exception:
    mammoth = None


EPISODES_DIR = Path("/home/rhappy.com.br/public_html/episodios")
OUTPUT_DIR = Path("/home/rhappy.com.br/public_html/podcasts")
CATALOG_PATH = Path("/home/rhappy.com.br/public_html/assets/catalog.json")
PIPER_BIN = Path(os.path.expanduser("~/.local/bin/piper"))
PIPER_MODELS_DIR = Path("/home/rhappy.com.br/piper_models")
TEXTS_DIR = Path("/home/rhappy.com.br/public_html/textos")
VOICE_FILES = {
    # Alternate between cadu (A) and faber (B)
    "A": {
        "model": PIPER_MODELS_DIR / "pt_BR-cadu-medium.onnx",
        "config": PIPER_MODELS_DIR / "pt_BR-cadu-medium.onnx.json",
    },
    "B": {
        "model": PIPER_MODELS_DIR / "pt_BR-faber-medium.onnx",
        "config": PIPER_MODELS_DIR / "pt_BR-faber-medium.onnx.json",
    },
}


def normalize_title(filename: str) -> str:
    name = Path(filename).stem
    name = re.sub(r"[_\-]+", " ", name)
    name = re.sub(r"\s+", " ", name).strip()
    return name


def sanitize_filename(title: str) -> str:
    safe = re.sub(r"[^a-zA-Z0-9\-_. ]+", "", title).strip()
    safe = re.sub(r"\s+", "_", safe)
    return safe[:128]


def split_into_sentences(text: str) -> list[str]:
    # Split on end punctuation . ! ? and also semicolon ; and colon : for long clauses
    parts = re.split(r"([\.!?;:])", text)
    sentences: list[str] = []
    buf = ""
    for i in range(0, len(parts), 2):
        chunk = parts[i].strip()
        punct = parts[i + 1] if i + 1 < len(parts) else ""
        if not chunk:
            continue
        s = (chunk + punct).strip()
        if s:
            sentences.append(s)
    # Fallback: if nothing split, return original text
    return sentences or ([text.strip()] if text.strip() else [])


def chunk_text(paragraphs: list[str]) -> list[tuple[str, str]]:
    """Return list of (voice_key, text) alternating voices per sentence."""
    chunks: list[tuple[str, str]] = []
    voices = ["A", "B"]
    idx = 0
    for p in paragraphs:
        for sentence in split_into_sentences(p):
            voice = voices[idx % 2]
            chunks.append((voice, sentence))
            idx += 1
    return chunks


def synthesize_chunk(text: str, voice_key: str, wav_path: Path) -> None:
    if not PIPER_BIN.exists():
        raise RuntimeError(f"piper não encontrado em {PIPER_BIN}")
    files = VOICE_FILES.get(voice_key)
    if not files or not Path(files["model"]).exists() or not Path(files["config"]).exists():
        raise RuntimeError(f"Arquivos do modelo Piper ausentes para voz {voice_key}")

    # Use input file to avoid shell quoting issues
    with tempfile.TemporaryDirectory() as td_in:
        txt_path = Path(td_in) / "input.txt"
        txt_path.write_text(text, encoding="utf-8")
        cmd = [
            str(PIPER_BIN),
            "-m", str(files["model"]),
            "-c", str(files["config"]),
            "-i", str(txt_path),
            "-f", str(wav_path),
            "--length-scale", "1.18",  # slower and natural
            "--noise-scale", "0.4",     # reduce noise for clarity
            "--noise-w-scale", "0.6",  # stabilize phoneme width
            "--sentence-silence", "0.20",
        ]
        # Limit threads to avoid OOM/SIGKILL
        env = os.environ.copy()
        env.setdefault("OMP_NUM_THREADS", "1")
        env.setdefault("OPENBLAS_NUM_THREADS", "1")
        env.setdefault("MKL_NUM_THREADS", "1")

        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                subprocess.run(cmd, check=True, env=env)
                return
            except subprocess.CalledProcessError as exc:
                last_exc = exc
                time.sleep(0.3 * (attempt + 1))
        if last_exc:
            raise last_exc


def concat_wavs_to_mp3(wavs: list[Path], mp3_out: Path) -> float:
    """Concatenate WAVs with ffmpeg and return total duration seconds."""
    if not wavs:
        raise ValueError("No wavs to concatenate")
    with tempfile.TemporaryDirectory() as td:
        list_file = Path(td) / "list.txt"
        with list_file.open("w", encoding="utf-8") as f:
            for w in wavs:
                f.write(f"file '{w.as_posix()}'\n")
        # Use ffmpeg concat demuxer, then encode to mp3
        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_file),
            "-ac",
            "2",
            "-ar",
            "44100",
            "-b:a",
            "160k",
            str(mp3_out),
        ]
        subprocess.run(cmd, check=True)

    # Probe duration
    probe = subprocess.run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(mp3_out)
    ], check=True, capture_output=True, text=True)
    try:
        return float(probe.stdout.strip())
    except Exception:
        return 0.0


def read_docx_paragraphs(path: Path) -> list[str]:
    d = docx.Document(str(path))
    paragraphs: list[str] = []
    for p in d.paragraphs:
        text = p.text.strip()
        if text:
            paragraphs.append(text)
    return paragraphs


def docx_to_html(docx_path: Path, html_out: Path) -> None:
    if mammoth is None:
        # Fallback: simple link placeholder
        html_out.write_text(f"<p>Não foi possível converter este arquivo no servidor. Baixe o DOCX: <a href='/episodios/{docx_path.name}'>{docx_path.name}</a></p>", encoding="utf-8")
        return
    with docx_path.open('rb') as f:
        result = mammoth.convert_to_html(f)
        html = result.value
    html_out.write_text("""<!doctype html><html lang='pt-br'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Texto do episódio</title><link rel='stylesheet' href='/assets/styles.css'></head><body class='section'><div class='container card'>""" + html + "</div></body></html>", encoding='utf-8')


def process_file(docx_path: Path) -> dict | None:
    try:
        title = normalize_title(docx_path.name)
        safe = sanitize_filename(title)
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        TEXTS_DIR.mkdir(parents=True, exist_ok=True)
        mp3_path = OUTPUT_DIR / f"{safe}.mp3"
        html_path = TEXTS_DIR / f"{safe}.html"
        text_url = "/textos/" + html_path.name
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        mp3_path = OUTPUT_DIR / f"{safe}.mp3"

        paragraphs = read_docx_paragraphs(docx_path)
        if not paragraphs:
            print(f"[skip] sem conteúdo: {docx_path}")
            return None

        chunks = chunk_text(paragraphs)

        tmp_wavs: list[Path] = []
        try:
            with tempfile.TemporaryDirectory() as td:
                td_path = Path(td)
                for i, (voice, text) in enumerate(chunks, start=1):
                    wav_path = td_path / f"chunk_{i:03d}.wav"
                    synthesize_chunk(text, voice, wav_path)
                    tmp_wavs.append(wav_path)

                duration = concat_wavs_to_mp3(tmp_wavs, mp3_path)
                docx_to_html(docx_path, html_path)

        finally:
            # temp dir auto-removed
            pass

        rel_audio = "/podcasts/" + mp3_path.name
        return {
            "title": title,
            "description": "Episódio gerado automaticamente a partir de artigo.",
            "date": datetime.utcnow().strftime("%Y-%m-%d"),
            "audio": rel_audio,
            "duration": int(duration),
            "text": text_url,
        }

    except subprocess.CalledProcessError as cpe:
        print(f"[erro] síntese/ffmpeg falhou para {docx_path}: {cpe}")
        return None
    except Exception as exc:
        print(f"[erro] {docx_path}: {exc}")
        return None


def write_catalog(episodes: list[dict]) -> None:
    CATALOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    data = {"episodes": sorted(episodes, key=lambda e: e.get("title", "").lower())}
    with CATALOG_PATH.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def main() -> int:
    parser = argparse.ArgumentParser(description="Gerar podcasts a partir de DOCX em episodios/")
    parser.add_argument("--force", action="store_true", help="Regerar mesmo se MP3 existir")
    args = parser.parse_args()
    # Global thread limits
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    os.environ.setdefault("MKL_NUM_THREADS", "1")

    if not EPISODES_DIR.exists():
        print(f"Diretório não encontrado: {EPISODES_DIR}", file=sys.stderr)
        return 1

    episodes: list[dict] = []
    docx_files = sorted([p for p in EPISODES_DIR.glob("*.docx")])
    if not docx_files:
        print("Nenhum arquivo .docx encontrado em episodios/", file=sys.stderr)
        return 1

    for path in docx_files:
        title = normalize_title(path.name)
        safe = sanitize_filename(title)
        mp3_path = OUTPUT_DIR / f"{safe}.mp3"
        html_path = TEXTS_DIR / f"{safe}.html"
        text_url = "/textos/" + html_path.name
        if mp3_path.exists() and not args.force:
            # ensure html exists
            TEXTS_DIR.mkdir(parents=True, exist_ok=True)
            if not html_path.exists():
                try:
                    docx_to_html(path, html_path)
                except Exception:
                    pass
            rel_audio = "/podcasts/" + mp3_path.name
            episodes.append({
                "title": title,
                "description": "Episódio gerado automaticamente a partir de artigo.",
                "date": datetime.utcfromtimestamp(mp3_path.stat().st_mtime).strftime("%Y-%m-%d"),
                "audio": rel_audio,
                "duration": 0,
                "text": text_url,
            })
            continue

        ep = process_file(path)
        if ep:
            episodes.append(ep)

    if episodes:
        write_catalog(episodes)
        print(f"Gerados {len(episodes)} episódios. Catálogo atualizado em {CATALOG_PATH}")
    else:
        print("Nenhum episódio gerado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


