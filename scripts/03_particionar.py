import json
import re
import shutil
import unicodedata
from collections import defaultdict
from pathlib import Path

TMP_DIR = Path(".tmp")
OUT_DIR = Path("dist-pages")


def slug(texto: str) -> str:
    txt = unicodedata.normalize("NFKD", texto or "")
    txt = "".join(c for c in txt if not unicodedata.combining(c)).lower()
    s = re.sub(r"[^a-z0-9]+", "_", txt).strip("_")
    return s or "geral"


def chave_ordenacao(nome: str) -> str:
    txt = unicodedata.normalize("NFKD", nome or "")
    txt = "".join(c for c in txt if not unicodedata.combining(c)).lower()
    txt = re.sub(r"\b(4k|uhd|fhd|hd|sd|dub|dublado|leg|legendado)\b", "", txt)
    return re.sub(r"\s+", " ", txt).strip()


def escrever_m3u(caminho: Path, lista: list[dict], inc_desc: bool) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    linhas = ["#EXTM3U"]
    for it in lista:
        nome = it.get("nome", "Sem Nome")
        sinopse = (it.get("sinopse") or "").strip()
        titulo_exibido = f"{nome} — {sinopse}" if sinopse else nome
        linhas.append(
            f'#EXTINF:-1 tvg-logo="{it.get("logo", "")}" group-title="{it.get("grupo", "Geral")}",{titulo_exibido}'
        )
        if inc_desc and sinopse:
            linhas.append(f"#EXTVLCOPT:program-title={nome}")
        linhas.append(it["url"])
    caminho.write_text("\n".join(linhas) + "\n", encoding="utf-8")


