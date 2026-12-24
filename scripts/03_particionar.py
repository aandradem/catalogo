import hashlib
import json
import re
import shutil
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

TMP_DIR = Path(".tmp")
OUT_DIR = Path("dist-pages")
SSIPTV_DIR = OUT_DIR / "ssiptv"
DATA_DIR = OUT_DIR / "data"
LOGOS_DIR = Path("logos")


def slug(texto: str, max_len: int = 64) -> str:
    limpo = re.sub(r"(?i)(tvg-logo|group-title|tvg-id|tvg-name)=[\"']?[^\"']*[\"']?", " ", texto or "")
    txt = unicodedata.normalize("NFKD", limpo)
    txt = "".join(c for c in txt if not unicodedata.combining(c)).lower()
    s = re.sub(r"[^a-z0-9]+", "-", txt).strip("-") or "geral"
    if len(s) <= max_len:
        return s
    h = hashlib.md5(s.encode("utf-8")).hexdigest()[:8]
    corte = max(1, max_len - 9)
    return f"{s[:corte].rstrip('-')}-{h}"


def chave_logo_local(nome: str, grupo: str) -> str:
    if not LOGOS_DIR.exists():
        return ""
    candidatos = [slug(nome, 48).replace("-", "_"), slug(grupo, 48).replace("-", "_")]
    for base in candidatos:
        for ext in (".png", ".jpg", ".jpeg", ".webp"):
            arq = LOGOS_DIR / f"{base}{ext}"
            if arq.exists():
                return f"logos/{arq.name}"
    return ""


def gravar_m3u(caminho: Path, lista: list[dict], grupo_padrao: str) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    linhas = ["#EXTM3U"]
    for it in lista:
        nome = it.get("nome", "Sem Nome")
        sinopse = (it.get("sinopse") or "").strip()
        titulo = f"{nome} — {sinopse}" if sinopse else nome
        logo = it.get("logo_resolvida") or it.get("logo") or ""
        linhas.append(f'#EXTINF:-1 tvg-logo="{logo}" group-title="{grupo_padrao}",{titulo}')
        linhas.append(it["url"])
    caminho.write_text("\n".join(linhas) + "\n", encoding="utf-8")


