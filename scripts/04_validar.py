#!/usr/bin/env python3
"""Etapa 4: valida integridade da saída SS IPTV antes da publicação."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def main() -> None:
    base_ssiptv = BASE_DIR / os.getenv("OUTPUT_DIR", "dist-pages") / "ssiptv"
    manifest_path = base_ssiptv / "manifest.json"
    index_path = base_ssiptv / "index.m3u"

    if not manifest_path.exists() or not index_path.exists():
        print("[04_validar] ERRO: manifest.json ou index.m3u ausente.", file=sys.stderr)
        sys.exit(1)

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"[04_validar] ERRO: manifest.json inválido: {exc}", file=sys.stderr)
        sys.exit(1)

    totais = manifest.get("totais") or {}
    total_itens = sum(int(v or 0) for v in totais.values())
    if total_itens <= 0:
        print("[04_validar] ERRO: catálogo final vazio (0 itens).", file=sys.stderr)
        sys.exit(1)

    if "#EXTM3U" not in index_path.read_text(encoding="utf-8", errors="replace"):
        print("[04_validar] ERRO: index.m3u sem cabeçalho #EXTM3U.", file=sys.stderr)
        sys.exit(1)

    # Verifica amostra e existência de playlists referenciadas
    secoes = manifest.get("secoes") or {}
    faltando = 0
    for secao, entradas in secoes.items():
        for entrada in entradas:
            arq = base_ssiptv / entrada["arquivo"]
            if not arq.exists() or arq.stat().st_size == 0:
                faltando += 1
                if faltando <= 10:
                    print(f"[04_validar] ERRO: arquivo ausente ou vazio em {secao}: {entrada['arquivo']}", file=sys.stderr)

    if faltando > 0:
        print(f"[04_validar] ERRO: {faltando} playlists inválidas encontradas.", file=sys.stderr)
        sys.exit(1)

    print(f"[04_validar] OK — totais={totais}")


if __name__ == "__main__":
    main()
