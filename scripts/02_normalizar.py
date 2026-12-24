import json
import os
import re
import time
import unicodedata
from pathlib import Path
import requests

TMP_DIR = Path(".tmp")
CACHE_PATH = Path("cache/sinopses.json")
TMDB_API_KEY = os.getenv("TMDB_API_KEY", "").strip()
TMDB_MAX_ENV = os.getenv("TMDB_MAX_PER_RUN", "").strip()


def remover_acentos(texto: str) -> str:
    txt = unicodedata.normalize("NFKD", texto or "")
    return "".join(c for c in txt if not unicodedata.combining(c))


def slug(texto: str) -> str:
    base = remover_acentos(texto).lower()
    s = re.sub(r"[^a-z0-9]+", "_", base).strip("_")
    return s or "geral"


def slug_letra(nome: str) -> str:
    limpo = re.sub(r"^[^a-zA-Z0-9]+", "", remover_acentos(nome or "")).upper()
    ch = limpo[:1]
    return ch.lower() if "A" <= ch <= "Z" else "0-9"


def limpar_titulo(nome: str) -> str:
    nome = re.sub(r"\b(4K|UHD|FHD|HD|SD|CAM|LEG|DUB|DUBLADO|LEGENDADO|CAMRIP|TS)\b", "", nome, flags=re.I)
    nome = re.sub(r"\[[^\]]*\]|\([^\)]*\)", "", nome)
    return re.sub(r"\s+", " ", nome).strip()


def extrair_nome_serie(nome: str) -> str:
    base = limpar_titulo(nome)
    base = re.sub(r"(?i)\b(s\d{1,2}\s*e\d{1,3}|temporada\s*\d+|ep\.?\s*\d+|\d+x\d+)\b.*$", "", base)
    base = re.sub(r"[-–:|]+$", "", base).strip()
    return base or "Serie Sem Nome"


def classificar_macro(
    nome: str,
    grupo: str,
    url: str,
    forcar_streams: set[str],
    grupos_adultos: tuple[str, ...],
) -> str:
    g_low = remover_acentos(grupo).lower().strip()
    n_low = remover_acentos(nome).lower().strip()
    u_low = (url or "").lower()

    if grupos_adultos and any(a in g_low or a in n_low for a in grupos_adultos):
        return "adultos"
    if g_low in forcar_streams or any(f in g_low for f in forcar_streams) or ".m3u8" in u_low or "/live/" in u_low:
        return "streams"
    if any(k in g_low for k in ("serie", "série", "temporada", "episodio", "episódio", "novela", "dorama", "anime")):
        return "series"
    if any(k in g_low for k in ("filme", "movie", "vod", "cinema", "lancamento", "lançamento")) or "/movie/" in u_low:
        return "filmes"
    return "streams"


def carregar_cache() -> dict:
    if not CACHE_PATH.exists():
        return {}
    raw = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    migrado = {}
    agora = int(time.time())
    for k, v in raw.items():
        if isinstance(v, str):
            migrado[k] = {"texto": v, "ts": agora, "miss": v == ""}
        elif isinstance(v, dict):
            migrado[k] = v
    return migrado


def salvar_cache(cache: dict) -> None:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")


def buscar_tmdb(titulo: str, macro: str) -> str:
    if not TMDB_API_KEY:
        return ""
    endpoint = "tv" if macro == "series" else "movie"
    try:
        r = requests.get(
            f"https://api.themoviedb.org/3/search/{endpoint}",
            params={"api_key": TMDB_API_KEY, "language": "pt-BR", "query": titulo},
            timeout=8,
        )
        if r.status_code != 200:
            return ""
        results = r.json().get("results") or []
        if not results:
            return ""
        return re.sub(r"\s+", " ", (results[0].get("overview") or "").strip())[:240]
    except Exception:
        return ""


def main() -> None:
    cfg_path = Path("config/config.json")
    cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}

    sin_cfg = cfg.get("sinopse", {})
    hab_sinopse = bool(sin_cfg.get("habilitado", True))
    max_chars = int(sin_cfg.get("max_chars", 120))
    ttl_seg = int(sin_cfg.get("negativo_ttl_dias", 7)) * 86400
    tmdb_max = int(TMDB_MAX_ENV or sin_cfg.get("tmdb_max_por_execucao", 80))

    filtros = cfg.get("filtros", {})
    bloqueados = tuple(remover_acentos(b).lower() for b in filtros.get("bloquear_grupos", []))
    grupos_adultos = tuple(remover_acentos(a).lower() for a in filtros.get("grupos_adultos", []))
    forcar_streams = {remover_acentos(g).lower() for g in filtros.get("grupos_forcar_streams", [])}
    aliases = {slug(k): slug(v) for k, v in cfg.get("departamentos_alias", {}).items()}

    itens = json.loads((TMP_DIR / "coletado.json").read_text(encoding="utf-8"))
    cache = carregar_cache()
    agora = int(time.time())
    consultas = 0
    vistos = set()
    normalizados = []

    for item in itens:
        url = (item.get("url") or "").strip()
        grupo = (item.get("grupo") or "Geral").strip()
        if not url or url in vistos:
            continue

        g_norm = remover_acentos(grupo).lower()
        if bloqueados and any(b in g_norm for b in bloqueados):
            continue

        vistos.add(url)
        nome = re.sub(r"\s+", " ", (item.get("nome") or "Sem Nome").strip())
        macro = classificar_macro(nome, grupo, url, forcar_streams, grupos_adultos)

        dept_slug = slug(grupo)
        dept_slug = aliases.get(dept_slug, dept_slug)

        sinopse = ""
        if hab_sinopse and macro in ("filmes", "series"):
            titulo_limpo = limpar_titulo(nome)
            chave = f"{macro}:{titulo_limpo.lower()}"
            if titulo_limpo:
                entrada = cache.get(chave)
                expirado = entrada and entrada.get("miss") and (agora - int(entrada.get("ts", 0)) > ttl_seg)
                if (entrada is None or expirado) and consultas < tmdb_max:
                    texto = buscar_tmdb(titulo_limpo, macro)
                    cache[chave] = {"texto": texto, "ts": agora, "miss": not bool(texto)}
                    entrada = cache[chave]
                    consultas += 1
                if entrada:
                    sinopse = (entrada.get("texto") or "").strip()
                    if max_chars > 0 and len(sinopse) > max_chars:
                        sinopse = sinopse[: max_chars - 1].rstrip() + "…"

        normalizados.append({
            "nome": nome,
            "macro": macro,
            "grupo": grupo,
            "departamento": dept_slug,
            "serie_nome": extrair_nome_serie(nome) if macro == "series" else "",
            "letra": slug_letra(nome),
            "logo": item.get("logo", ""),
            "sinopse": sinopse,
            "url": url,
        })

    if consultas > 0:
        salvar_cache(cache)

    (TMP_DIR / "normalizado.json").write_text(
        json.dumps(normalizados, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"Normalizados: {len(normalizados)} (novas consultas TMDB: {consultas}).")


if __name__ == "__main__":
    main()
