#!/usr/bin/env python3
"""Etapa 1: coleta fontes M3U (principal, reserva, extras e fallback local)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CACHE_DIR = BASE_DIR / "cache"
LISTAS_DIR = BASE_DIR / "listas"


def mascarar_url(url: str) -> str:
    if not url:
        return ""
    parsed = urllib.parse.urlsplit(url)
    if not parsed.scheme or not parsed.netloc:
        return url
    query_pairs = []
    for k, v in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True):
        if k.lower() in {"password", "pass", "senha", "token", "key", "apikey", "api_key"}:
            query_pairs.append((k, "***"))
        else:
            query_pairs.append((k, v))
    netloc = parsed.netloc
    if "@" in netloc:
        _, host = netloc.rsplit("@", 1)
        netloc = f"***:***@{host}"
    return urllib.parse.urlunsplit(
        (parsed.scheme, netloc, parsed.path, urllib.parse.urlencode(query_pairs), parsed.fragment)
    )


def parse_urls_extras(raw: str) -> list[str]:
    if not raw:
        return []
    partes = re.split(r"[\s,;]+", raw.strip())
    urls: list[str] = []
    for p in partes:
        p = p.strip()
        if p.startswith(("http://", "https://")) and p not in urls:
            urls.append(p)
    return urls


def baixar_m3u(url: str, timeout: int, retries: int, user_agent: str, referer: str) -> str | None:
    headers = {
        "User-Agent": user_agent or "VLC/3.0.20 LibVLC/3.0.20",
        "Accept": "*/*",
    }
    if referer:
        headers["Referer"] = referer

    for tentativa in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
            texto = raw.decode("utf-8", errors="replace")
            if "#EXTM3U" in texto or "#EXTINF:" in texto:
                return texto
            print(f"[01_coletar] Aviso: resposta sem cabeçalho M3U em {mascarar_url(url)}")
            return texto
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            print(
                f"[01_coletar] Falha ({tentativa}/{retries}) em {mascarar_url(url)}: {exc}"
            )
            if tentativa < retries:
                time.sleep(min(2 * tentativa, 6))
    return None


def parse_m3u_itens(conteudo: str, origem: str) -> list[dict]:
    itens: list[dict] = []
    extinf_atual: str | None = None
    extvlc_ref: str = ""

    for linha_bruta in conteudo.splitlines():
        linha = linha_bruta.strip()
        if not linha:
            continue
        if linha.startswith("#EXTINF:"):
            extinf_atual = linha
            extvlc_ref = ""
            continue
        if linha.startswith("#EXTVLCOPT:http-referrer="):
            extvlc_ref = linha.split("=", 1)[1].strip()
            continue
        if linha.startswith("#"):
            continue

        if extinf_atual is not None:
            meta = extinf_atual
            titulo_raw = meta.split(",", 1)[1].strip() if "," in meta else linha

            def attr(nome: str) -> str:
                m = re.search(rf'{nome}="([^"]*)"', meta, re.IGNORECASE)
                return m.group(1).strip() if m else ""

            tvg_id = attr("tvg-id")
            tvg_name = attr("tvg-name")
            logo = attr("tvg-logo")
            grupo = attr("group-title") or "Sem Grupo"

            uid = hashlib.sha1(f"{grupo}|{titulo_raw}|{linha}".encode("utf-8")).hexdigest()[:16]
            itens.append(
                {
                    "id": uid,
                    "origem": origem,
                    "titulo_raw": titulo_raw,
                    "tvg_id": tvg_id,
                    "tvg_name": tvg_name,
                    "logo": logo,
                    "grupo_raw": grupo,
                    "referrer": extvlc_ref,
                    "url": linha,
                }
            )
            extinf_atual = None

    return itens


def main() -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    timeout = int(os.getenv("HTTP_TIMEOUT", "30"))
    retries = int(os.getenv("MAX_RETRIES", "3"))
    user_agent = os.getenv("M3U_USER_AGENT", "").strip()
    referer = os.getenv("M3U_REFERER", "").strip()

    fontes: list[tuple[str, str]] = []
    for env_name, rotulo in [
        ("M3U_FONTE_URL", "principal"),
        ("M3U_RESERVA_URL", "reserva"),
    ]:
        val = os.getenv(env_name, "").strip()
        if val:
            fontes.append((rotulo, val))

    for idx, extra in enumerate(parse_urls_extras(os.getenv("NOVAS_LISTAS", "")), start=1):
        fontes.append((f"extra_{idx}", extra))

    todos_itens: list[dict] = []
    fontes_ok = 0

    for rotulo, url in fontes:
        conteudo = baixar_m3u(url, timeout=timeout, retries=retries, user_agent=user_agent, referer=referer)
        if conteudo:
            parsed = parse_m3u_itens(conteudo, rotulo)
            print(f"[01_coletar] Fonte {rotulo}: {len(parsed)} itens")
            todos_itens.extend(parsed)
            fontes_ok += 1

    if fontes_ok == 0:
        fallback = LISTAS_DIR / "entrada.m3u"
        if fallback.exists():
            conteudo = fallback.read_text(encoding="utf-8", errors="replace")
            parsed = parse_m3u_itens(conteudo, "fallback_local")
            print(f"[01_coletar] Usando fallback local {fallback}: {len(parsed)} itens")
            todos_itens.extend(parsed)

    # Deduplicação por URL preservando ordem
    vistos: set[str] = set()
    unicos: list[dict] = []
    for item in todos_itens:
        url = item["url"]
        if url in vistos:
            continue
        vistos.add(url)
        unicos.append(item)

    payload = {
        "total_bruto": len(todos_itens),
        "total_unicos": len(unicos),
        "fontes_ok": fontes_ok,
        "itens": unicos,
    }
    out_path = CACHE_DIR / "coletado.json"
    out_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    print(f"[01_coletar] Salvo {out_path} ({len(unicos)} itens únicos)")


if __name__ == "__main__":
    main()
