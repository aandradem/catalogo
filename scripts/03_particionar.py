#!/usr/bin/env python3
"""Etapa 3: gera playlists M3U e índices JSON particionados em dist-pages/ssiptv."""

from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CACHE_DIR = BASE_DIR / "cache"


def slug_seguro(nome: str, max_len: int = 48) -> str:
    texto = unicodedata.normalize("NFKD", nome or "sem-nome")
    texto = texto.encode("ascii", "ignore").decode("ascii")
    texto = re.sub(r"[^A-Za-z0-9._-]+", "-", texto).strip("-_.").lower()
    if not texto:
        texto = "item"
    if len(texto) > max_len:
        h = hashlib.md5(nome.encode("utf-8")).hexdigest()[:6]
        texto = f"{texto[: max_len - 7].rstrip('-')}-{h}"
    return texto


def escapar_m3u(texto: str) -> str:
    return (texto or "").replace("\n", " ").replace("\r", " ").replace('"', "'")


def escrever_m3u(caminho: Path, itens: list[dict], titulo_playlist: str) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    linhas = [f'#EXTM3U x-tvg-url="" playlist-name="{escapar_m3u(titulo_playlist)}"']
    for item in itens:
        nome = escapar_m3u(item.get("catalogo_nome") or item.get("titulo") or "Sem Nome")
        grupo = escapar_m3u(item.get("categoria") or "Geral")
        logo = escapar_m3u(item.get("logo") or "")
        sinopse = escapar_m3u(item.get("sinopse") or "")
        desc_attr = f' tvg-description="{sinopse}"' if sinopse else ""
        linhas.append(
            f'#EXTINF:-1 tvg-logo="{logo}" group-title="{grupo}"{desc_attr},{nome}'
        )
        if item.get("referrer"):
            linhas.append(f'#EXTVLCOPT:http-referrer={item["referrer"]}')
        linhas.append(item["url"])
    caminho.write_text("\n".join(linhas) + "\n", encoding="utf-8")


