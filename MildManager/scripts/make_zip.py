"""Gera o arquivo MildManager.zip com o projeto pronto para entrega.

Uso (na pasta MildManager):
    python scripts/make_zip.py

Ficam de fora: .venv, __pycache__, .env, banco de dados, logs e transcripts.
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "MildManager.zip"

EXCLUDED_DIRS = {".venv", "venv", "__pycache__", ".git", ".pytest_cache", ".mypy_cache", "transcripts"}
EXCLUDED_FILES = {".env", "MildManager.zip"}
EXCLUDED_SUFFIXES = {".pyc", ".pyo", ".db", ".db-wal", ".db-shm", ".log"}
EXCLUDED_PREFIXES = ("logs/bot.log",)


def include(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    if any(part in EXCLUDED_DIRS for part in rel.parts[:-1]):
        return False
    if path.name in EXCLUDED_FILES or path.suffix in EXCLUDED_SUFFIXES:
        return False
    rel_posix = rel.as_posix()
    if any(rel_posix.startswith(prefix) for prefix in EXCLUDED_PREFIXES):
        return False
    return path.is_file()


def main() -> int:
    files = sorted(p for p in ROOT.rglob("*") if include(p))
    if not files:
        print("Nenhum arquivo para incluir.")
        return 1
    with zipfile.ZipFile(OUTPUT, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, Path("MildManager") / path.relative_to(ROOT))
    size_kb = OUTPUT.stat().st_size / 1024
    print(f"ZIP criado: {OUTPUT} ({size_kb:.1f} KB, {len(files)} arquivos)")
    for path in files:
        print("  " + path.relative_to(ROOT).as_posix())
    return 0


if __name__ == "__main__":
    sys.exit(main())
