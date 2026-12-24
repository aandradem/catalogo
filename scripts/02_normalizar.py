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


def norm(txt: str) -> str:
    t = unicodedata.normalize("NFKD", txt or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return re.sub(r"\s+", " ", t).strip()


def bate_categoria_adulta(grupo: str, termos: tuple[str, ...]) -> bool:
    g = norm(grupo)
    tokens = {tok for tok in re.split(r"[^a-z0-9+]+", g) if tok}
    return any(t == g or t in tokens for t in termos if t)


def limpar_titulo_tmdb(nome: str) -> str:
    t = re.sub(r"(?i)(tvg-logo|group-title|tvg-id|tvg-name)=[\"']?[^\"']*[\"']?", " ", nome or "")
    t = re.sub(r"\b(4K|UHD|FHD|HD|SD|CAM|DUB|DUBLADO|LEG|LEGENDADO|NAC)\b", "", t, flags=re.I)
    t = re.sub(r"\[[^\]]*\]|\([^)]*\)", "", t)
    return re.sub(r"\s+", " ", t).strip()


def extrair_serie_e_temporada(nome: str) -> tuple[str, str]:
    base = limpar_titulo_tmdb(nome)

    m = re.search(r"(?i)\b(?:s|t|temporada)\s*0?(\d{1,2})\s*(?:e|ep|episodio|episódio)?\b", base)
    if m:
        temp = f"Temporada {int(m.group(1)):02d}"
        serie = re.sub(r"(?i)\b(?:s|t|temporada)\s*0?\d{1,2}.*$", "", base)
        serie = re.sub(r"[-–:|]+$", "", serie).strip()
        serie = serie[:80].strip() or "Sem Nome"
        return serie, temp

    m2 = re.search(r"(?i)\b(\d{1,2})x\d{1,3}\b", base)
    if m2:
        temp = f"Temporada {int(m2.group(1)):02d}"
        serie = re.sub(r"(?i)\b\d{1,2}x\d{1,3}.*$", "", base)
        serie = re.sub(r"[-–:|]+$", "", serie).strip()
        serie = serie[:80].strip() or "Sem Nome"
        return serie, temp

    return (base[:80].strip() or "Sem Nome"), "Avulsos"


def detectar_macro(
    grupo: str,
    url: str,
    forcar_streams: tuple[str, ...],
    categorias_adultas: tuple[str, ...],
) -> str:
    g = norm(grupo)
    u = (url or "").lower()

    if categorias_adultas and bate_categoria_adulta(grupo, categorias_adultas):
        return "adultos"
    if any(k in g for k in forcar_streams) or ".m3u8" in u or "/live/" in u:
        return "streams"
    if any(k in g for k in ("serie", "series", "série", "séries", "temporada", "novela", "novelas", "anime", "dorama")) or "/series/" in u:
        return "series"
    if any(k in g for k in ("filme", "filmes", "vod", "cinema")) or "/movie/" in u:
        return "filmes"
    return "streams"


def carregar_cache() -> dict:
    if not CACHE_PATH.exists():
        return {}
    raw = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return {}
    agora = int(time.time())
    migrado = {}
    for k, v in raw.items():
        if isinstance(v, str):
            migrado[k] = {"texto": v, "ts": agora, "miss": v == ""}
        elif isinstance(v, dict):
            migrado[k] = v
    return migrado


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
        return re.sub(r"\s+", " ", (res[0].get("overview") or "").strip())[:240] if res else ""
    except Exception:
        return ""


def main() -> None:
    cfg = json.loads(Path("config/config.json").read_text(encoding="utf-8")) if Path("config/config.json").exists() else {}
    sin_cfg = cfg.get("sinopse", {})
    hab_sinopse = bool(sin_cfg.get("habilitado", True))
    max_chars = int(sin_cfg.get("max_chars", 120))
    ttl = int(sin_cfg.get("negativo_ttl_dias", 7)) * 86400
    tmdb_max = int(TMDB_MAX_ENV or sin_cfg.get("tmdb_max_por_execucao", 80))

    filtros = cfg.get("filtros", {})
    bloqueados = tuple(norm(b) for b in filtros.get("bloquear_grupos", []))
    categorias_adultas = tuple(
        norm(a) for a in (filtros.get("categorias_adultas") or filtros.get("grupos_adultos") or [])
    )
    forcar_streams = tuple(norm(g) for g in filtros.get("grupos_forcar_streams", []))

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

        grupo_original = re.sub(r"\s+", " ", (it.get("grupo") or "Geral").strip()) or "Geral"
        g_norm = norm(grupo_original)
        if bloqueados and any(b in g_norm for b in bloqueados):
            continue

        vistos.add(url)
        nome = re.sub(r"\s+", " ", (it.get("nome") or "Sem Nome").strip())
        macro = detectar_macro(grupo_original, url, forcar_streams, categorias_adultas)

        serie_nome = ""
        temporada = ""
        if macro == "series":
            serie_nome, temporada = extrair_serie_e_temporada(nome)

        sinopse = ""
        if hab_sinopse and macro in ("filmes", "series") and TMDB_API_KEY:
            titulo = serie_nome if macro == "series" else limpar_titulo_tmdb(nome)
            chave = f"{macro}:{norm(titulo)}"
            entry = cache.get(chave)
            expirado = entry and entry.get("miss") and (agora - int(entry.get("ts", 0)) > ttl)
            if titulo and (entry is None or expirado) and consultas < tmdb_max:
                texto = buscar_tmdb(titulo, "tv" if macro == "series" else "movie")
                entry = {"texto": texto, "ts": agora, "miss": not bool(texto)}
                cache[chave] = entry
                consultas += 1
            if entry:
                sinopse = (entry.get("texto") or "").strip()
                if max_chars > 0 and len(sinopse) > max_chars:
                    sinopse = sinopse[: max_chars - 1].rstrip() + "…"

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
