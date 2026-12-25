#!/usr/bin/env python3
"""Etapa 2: classifica, normaliza metadados e aplica cache incremental TMDB."""

from __future__ import annotations

import json
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CACHE_DIR = BASE_DIR / "cache"

TERMOS_ADULTOS = (
    "xxx",
    "adult",
    "adulto",
    "porn",
    "hentai",
    "erotic",
    "sexy",
    "cam",
    "18+",
    " Brasileirinhas",
    "private",
)

RE_EPISODIO = re.compile(
    r"^(?P<serie>.+?)[\s\-–—]*(?:s|t|temporada)?\s*0?(?P<temp>\d{1,2})\s*[xXeE]\s*0?(?P<ep>\d{1,3})\b",
    re.IGNORECASE,
)
RE_ANO = re.compile(r"\b(19\d{2}|20\d{2})\b")


def limpar_nome(texto: str) -> str:
    limpo = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", texto)
    limpo = re.sub(r"\b(4k|fhd|uhd|hd|sd|cam|dublado|legendado|dual|nacional)\b", " ", limpo, flags=re.I)
    limpo = re.sub(r"\s+", " ", limpo).strip(" -–—|:")
    return limpo or texto.strip() or "Sem Nome"


def detectar_adulto(grupo: str, titulo: str) -> bool:
    alvo = f"{grupo} {titulo}".lower()
    return any(t.strip() in alvo for t in TERMOS_ADULTOS)


def classificar_item(grupo: str, titulo: str, url: str) -> tuple[str, str | None, int | None, int | None]:
    if detectar_adulto(grupo, titulo):
        return "adultos", None, None, None

    m_ep = RE_EPISODIO.search(titulo)
    url_low = url.lower()
    grupo_low = grupo.lower()

    if m_ep or "/series/" in url_low or "serie" in grupo_low or "novela" in grupo_low:
        serie_nome = limpar_nome(m_ep.group("serie")) if m_ep else limpar_nome(titulo)
        temp = int(m_ep.group("temp")) if m_ep else 1
        ep = int(m_ep.group("ep")) if m_ep else 1
        return "series", serie_nome, temp, ep

    if "/movie/" in url_low or "/movies/" in url_low or "filme" in grupo_low or "vod" in grupo_low:
        return "filmes", None, None, None

    return "streams", None, None, None


def buscar_tmdb(titulo: str, tipo: str, api_key: str) -> dict | None:
    endpoint = "tv" if tipo == "series" else "movie"
    query = urllib.parse.urlencode({"api_key": api_key, "query": titulo, "language": "pt-BR"})
    url = f"https://api.themoviedb.org/3/search/{endpoint}?{query}"
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        results = data.get("results") or []
        if not results:
            return None
        top = results[0]
        return {
            "tmdb_id": top.get("id"),
            "sinopse": (top.get("overview") or "").strip(),
            "poster": f"https://image.tmdb.org/t/p/w500{top['poster_path']}" if top.get("poster_path") else "",
            "nota": top.get("vote_average"),
        }
    except Exception:
        return None


def main() -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    coletado_path = CACHE_DIR / "coletado.json"
    if not coletado_path.exists():
        raise FileNotFoundError("cache/coletado.json não encontrado; rode 01_coletar.py antes.")

    coletado = json.loads(coletado_path.read_text(encoding="utf-8"))
    itens_raw = coletado.get("itens") or []

    sinopses_path = CACHE_DIR / "sinopses.json"
    cache_tmdb: dict[str, dict] = {}
    if sinopses_path.exists():
        try:
            cache_tmdb = json.loads(sinopses_path.read_text(encoding="utf-8"))
        except Exception:
            cache_tmdb = {}

    api_key = os.getenv("TMDB_API_KEY", "").strip()
    tmdb_max = int(os.getenv("TMDB_MAX_PER_RUN", "80"))
    consultas_tmdb = 0

    normalizados: list[dict] = []
    for raw in itens_raw:
        titulo_raw = (raw.get("titulo_raw") or "").strip()
        grupo_raw = (raw.get("grupo_raw") or "Sem Grupo").strip()
        url = (raw.get("url") or "").strip()
        if not url:
            continue

        tipo, serie_nome, temp, ep = classificar_item(grupo_raw, titulo_raw, url)
        titulo_limpo = limpar_nome(titulo_raw)
        ano_match = RE_ANO.search(titulo_raw)
        ano = ano_match.group(1) if ano_match else ""

        # Adultos permanecem intocados quanto à categoria e sem TMDB
        if tipo == "adultos":
            categoria = grupo_raw
            catalogo_nome = titulo_raw or titulo_limpo
            sinopse = ""
            logo = raw.get("logo") or ""
            tmdb_id = None
        else:
            categoria = limpar_nome(grupo_raw)
            catalogo_nome = serie_nome if (tipo == "series" and serie_nome) else titulo_limpo
            chave_tmdb = f"{tipo}:{catalogo_nome.lower()}"

            meta_tmdb = cache_tmdb.get(chave_tmdb)
            if meta_tmdb is None and api_key and consultas_tmdb < tmdb_max and tipo in {"filmes", "series"}:
                meta_tmdb = buscar_tmdb(catalogo_nome, tipo, api_key)
                consultas_tmdb += 1
                if meta_tmdb:
                    cache_tmdb[chave_tmdb] = meta_tmdb
                time.sleep(0.15)

            sinopse = (meta_tmdb or {}).get("sinopse", "")
            logo = raw.get("logo") or (meta_tmdb or {}).get("poster", "")
            tmdb_id = (meta_tmdb or {}).get("tmdb_id")

        normalizados.append(
            {
                "id": raw.get("id"),
                "origem": raw.get("origem", "desconhecida"),
                "tipo": tipo,
                "categoria": categoria,
                "titulo": titulo_limpo,
                "catalogo_nome": catalogo_nome,
                "serie_nome": serie_nome,
                "temporada": temp,
                "episodio": ep,
                "ano": ano,
                "logo": logo,
                "sinopse": sinopse,
                "tmdb_id": tmdb_id,
                "referrer": raw.get("referrer", ""),
                "url": url,
            }
        )

    sinopses_path.write_text(json.dumps(cache_tmdb, ensure_ascii=False, indent=2), encoding="utf-8")

    out_path = CACHE_DIR / "normalizado.json"
    out_path.write_text(
        json.dumps(
            {
                "total": len(normalizados),
                "consultas_tmdb": consultas_tmdb,
                "itens": normalizados,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(f"[02_normalizar] {len(normalizados)} itens normalizados (TMDB novas: {consultas_tmdb})")


if __name__ == "__main__":
    main()
