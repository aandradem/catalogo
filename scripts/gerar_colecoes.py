import json
import os
import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import requests

TMP_DIR = Path(".tmp")
OUT_DIR = Path("dist-pages")
DATA_DIR = OUT_DIR / "data"
CACHE_PATH = Path("cache/colecoes_tmdb.json")
MANUAL_PATH = Path("config/colecoes-manual.txt")
TMDB_API_KEY = os.getenv("TMDB_API_KEY", "").strip()

REGRAS_COLECOES = [
    ("franquia", "star-wars", "franquias", "Star Wars", [r"\bstar wars\b"]),
    ("franquia", "harry-potter", "franquias", "Harry Potter", [r"\bharry potter\b", r"\banimais fantasticos\b"]),
    ("franquia", "velozes-e-furiosos", "franquias", "Velozes e Furiosos", [r"\bvelozes e furiosos\b", r"\bfast\s*&\s*furious\b"]),
    ("franquia", "senhor-dos-aneis", "franquias", "O Senhor dos Anéis", [r"\bsenhor dos aneis\b", r"\bhobbit\b"]),
    ("franquia", "batman", "franquias", "Batman", [r"\bbatman\b", r"\bcavaleiro das trevas\b"]),
    ("franquia", "homem-aranha", "franquias", "Homem-Aranha", [r"\bhomem[- ]aranha\b", r"\bspider[- ]man\b"]),
    ("estudio", "disney", "estudios", "Disney", [r"\bdisney\b", r"\bpixar\b"]),
    ("estudio", "marvel", "estudios", "Marvel", [r"\bmarvel\b", r"\bvingadores\b", r"\bavengers\b"]),
    ("estudio", "dc", "estudios", "DC Comics", [r"\bdc\b", r"\bliga da justica\b"]),
    ("estudio", "pixar", "estudios", "Pixar", [r"\bpixar\b"]),
    ("canal", "hbo", "canais", "HBO", [r"\bhbo\b"]),
    ("canal", "telecine", "canais", "Telecine", [r"\btelecine\b"]),
    ("canal", "espn", "canais", "ESPN", [r"\bespn\b"]),
    ("canal", "globo", "canais", "Globo / Globoplay", [r"\bglobo\b", r"\bgloboplay\b"]),
    ("tema", "terror-slasher", "temas", "Terror e Suspense", [r"\bterror\b", r"\bhorror\b", r"\bsuspense\b"]),
    ("tema", "animacao-familia", "temas", "Animação e Família", [r"\banimacao\b", r"\bfamilia\b", r"\binfantil\b"]),
    ("tema", "acao-adrenalina", "temas", "Ação e Adrenalina", [r"\bacao\b", r"\badrenalina\b", r"\bguerra\b"]),
]


def norm(texto: str) -> str:
    txt = unicodedata.normalize("NFKD", texto or "")
    txt = "".join(c for c in txt if not unicodedata.combining(c)).lower()
    return re.sub(r"\s+", " ", txt).strip()