def carregar_snapshot_anterior() -> dict:
    prev = Path("cache/snapshot_anterior.json")
    if prev.exists():
        try:
            return json.loads(prev.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def main() -> None:
    cfg = json.loads(Path("config/config.json").read_text(encoding="utf-8")) if Path("config/config.json").exists() else {}
    repo_owner = cfg.get("repo_owner", "aandradem")
    repo_nome = cfg.get("catalogo_nome") or cfg.get("fonte_nome") or "catalogo"
    base_url = (cfg.get("base_url_pages") or f"https://{repo_owner}.github.io/{repo_nome}").rstrip("/")
    limite = int(cfg.get("particionamento", {}).get("limite_por_categoria", 500))
    max_seg = int(cfg.get("particionamento", {}).get("max_segmento_chars", 64))
    incluir_adultos_raiz = bool(cfg.get("particionamento", {}).get("incluir_adultos_no_raiz", False))

    itens = json.loads((TMP_DIR / "normalizado.json").read_text(encoding="utf-8"))
    agora_iso = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    for sub in ("filmes", "series", "streams", "adultos"):
        (SSIPTV_DIR / sub).mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    if Path("_headers").exists():
        shutil.copy2("_headers", OUT_DIR / "_headers")
    if LOGOS_DIR.exists():
        shutil.copytree(LOGOS_DIR, OUT_DIR / "logos", dirs_exist_ok=True)

    capas_cache = {}
    streams = defaultdict(list)
    filmes = defaultdict(list)
    adultos = defaultdict(list)
    series = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))

    sem_sinopse_vod = 0
    series_avulsas = 0
    urls_vistas = set()
    duplicatas = 0

    for it in itens:
        url = (it.get("url") or "").strip()
        if url in urls_vistas:
            duplicatas += 1
            continue
        urls_vistas.add(url)

        macro = it.get("macro", "streams")
        cat = it.get("categoria") or "Geral"
        nome = it.get("nome") or "Sem Nome"

        logo_local = chave_logo_local(nome, cat)
        logo_ext = (it.get("logo") or "").strip()
        logo_final = f"{base_url}/{logo_local}" if logo_local else logo_ext
        it["logo_resolvida"] = logo_final

        chave_capa = slug(nome, 48)
        if logo_final and chave_capa not in capas_cache:
            capas_cache[chave_capa] = logo_final

        if macro in ("filmes", "series") and not (it.get("sinopse") or "").strip():
            sem_sinopse_vod += 1

        if macro == "streams":
            if len(streams[cat]) < limite:
                streams[cat].append(it)
        elif macro == "filmes":
            if len(filmes[cat]) < limite:
                filmes[cat].append(it)
        elif macro == "adultos":
            if len(adultos[cat]) < limite:
                adultos[cat].append(it)
        elif macro == "series":
            serie = it.get("serie") or "Sem Nome"
            temp = it.get("temporada") or "Avulsos"
            if temp == "Avulsos":
                series_avulsas += 1
            if len(series[cat][serie][temp]) < limite:
                series[cat][serie][temp].append(it)

    manifest = {
        "repositorio": f"{repo_owner}/{repo_nome}",
        "atualizado_em": agora_iso,
        "base_url": base_url,
        "streams": {},
        "filmes": {},
        "series": {},
        "adultos": {},
    }
    lista_geral = ["#EXTM3U"]
    raiz_ssiptv = ["#EXTM3U"]

    # 1. STREAMS
    idx_streams = ["#EXTM3U"]
    for cat in sorted(streams.keys(), key=str.lower):
        lista = sorted(streams[cat], key=lambda x: x["nome"].lower())
        rel = f"ssiptv/streams/{slug(cat, max_seg)}.m3u"
        gravar_m3u(OUT_DIR / rel, lista, cat)
        url = f"{base_url}/{rel}"
        manifest["streams"][cat] = {"quantidade": len(lista), "url": url}
        idx_streams += [f'#EXTINF:-1 group-title="streams",{cat} ({len(lista)})', url]
        lista_geral += [f'#EXTINF:-1 group-title="Streams",{cat} ({len(lista)})', url]
    (SSIPTV_DIR / "streams/index.m3u").write_text("\n".join(idx_streams) + "\n", encoding="utf-8")
    raiz_ssiptv += ['#EXTINF:-1 group-title="Catalogo",Streams', f"{base_url}/ssiptv/streams/index.m3u"]

    # 2. FILMES
    idx_filmes = ["#EXTM3U"]
    for cat in sorted(filmes.keys(), key=str.lower):
        lista = sorted(filmes[cat], key=lambda x: x["nome"].lower())
        rel = f"ssiptv/filmes/{slug(cat, max_seg)}.m3u"
        gravar_m3u(OUT_DIR / rel, lista, cat)
        url = f"{base_url}/{rel}"
        manifest["filmes"][cat] = {"quantidade": len(lista), "url": url}
        idx_filmes += [f'#EXTINF:-1 group-title="filmes",{cat} ({len(lista)})', url]
        lista_geral += [f'#EXTINF:-1 group-title="Filmes",{cat} ({len(lista)})', url]
    (SSIPTV_DIR / "filmes/index.m3u").write_text("\n".join(idx_filmes) + "\n", encoding="utf-8")
    raiz_ssiptv += ['#EXTINF:-1 group-title="Catalogo",Filmes', f"{base_url}/ssiptv/filmes/index.m3u"]

    # 3. SERIES
    idx_series = ["#EXTM3U"]
    total_series_titulos = 0
    for cat in sorted(series.keys(), key=str.lower):
        cat_slug = slug(cat, max_seg)
        manifest["series"][cat] = {}
        idx_cat = ["#EXTM3U"]
        for serie in sorted(series[cat].keys(), key=str.lower):
            total_series_titulos += 1
            serie_slug = slug(serie, max_seg)
            manifest["series"][cat][serie] = {}
            idx_serie = ["#EXTM3U"]
            serie_json = {"serie": serie, "categoria": cat, "temporadas": {}}

            for temp in sorted(series[cat][serie].keys(), key=str.lower):
                lista = sorted(series[cat][serie][temp], key=lambda x: x["nome"].lower())
                temp_slug = slug(temp, 24).replace("temporada-", "t")
                rel = f"ssiptv/series/{cat_slug}/{serie_slug}/{temp_slug}.m3u"
                gravar_m3u(OUT_DIR / rel, lista, f"{serie} - {temp}")
                url = f"{base_url}/{rel}"
                manifest["series"][cat][serie][temp] = {"quantidade": len(lista), "url": url}
                serie_json["temporadas"][temp] = {"quantidade": len(lista), "url": url}
                idx_serie += [f'#EXTINF:-1 group-title="{serie}",{temp} ({len(lista)})', url]

            serie_dir = SSIPTV_DIR / "series" / cat_slug / serie_slug
            serie_dir.mkdir(parents=True, exist_ok=True)
            (serie_dir / "index.json").write_text(json.dumps(serie_json, ensure_ascii=False, indent=2), encoding="utf-8")
            (serie_dir / "index.m3u").write_text("\n".join(idx_serie) + "\n", encoding="utf-8")
            idx_cat += [f'#EXTINF:-1 group-title="{cat}",{serie}', f"{base_url}/ssiptv/series/{cat_slug}/{serie_slug}/index.m3u"]

        cat_dir = SSIPTV_DIR / "series" / cat_slug
        cat_dir.mkdir(parents=True, exist_ok=True)
        (cat_dir / "index.m3u").write_text("\n".join(idx_cat) + "\n", encoding="utf-8")
        idx_series += [f'#EXTINF:-1 group-title="series",{cat}', f"{base_url}/ssiptv/series/{cat_slug}/index.m3u"]
    (SSIPTV_DIR / "series/index.m3u").write_text("\n".join(idx_series) + "\n", encoding="utf-8")
    raiz_ssiptv += ['#EXTINF:-1 group-title="Catalogo",Series', f"{base_url}/ssiptv/series/index.m3u"]

    # 4. ADULTOS
    idx_adultos = ["#EXTM3U"]
    for cat in sorted(adultos.keys(), key=str.lower):
        lista = sorted(adultos[cat], key=lambda x: x["nome"].lower())
        rel = f"ssiptv/adultos/{slug(cat, max_seg)}.m3u"
        gravar_m3u(OUT_DIR / rel, lista, cat)
        url = f"{base_url}/{rel}"
        manifest["adultos"][cat] = {"quantidade": len(lista), "url": url}
        idx_adultos += [f'#EXTINF:-1 group-title="adultos",{cat} ({len(lista)})', url]
    (SSIPTV_DIR / "adultos/index.m3u").write_text("\n".join(idx_adultos) + "\n", encoding="utf-8")
    if incluir_adultos_raiz:
        raiz_ssiptv += ['#EXTINF:-1 group-title="Adultos",Adultos', f"{base_url}/ssiptv/adultos/index.m3u"]

    (SSIPTV_DIR / "raiz.m3u").write_text("\n".join(raiz_ssiptv) + "\n", encoding="utf-8")
    (SSIPTV_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT_DIR / "lista_geral.m3u").write_text("\n".join(lista_geral) + "\n", encoding="utf-8")

    snapshot = {
        "repositorio": f"{repo_owner}/{repo_nome}",
        "atualizado_em": agora_iso,
        "totais": {
            "itens_unicos": len(urls_vistas),
            "duplicatas_ignoradas": duplicatas,
            "categorias_streams": len(manifest["streams"]),
            "categorias_filmes": len(manifest["filmes"]),
            "categorias_series": len(manifest["series"]),
            "series_titulos": total_series_titulos,
            "categorias_adultos": len(manifest["adultos"]),
        },
        "urls": {
            "raiz_m3u": f"{base_url}/ssiptv/raiz.m3u",
            "manifest_json": f"{base_url}/ssiptv/manifest.json",
            "lista_geral_m3u": f"{base_url}/lista_geral.m3u",
            "snapshot_json": f"{base_url}/data/snapshot_catalogo.json",
            "saude_vod_json": f"{base_url}/data/saude_vod.json",
            "capas_cache_json": f"{base_url}/data/capas_cache.json",
            "colecoes_txt": f"{base_url}/colecoes.txt",
            "colecoes_json": f"{base_url}/data/colecoes.json",
            "atualizacoes_txt": f"{base_url}/atualizacoes.txt",
            "guia_txt": f"{base_url}/guia.txt",
        },
    }
    (DATA_DIR / "snapshot_catalogo.json").write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    saude_vod = {
        "atualizado_em": agora_iso,
        "total_filmes_categorias": len(manifest["filmes"]),
        "total_series_categorias": len(manifest["series"]),
        "total_series_titulos": total_series_titulos,
        "itens_vod_sem_sinopse": sem_sinopse_vod,
        "episodios_sem_temporada_avulsos": series_avulsas,
        "duplicatas_removidas": duplicatas,
    }
    (DATA_DIR / "saude_vod.json").write_text(json.dumps(saude_vod, ensure_ascii=False, indent=2), encoding="utf-8")
    (DATA_DIR / "capas_cache.json").write_text(json.dumps(capas_cache, ensure_ascii=False, indent=2), encoding="utf-8")

    arquivos_atuais = sorted(
        str(p.relative_to(OUT_DIR)).replace("\\", "/")
        for p in OUT_DIR.rglob("*")
        if p.is_file()
    )
    estado_prev_path = Path("cache/estado_arquivos.json")
    arquivos_anteriores = json.loads(estado_prev_path.read_text(encoding="utf-8")) if estado_prev_path.exists() else []
    set_atual, set_ant = set(arquivos_atuais), set(arquivos_anteriores)
    adicionados = sorted(set_atual - set_ant)
    removidos = sorted(set_ant - set_atual)
    mantidos = len(set_atual & set_ant)

    anterior = carregar_snapshot_anterior()
    prev_totais = anterior.get("totais", {})
    delta_itens = len(urls_vistas) - int(prev_totais.get("itens_unicos", len(urls_vistas)))

    atualizacoes_linhas = [
        f"[{agora_iso}] repositorio={repo_owner}/{repo_nome}",
        f"itens_unicos={len(urls_vistas)} (delta={delta_itens:+d})",
        f"streams={len(manifest['streams'])} | filmes={len(manifest['filmes'])} | series={total_series_titulos} | adultos={len(manifest['adultos'])}",
        f"vod_sem_sinopse={sem_sinopse_vod} | avulsos={series_avulsas} | duplicatas={duplicatas}",
        "",
        "ALTERACOES_COMPLETAS:",
        f"total_arquivos={len(arquivos_atuais)} | adicionados={len(adicionados)} | removidos={len(removidos)} | mantidos={mantidos}",
    ]
    for arq in adicionados[:200]:
        atualizacoes_linhas.append(f"+ {arq}")
    for arq in removidos[:200]:
        atualizacoes_linhas.append(f"- {arq}")
    (OUT_DIR / "atualizacoes.txt").write_text("\n".join(atualizacoes_linhas) + "\n", encoding="utf-8")

    guia_txt = "\n".join([
        f"CATALOGO: {repo_owner}/{repo_nome}",
        f"ATUALIZADO: {agora_iso}",
        "",
        f"RAIZ SS IPTV:    {base_url}/ssiptv/raiz.m3u",
        f"MANIFEST:        {base_url}/ssiptv/manifest.json",
        f"LISTA GERAL:     {base_url}/lista_geral.m3u",
        f"SNAPSHOT:        {base_url}/data/snapshot_catalogo.json",
        f"SAUDE VOD:       {base_url}/data/saude_vod.json",
        f"CAPAS CACHE:     {base_url}/data/capas_cache.json",
        f"COLECOES (TSV):  {base_url}/colecoes.txt",
        f"COLECOES (JSON): {base_url}/data/colecoes.json",
        f"ATUALIZACOES:    {base_url}/atualizacoes.txt",
    ]) + "\n"
    (OUT_DIR / "guia.txt").write_text(guia_txt, encoding="utf-8")

    (OUT_DIR / ".nojekyll").write_text("", encoding="utf-8")
    index_html = f"""<!doctype html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{repo_owner}/{repo_nome}</title>
</head>
<body>
  <h1>{repo_owner}/{repo_nome}</h1>
  <p>Atualizado: {agora_iso}</p>
  <ul>
    <li><a href="ssiptv/raiz.m3u">SS IPTV raiz.m3u</a></li>
    <li><a href="ssiptv/manifest.json">SS IPTV manifest.json</a></li>
    <li><a href="lista_geral.m3u">lista_geral.m3u</a></li>
    <li><a href="colecoes.txt">colecoes.txt</a></li>
    <li><a href="atualizacoes.txt">atualizacoes.txt</a></li>
    <li><a href="guia.txt">guia.txt</a></li>
    <li><a href="data/snapshot_catalogo.json">snapshot_catalogo.json</a></li>
    <li><a href="data/saude_vod.json">saude_vod.json</a></li>
    <li><a href="data/capas_cache.json">capas_cache.json</a></li>
    <li><a href="data/colecoes.json">colecoes.json</a></li>
  </ul>
</body>
</html>
"""
    (OUT_DIR / "index.html").write_text(index_html, encoding="utf-8")

    Path("cache").mkdir(parents=True, exist_ok=True)
    Path("cache/snapshot_anterior.json").write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    estado_prev_path.write_text(json.dumps(arquivos_atuais, ensure_ascii=False), encoding="utf-8")
    print(f"OK: {len(urls_vistas)} itens únicos em {base_url}")


if __name__ == "__main__":
    main()