def main() -> None:
    norm_path = CACHE_DIR / "normalizado.json"
    if not norm_path.exists():
        raise FileNotFoundError("cache/normalizado.json não encontrado; rode 02_normalizar.py antes.")

    dados = json.loads(norm_path.read_text(encoding="utf-8"))
    itens: list[dict] = dados.get("itens") or []

    output_root = BASE_DIR / os.getenv("OUTPUT_DIR", "dist-pages") / "ssiptv"
    if output_root.exists():
        for raiz, dirs, files in os.walk(output_root, topdown=False):
            for f in files:
                Path(raiz, f).unlink(missing_ok=True)
            for d in dirs:
                Path(raiz, d).rmdir()
    output_root.mkdir(parents=True, exist_ok=True)

    grupos_streams: dict[str, list[dict]] = defaultdict(list)
    grupos_filmes: dict[str, list[dict]] = defaultdict(list)
    grupos_series: dict[tuple[str, str, int], list[dict]] = defaultdict(list)
    grupos_adultos: dict[str, list[dict]] = defaultdict(list)

    for item in itens:
        tipo = item.get("tipo", "streams")
        cat = item.get("categoria") or "Geral"
        if tipo == "filmes":
            grupos_filmes[cat].append(item)
        elif tipo == "series":
            serie = item.get("serie_nome") or item.get("catalogo_nome") or "Serie"
            temp = int(item.get("temporada") or 1)
            grupos_series[(cat, serie, temp)].append(item)
        elif tipo == "adultos":
            grupos_adultos[cat].append(item)
        else:
            grupos_streams[cat].append(item)

    indice: dict[str, list[dict]] = {
        "streams": [],
        "filmes": [],
        "series": [],
        "adultos": [],
    }

    for cat in sorted(grupos_streams.keys(), key=str.lower):
        lista = sorted(grupos_streams[cat], key=lambda x: (x.get("catalogo_nome") or "").lower())
        slug = slug_seguro(cat)
        rel = f"streams/{slug}.m3u"
        escrever_m3u(output_root / rel, lista, f"Streams - {cat}")
        indice["streams"].append({"categoria": cat, "arquivo": rel, "quantidade": len(lista)})

    for cat in sorted(grupos_filmes.keys(), key=str.lower):
        lista = sorted(grupos_filmes[cat], key=lambda x: (x.get("catalogo_nome") or "").lower())
        slug = slug_seguro(cat)
        rel = f"filmes/{slug}.m3u"
        escrever_m3u(output_root / rel, lista, f"Filmes - {cat}")
        indice["filmes"].append({"categoria": cat, "arquivo": rel, "quantidade": len(lista)})

    for (cat, serie, temp) in sorted(grupos_series.keys(), key=lambda k: (k[0].lower(), k[1].lower(), k[2])):
        lista = sorted(grupos_series[(cat, serie, temp)], key=lambda x: int(x.get("episodio") or 0))
        rel = f"series/{slug_seguro(cat)}/{slug_seguro(serie)}/t{temp:02d}.m3u"
        escrever_m3u(output_root / rel, lista, f"{serie} - T{temp:02d}")
        indice["series"].append(
            {
                "categoria": cat,
                "serie": serie,
                "temporada": temp,
                "arquivo": rel,
                "quantidade": len(lista),
            }
        )

    for cat in sorted(grupos_adultos.keys(), key=str.lower):
        lista = grupos_adultos[cat]
        slug = slug_seguro(cat)
        rel = f"adultos/{slug}.m3u"
        escrever_m3u(output_root / rel, lista, cat)
        indice["adultos"].append({"categoria": cat, "arquivo": rel, "quantidade": len(lista)})

    linhas_mestre = ["#EXTM3U"]
    for secao in ("streams", "filmes", "series", "adultos"):
        for entrada in indice[secao]:
            rotulo = (
                f"{entrada['serie']} T{entrada['temporada']:02d}"
                if secao == "series"
                else entrada["categoria"]
            )
            linhas_mestre.append(
                f'#EXTINF:-1 group-title="{escapar_m3u(secao.upper())}",{escapar_m3u(rotulo)}'
            )
            linhas_mestre.append(entrada["arquivo"])
    (output_root / "index.m3u").write_text("\n".join(linhas_mestre) + "\n", encoding="utf-8")

    snapshot_atual = {
        secao: {e["arquivo"]: e["quantidade"] for e in indice[secao]}
        for secao in indice
    }
    snap_path = CACHE_DIR / "snapshot_anterior.json"
    snap_anterior = {}
    if snap_path.exists():
        try:
            snap_anterior = json.loads(snap_path.read_text(encoding="utf-8"))
        except Exception:
            snap_anterior = {}

    deltas = []
    for secao, mapa in snapshot_atual.items():
        ant_mapa = snap_anterior.get(secao) or {}
        for arq, qtd in mapa.items():
            antes = ant_mapa.get(arq, 0)
            if qtd != antes:
                deltas.append(f"{secao}/{arq}: {antes} -> {qtd}")

    atualizacoes_path = BASE_DIR / "atualizacoes.txt"
    with atualizacoes_path.open("a", encoding="utf-8") as fh:
        if deltas:
            fh.write("\n" + "\n".join(deltas) + "\n")

    snap_path.write_text(json.dumps(snapshot_atual, ensure_ascii=False), encoding="utf-8")

    estado_path = CACHE_DIR / "estado_arquivos.json"
    estado_path.write_text(
        json.dumps(
            {
                "totais": {k: sum(x["quantidade"] for x in v) for k, v in indice.items()},
                "arquivos_gerados": sum(len(v) for v in indice.values()),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    (output_root / "manifest.json").write_text(
        json.dumps(
            {
                "totais": {k: sum(x["quantidade"] for x in v) for k, v in indice.items()},
                "secoes": indice,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"[03_particionar] Gerado em {output_root}")


if __name__ == "__main__":
    main()