def slug_id(texto: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", norm(texto)).strip("-")
    return s or "item"


def carregar_cache_tmdb() -> dict:
    if CACHE_PATH.exists():
        try:
            return json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def salvar_cache_tmdb(cache: dict) -> None:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")


def consultar_colecao_tmdb(titulo: str, cache: dict) -> tuple[str, str] | None:
    if not TMDB_API_KEY:
        return None
    chave = norm(titulo)
    if not chave:
        return None
    if chave in cache:
        val = cache[chave]
        return (val["id"], val["nome"]) if val else None
    try:
        r = requests.get(
            "https://api.themoviedb.org/3/search/movie",
            params={"api_key": TMDB_API_KEY, "language": "pt-BR", "query": titulo},
            timeout=6,
        )
        if r.status_code != 200:
            cache[chave] = None
            return None
        results = r.json().get("results") or []
        if not results:
            cache[chave] = None
            return None
        movie_id = results[0].get("id")
        if not movie_id:
            cache[chave] = None
            return None
        det = requests.get(
            f"https://api.themoviedb.org/3/movie/{movie_id}",
            params={"api_key": TMDB_API_KEY, "language": "pt-BR"},
            timeout=6,
        )
        col = (det.json().get("belongs_to_collection") or {}) if det.status_code == 200 else {}
        if col.get("id") and col.get("name"):
            registro = {"id": f"tmdb-{col['id']}", "nome": col["name"]}
            cache[chave] = registro
            return (registro["id"], registro["nome"])
        cache[chave] = None
        return None
    except Exception:
        return None


def ler_manuais() -> tuple[list[tuple[str, str, str, str]], list[tuple[str, str, str]]]:
    filtros = []
    colecoes = []
    if not MANUAL_PATH.exists():
        return filtros, colecoes
    for linha in MANUAL_PATH.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#"):
            continue
        partes = linha.split("\t")
        if len(partes) == 4:
            filtros.append(tuple(p.strip() for p in partes))
        elif len(partes) == 3:
            colecoes.append(tuple(p.strip() for p in partes))
    return filtros, colecoes


def main() -> None:
    norm_path = TMP_DIR / "normalizado.json"
    if not norm_path.exists():
        raise SystemExit("Falha: .tmp/normalizado.json não encontrado.")

    itens = json.loads(norm_path.read_text(encoding="utf-8"))
    cache_tmdb = carregar_cache_tmdb()
    consultas_tmdb = 0
    max_consultas_tmdb = int(os.getenv("TMDB_COLECOES_MAX", "40"))

    filtros_map = {}
    grupos_itens = defaultdict(list)

    for filtro, cid, grupo, rotulo, _ in REGRAS_COLECOES:
        filtros_map[cid] = (filtro, cid, grupo, rotulo)

    for filtro, cid, grupo, rotulo in ler_manuais()[0]:
        filtros_map[cid] = (filtro, cid, grupo, rotulo)

    for idx, it in enumerate(itens, start=1):
        nome = it.get("nome") or ""
        cat = it.get("categoria") or ""
        alvo = norm(f"{cat} {nome}")
        item_id = slug_id(f"{it.get('macro', 'item')}-{idx}-{nome[:30]}")

        casou = False
        for filtro, cid, grupo, rotulo, padroes in REGRAS_COLECOES:
            if any(re.search(p, alvo) for p in padroes):
                grupos_itens[("franquia" if filtro == "franquia" else grupo, cid, rotulo)].append(item_id)
                casou = True

        if not casou and it.get("macro") == "filmes" and consultas_tmdb < max_consultas_tmdb:
            col = consultar_colecao_tmdb(nome, cache_tmdb)
            consultas_tmdb += 1
            if col:
                cid, rotulo = col
                filtros_map.setdefault(slug_id(cid), ("franquia", slug_id(cid), "franquias", rotulo))
                grupos_itens[("franquias", slug_id(cid), rotulo)].append(item_id)

    if consultas_tmdb > 0:
        salvar_cache_tmdb(cache_tmdb)

    _, colecoes_manuais = ler_manuais()
    for tipo, titulo, ids_raw in colecoes_manuais:
        ids = [i.strip() for i in ids_raw.split(",") if i.strip()]
        grupos_itens[(tipo, slug_id(titulo), titulo)].extend(ids)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    linhas = [
        "# Coleções do acervo: franquias, estúdios e canais, temas.",
        "# Gerado por gerar_colecoes.py, do TMDB. Não editar à mão (exceções: colecoes-manual.txt).",
        "# filtro\tid\tgrupo\trótulo",
    ]
    for filtro, cid, grupo, rotulo in sorted(filtros_map.values(), key=lambda x: (x[2], x[3])):
        linhas.append(f"{filtro}\t{cid}\t{grupo}\t{rotulo}")

    linhas.append("# tipo\ttítulo\tids")
    colecoes_json = []
    for (tipo, cid, titulo), ids in sorted(grupos_itens.items(), key=lambda x: (x[0][0], x[0][2])):
        ids_unicos = list(dict.fromkeys(ids))
        if not ids_unicos:
            continue
        ids_str = ",".join(ids_unicos[:500])
        linhas.append(f"{tipo}\t{titulo}\t{ids_str}")
        colecoes_json.append({
            "tipo": tipo,
            "id": cid,
            "titulo": titulo,
            "quantidade": len(ids_unicos),
            "ids_amostra": ids_unicos[:50],
        })

    (OUT_DIR / "colecoes.txt").write_text("\n".join(linhas) + "\n", encoding="utf-8")
    (DATA_DIR / "colecoes.json").write_text(
        json.dumps(
            {
                "atualizado_em": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                "total_colecoes": len(colecoes_json),
                "colecoes": colecoes_json,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"OK: {len(colecoes_json)} coleções gravadas em dist-pages/colecoes.txt")


if __name__ == "__main__":
    main()
