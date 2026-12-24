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
TMDB_MAX = int(os.getenv("TMDB_MAX_PER_RUN", "80"))

FORCAR_STREAMS = (
    "ao vivo",
    "24h",
    "canais",
    "filmes e series",
    "filmes e séries",
)
TERMOS_ADULTOS = ("xxx", "adulto", "adultos", "porn", "hentai", "+18", "sexy")


def norm(txt: str) -> str:
    t = unicodedata.normalize("NFKD", txt or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return re.sub(r"\s+", " ", t).strip()


def nome_arquivo_seguro(nome: str) -> str:
    t = unicodedata.normalize("NFKD", nome or "")
    t = "".join(c for c in t if not unicodedata.combining(c))
    s = re.sub(r'[\\/:*?"<>|]+', "_", t)
    s = re.sub(r"\s+", " ", s).strip(" .")
    return s or "Geral"


def bate_categoria_adulta(grupo: str) -> bool:
    g = norm(grupo)
    tokens = {tok for tok in re.split(r"[^a-z0-9+]+", g) if tok}
    return any(t == g or t in tokens for t in TERMOS_ADULTOS)


def limpar_titulo_tmdb(nome: str) -> str:
    t = re.sub(r"\b(4K|UHD|FHD|HD|SD|CAM|DUB|DUBLADO|LEG|LEGENDADO|NAC)\b", "", nome, flags=re.I)
    t = re.sub(r"\[[^\]]*\]|\([^)]*\)", "", t)
    return re.sub(r"\s+", " ", t).strip()


def extrair_serie_e_temporada(nome: str) -> tuple[str, str]:
    base = limpar_titulo_tmdb(nome)

    m = re.search(r"(?i)\b(?:s|t|temporada)\s*0?(\d{1,2})\s*(?:e|ep|episodio|episódio)?\b", base)
    if m:
        temp = f"Temporada {int(m.group(1)):02d}"
        serie = re.sub(r"(?i)\b(?:s|t|temporada)\s*0?\d{1,2}.*$", "", base)
        serie = re.sub(r"[-–:|]+$", "", serie).strip() or "Sem Nome"
        return serie, temp

    m2 = re.search(r"(?i)\b(\d{1,2})x\d{1,3}\b", base)
    if m2:
        temp = f"Temporada {int(m2.group(1)):02d}"
        serie = re.sub(r"(?i)\b\d{1,2}x\d{1,3}.*$", "", base)
        serie = re.sub(r"[-–:|]+$", "", serie).strip() or "Sem Nome"
        return serie, temp

    return base or "Sem Nome", "Avulsos"


def detectar_macro(grupo: str, url: str) -> str:
    g = norm(grupo)
    u = (url or "").lower()

    if bate_categoria_adulta(grupo):
        return "adultos"
    if any(k in g for k in FORCAR_STREAMS) or ".m3u8" in u or "/live/" in u:
        return "streams"
    if any(k in g for k in ("serie", "series", "série", "séries", "temporada", "novela", "novelas", "anime", "dorama")) or "/series/" in u:
        return "series"
    if any(k in g for k in ("filme", "filmes", "vod", "cinema")) or "/movie/" in u:
        return "filmes"
    return "streams"


def carregar_cache() -> dict:
    if not CACHE_PATH.exists():
        return {}
    data = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def buscar_tmdb(titulo: str, tipo: str) -> str:
    if not TMDB_API_KEY:
        return ""
    try:
        r = requests.get(
            f"https://api.themoviedb.org/3/search/{tipo}",
            params={"api_key": TMDB_API_KEY, "language": "pt-BR", "query": titulo},
            timeout=6,
        )
        if r.status_code != 200:
            return ""
        res = r.json().get("results") or []
        return re.sub(r"\s+", " ", (res[0].get("overview") or "").strip())[:120] if res else ""
    except Exception:
        return ""


def main() -> None:
    cfg = json.loads(Path("config/config.json").read_text(encoding="utf-8")) if Path("config/config.json").exists() else {}
    max_chars = int(cfg.get("sinopse", {}).get("max_chars", 120))
    ttl = int(cfg.get("sinopse", {}).get("negativo_ttl_dias", 7)) * 86400

    itens = json.loads((TMP_DIR / "coletado.json").read_text(encoding="utf-8"))
    cache = carregar_cache()
    agora = int(time.time())
    consultas = 0
    vistos = set()
    saida = []

    for it in itens:
        url = (it.get("url") or "").strip()
        if not url or url in vistos:
            continue
        vistos.add(url)

        grupo_original = re.sub(r"\s+", " ", (it.get("grupo") or "Geral").strip()) or "Geral"
        nome = re.sub(r"\s+", " ", (it.get("nome") or "Sem Nome").strip())
        macro = detectar_macro(grupo_original, url)

        serie_nome = ""
        temporada = ""
        if macro == "series":
            serie_nome, temporada = extrair_serie_e_temporada(nome)

        sinopse = ""
        if macro in ("filmes", "series") and TMDB_API_KEY:
            titulo = serie_nome if macro == "series" else limpar_titulo_tmdb(nome)
            chave = f"{macro}:{norm(titulo)}"
            entry = cache.get(chave)
            if titulo and (entry is None or (entry.get("miss") and agora - entry.get("ts", 0) > ttl)) and consultas < TMDB_MAX:
                texto = buscar_tmdb(titulo, "tv" if macro == "series" else "movie")
                entry = {"texto": texto, "ts": agora, "miss": not bool(texto)}
                cache[chave] = entry
                consultas += 1
            if entry:
                sinopse = (entry.get("texto") or "")[:max_chars]

        saida.append({
            "macro": macro,
            "categoria": grupo_original,
            "serie": serie_nome,
            "temporada": temporada,
            "nome": nome,
            "logo": it.get("logo", ""),
            "sinopse": sinopse,
            "url": url,
        })

    if consultas:
        CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")

    (TMP_DIR / "normalizado.json").write_text(json.dumps(saida, ensure_ascii=False), encoding="utf-8")
    print(f"OK: {len(saida)} itens | novas sinopses: {consultas}")


if __name__ == "__main__":
    main()
