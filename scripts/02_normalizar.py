import json
import os
import re
import unicodedata
from pathlib import Path
import requests

TMP_DIR = Path(".tmp")
CACHE_PATH = Path("cache/sinopses.json")
TMDB_API_KEY = os.getenv("TMDB_API_KEY", "").strip()
TMDB_MAX_ENV = os.getenv("TMDB_MAX_PER_RUN", "").strip()


def slug_letra(nome: str) -> str:
    txt = unicodedata.normalize("NFKD", nome or "")
    txt = "".join(c for c in txt if not unicodedata.combining(c)).upper()
    ch = txt[:1]
    return ch if "A" <= ch <= "Z" else "0-9"


def limpar_titulo(nome: str) -> str:
    nome = re.sub(r"\b(4K|UHD|FHD|HD|SD|CAM|LEG|DUB|DUBLADO|LEGENDADO)\b", "", nome, flags=re.I)
    nome = re.sub(r"\[[^\]]*\]|\([^\)]*\)", "", nome)
    return re.sub(r"\s+", " ", nome).strip()


def carregar_cache() -> dict:
    if CACHE_PATH.exists():
        return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    return {}


def salvar_cache(cache: dict) -> None:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")


def buscar_tmdb(titulo: str, tipo: str) -> str:
    if not TMDB_API_KEY:
        return ""
    endpoint = "tv" if tipo == "series" else "movie"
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
    cfg = json.loads(Path("config/config.json").read_text(encoding="utf-8"))
    sin_cfg = cfg.get("sinopse", {})
    hab_sinopse = bool(sin_cfg.get("habilitado", True))
    max_chars = int(sin_cfg.get("max_chars", 120))
    tmdb_max = int(TMDB_MAX_ENV or sin_cfg.get("tmdb_max_por_execucao", 80))
    bloqueados = tuple(b.lower() for b in cfg.get("filtros", {}).get("bloquear_grupos", []))

    itens = json.loads((TMP_DIR / "coletado.json").read_text(encoding="utf-8"))
    cache = carregar_cache()
    consultas = 0
    vistos = set()
    normalizados = []

    for item in itens:
        url = (item.get("url") or "").strip()
        grupo = (item.get("grupo") or "Geral").strip()
        if not url or url in vistos:
            continue
        if bloqueados and any(b in grupo.lower() for b in bloqueados):
            continue
        vistos.add(url)

        nome = re.sub(r"\s+", " ", (item.get("nome") or "Sem Nome").strip())
        tipo = item.get("tipo", "live")
        sinopse = ""

        if hab_sinopse and tipo in ("movie", "series"):
            titulo_limpo = limpar_titulo(nome)
            chave = f"{tipo}:{titulo_limpo.lower()}"
            if titulo_limpo:
                if chave not in cache and consultas < tmdb_max:
                    cache[chave] = buscar_tmdb(titulo_limpo, tipo)
                    consultas += 1
                sinopse = (cache.get(chave) or "").strip()
                if max_chars > 0 and len(sinopse) > max_chars:
                    sinopse = sinopse[: max_chars - 1].rstrip() + "…"

        normalizados.append({
            "nome": nome,
            "grupo": grupo,
            "letra": slug_letra(nome),
            "logo": item.get("logo", ""),
            "tipo": tipo,
            "sinopse": sinopse,
            "url": url,
        })

    if consultas > 0:
        salvar_cache(cache)

    (TMP_DIR / "normalizado.json").write_text(
        json.dumps(normalizados, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"Normalizados: {len(normalizados)} (novas sinopses TMDB: {consultas}).")


if __name__ == "__main__":
    main()