def main() -> None:
    cfg_path = Path("config/config.json")
    cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}

    catalogo_nome = cfg.get("catalogo_nome") or cfg.get("fonte_nome") or "catalogo"
    base_url = (cfg.get("base_url_pages") or "https://aandradem.github.io/catalogo").rstrip("/")
    part_cfg = cfg.get("particionamento", {})
    limite = int(part_cfg.get("limite_por_categoria", 500))
    max_series_files = int(part_cfg.get("max_series_arquivos_por_letra", 200))
    incluir_adultos_raiz = bool(part_cfg.get("incluir_adultos_no_raiz", False))
    inc_desc = bool(cfg.get("sinopse", {}).get("incluir_description", False))

    itens = json.loads((TMP_DIR / "normalizado.json").read_text(encoding="utf-8"))

    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    streams_tree = defaultdict(lambda: defaultdict(list))
    filmes_tree = defaultdict(lambda: defaultdict(list))
    series_tree = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    adultos_tree = defaultdict(lambda: defaultdict(list))

    for it in itens:
        macro = it.get("macro", "streams")
        cat = it.get("departamento", "geral")
        letra = it.get("letra", "0-9")

        if macro == "adultos":
            if len(adultos_tree[cat][letra]) < limite:
                adultos_tree[cat][letra].append(it)
        elif macro == "filmes":
            if len(filmes_tree[cat][letra]) < limite:
                filmes_tree[cat][letra].append(it)
        elif macro == "series":
            serie_nome = it.get("serie_nome") or "Serie Sem Nome"
            if len(series_tree[cat][letra][serie_nome]) < limite:
                series_tree[cat][letra][serie_nome].append(it)
        else:
            if len(streams_tree[letra][cat]) < limite:
                streams_tree[letra][cat].append(it)

    manifest_estrutura = {"streams": {}, "filmes": {}, "series": {}, "adultos": {}}
    raiz_linhas = ["#EXTM3U"]
    total_particoes = 0

    # 1. STREAMS: letra -> categoria
    streams_idx = ["#EXTM3U"]
    for letra in sorted(streams_tree.keys()):
        letra_idx = ["#EXTM3U"]
        manifest_estrutura["streams"][letra] = {}
        for cat in sorted(streams_tree[letra].keys()):
            lista = sorted(streams_tree[letra][cat], key=lambda x: chave_ordenacao(x.get("nome", "")))
            rel = f"streams/{letra}/{cat}.m3u"
            escrever_m3u(OUT_DIR / rel, lista, inc_desc)
            url = f"{base_url}/{rel}"
            letra_idx.append(f'#EXTINF:-1 group-title="{cat}",{cat} ({len(lista)})')
            letra_idx.append(url)
            manifest_estrutura["streams"][letra][cat] = {"quantidade": len(lista), "url": url}
            total_particoes += 1
        rel_idx = f"streams/{letra}/index.m3u"
        (OUT_DIR / rel_idx).write_text("\n".join(letra_idx) + "\n", encoding="utf-8")
        streams_idx.append(f'#EXTINF:-1 group-title="streams",{letra.upper()}')
        streams_idx.append(f"{base_url}/{rel_idx}")
    (OUT_DIR / "streams/index.m3u").write_text("\n".join(streams_idx) + "\n", encoding="utf-8")
    raiz_linhas += ['#EXTINF:-1 group-title="Catalogo",STREAMS', f"{base_url}/streams/index.m3u"]

    # 2. FILMES: categoria -> letra
    filmes_idx = ["#EXTM3U"]
    for cat in sorted(filmes_tree.keys()):
        cat_idx = ["#EXTM3U"]
        manifest_estrutura["filmes"][cat] = {}
        for letra in sorted(filmes_tree[cat].keys()):
            lista = sorted(filmes_tree[cat][letra], key=lambda x: chave_ordenacao(x.get("nome", "")))
            rel = f"filmes/{cat}/{letra}.m3u"
            escrever_m3u(OUT_DIR / rel, lista, inc_desc)
            url = f"{base_url}/{rel}"
            cat_idx.append(f'#EXTINF:-1 group-title="{cat}",{letra.upper()} ({len(lista)})')
            cat_idx.append(url)
            manifest_estrutura["filmes"][cat][letra] = {"quantidade": len(lista), "url": url}
            total_particoes += 1
        rel_idx = f"filmes/{cat}/index.m3u"
        (OUT_DIR / rel_idx).write_text("\n".join(cat_idx) + "\n", encoding="utf-8")
        filmes_idx.append(f'#EXTINF:-1 group-title="filmes",{cat}')
        filmes_idx.append(f"{base_url}/{rel_idx}")
    (OUT_DIR / "filmes/index.m3u").write_text("\n".join(filmes_idx) + "\n", encoding="utf-8")
    raiz_linhas += ['#EXTINF:-1 group-title="Catalogo",FILMES', f"{base_url}/filmes/index.m3u"]

    # 3. SERIES: categoria -> letra -> serie (com avulsos.m3u se exceder teto)
    series_idx = ["#EXTM3U"]
    for cat in sorted(series_tree.keys()):
        cat_idx = ["#EXTM3U"]
        manifest_estrutura["series"][cat] = {}
        for letra in sorted(series_tree[cat].keys()):
            letra_idx = ["#EXTM3U"]
            manifest_estrutura["series"][cat][letra] = {}
            series_ordenadas = sorted(series_tree[cat][letra].keys(), key=chave_ordenacao)
            avulsos = []

            for idx_s, serie_nome in enumerate(series_ordenadas):
                lista = sorted(series_tree[cat][letra][serie_nome], key=lambda x: chave_ordenacao(x.get("nome", "")))
                if idx_s >= max_series_files:
                    avulsos.extend(lista)
                    continue
                s_slug = slug(serie_nome)
                rel = f"series/{cat}/{letra}/{s_slug}.m3u"
                escrever_m3u(OUT_DIR / rel, lista, inc_desc)
                url = f"{base_url}/{rel}"
                letra_idx.append(f'#EXTINF:-1 group-title="{serie_nome}",{serie_nome} ({len(lista)})')
                letra_idx.append(url)
                manifest_estrutura["series"][cat][letra][serie_nome] = {"quantidade": len(lista), "url": url}
                total_particoes += 1

            if avulsos:
                rel_av = f"series/{cat}/{letra}/avulsos.m3u"
                escrever_m3u(OUT_DIR / rel_av, avulsos[:limite], inc_desc)
                url_av = f"{base_url}/{rel_av}"
                letra_idx.append(f'#EXTINF:-1 group-title="avulsos",AVULSOS ({len(avulsos[:limite])})')
                letra_idx.append(url_av)
                manifest_estrutura["series"][cat][letra]["avulsos"] = {"quantidade": len(avulsos[:limite]), "url": url_av}
                total_particoes += 1

            rel_letra_idx = f"series/{cat}/{letra}/index.m3u"
            (OUT_DIR / rel_letra_idx).write_text("\n".join(letra_idx) + "\n", encoding="utf-8")
            cat_idx.append(f'#EXTINF:-1 group-title="{cat}",{letra.upper()}')
            cat_idx.append(f"{base_url}/{rel_letra_idx}")
        rel_cat_idx = f"series/{cat}/index.m3u"
        (OUT_DIR / rel_cat_idx).write_text("\n".join(cat_idx) + "\n", encoding="utf-8")
        series_idx.append(f'#EXTINF:-1 group-title="series",{cat}')
        series_idx.append(f"{base_url}/{rel_cat_idx}")
    (OUT_DIR / "series/index.m3u").write_text("\n".join(series_idx) + "\n", encoding="utf-8")
    raiz_linhas += ['#EXTINF:-1 group-title="Catalogo",SERIES', f"{base_url}/series/index.m3u"]

    # 4. ADULTOS: pasta separada
    adultos_idx = ["#EXTM3U"]
    for cat in sorted(adultos_tree.keys()):
        cat_idx = ["#EXTM3U"]
        manifest_estrutura["adultos"][cat] = {}
        for letra in sorted(adultos_tree[cat].keys()):
            lista = sorted(adultos_tree[cat][letra], key=lambda x: chave_ordenacao(x.get("nome", "")))
            rel = f"adultos/{cat}/{letra}.m3u"
            escrever_m3u(OUT_DIR / rel, lista, inc_desc)
            url = f"{base_url}/{rel}"
            cat_idx.append(f'#EXTINF:-1 group-title="{cat}",{letra.upper()} ({len(lista)})')
            cat_idx.append(url)
            manifest_estrutura["adultos"][cat][letra] = {"quantidade": len(lista), "url": url}
            total_particoes += 1
        rel_idx = f"adultos/{cat}/index.m3u"
        (OUT_DIR / rel_idx).write_text("\n".join(cat_idx) + "\n", encoding="utf-8")
        adultos_idx.append(f'#EXTINF:-1 group-title="adultos",{cat}')
        adultos_idx.append(f"{base_url}/{rel_idx}")
    (OUT_DIR / "adultos/index.m3u").write_text("\n".join(adultos_idx) + "\n", encoding="utf-8")
    if incluir_adultos_raiz:
        raiz_linhas += ['#EXTINF:-1 group-title="Adultos",ADULTOS', f"{base_url}/adultos/index.m3u"]

    (OUT_DIR / "raiz.m3u").write_text("\n".join(raiz_linhas) + "\n", encoding="utf-8")
    manifest = {
        "catalogo": catalogo_nome,
        "total_itens": len(itens),
        "total_particoes": total_particoes,
        "macros": {
            "streams": f"{base_url}/streams/index.m3u",
            "filmes": f"{base_url}/filmes/index.m3u",
            "series": f"{base_url}/series/index.m3u",
            "adultos": f"{base_url}/adultos/index.m3u",
        },
        "estrutura": manifest_estrutura,
    }
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Geradas {total_particoes} partições (streams, filmes, series, adultos).")


if __name__ == "__main__":
    main()
