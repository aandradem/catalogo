import json
import re
import shutil
import unicodedata
from collections import defaultdict
from pathlib import Path

TMP_DIR = Path(".tmp")
OUT_DIR = Path("dist-pages")


def chave_ordenacao(nome: str) -> str:
    txt = unicodedata.normalize("NFKD", nome or "")
    txt = "".join(c for c in txt if not unicodedata.combining(c)).lower()
    txt = re.sub(r"\b(4k|uhd|fhd|hd|sd|dub|dublado|leg|legendado)\b", "", txt)
    return re.sub(r"\s+", " ", txt).strip()


def escrever_m3u(caminho: Path, lista: list[dict], inc_desc: bool) -> None:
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
    min_itens_letra = int(part_cfg.get("min_itens_letra", 3))
    inc_desc = bool(cfg.get("sinopse", {}).get("incluir_description", False))

    itens = json.loads((TMP_DIR / "normalizado.json").read_text(encoding="utf-8"))

    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    arvore = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for item in itens:
        macro = item.get("macro", "streams")
        dept = item.get("departamento", "geral")
        letra = item.get("letra", "0-9")
        if len(arvore[macro][dept][letra]) < limite:
            arvore[macro][dept][letra].append(item)

    raiz_linhas = ["#EXTM3U"]
    manifest_macros = {}
    total_particoes = 0

    for macro in ("streams", "series", "filmes"):
        macro_dir = OUT_DIR / macro
        macro_dir.mkdir(parents=True, exist_ok=True)
        macro_index = ["#EXTM3U"]
        departamentos_manifest = []

        for dept in sorted(arvore[macro].keys()):
            dept_dir = macro_dir / dept
            dept_dir.mkdir(parents=True, exist_ok=True)
            dept_index = ["#EXTM3U"]
            letras_manifest = []

            letras_map = arvore[macro][dept]
            outros_itens = []
            letras_principais = {}

            for letra, lista in letras_map.items():
                if len(lista) < min_itens_letra and letra != "0-9":
                    outros_itens.extend(lista)
                else:
                    letras_principais[letra] = lista

            if outros_itens:
                letras_principais["outros"] = outros_itens[:limite]

            for letra in sorted(letras_principais.keys()):
                lista = sorted(letras_principais[letra], key=lambda x: chave_ordenacao(x.get("nome", "")))
                rel = f"{macro}/{dept}/{letra}.m3u"
                escrever_m3u(OUT_DIR / rel, lista, inc_desc)

                url_abs = f"{base_url}/{rel}"
                dept_index.append(f'#EXTINF:-1 group-title="{dept}",{letra.upper()} ({len(lista)})')
                dept_index.append(url_abs)
                letras_manifest.append({"letra": letra, "quantidade": len(lista), "url": url_abs})
                total_particoes += 1

            dept_index_rel = f"{macro}/{dept}/index.m3u"
            (OUT_DIR / dept_index_rel).write_text("\n".join(dept_index) + "\n", encoding="utf-8")
            dept_url = f"{base_url}/{dept_index_rel}"
            macro_index.append(f'#EXTINF:-1 group-title="{macro}",{dept}')
            macro_index.append(dept_url)
            departamentos_manifest.append({
                "departamento": dept,
                "url": dept_url,
                "letras": letras_manifest,
            })

        macro_index_rel = f"{macro}/index.m3u"
        (OUT_DIR / macro_index_rel).write_text("\n".join(macro_index) + "\n", encoding="utf-8")
        macro_url = f"{base_url}/{macro_index_rel}"
        raiz_linhas.append(f'#EXTINF:-1 group-title="Catalogo",{macro.upper()}')
        raiz_linhas.append(macro_url)
        manifest_macros[macro] = macro_url

    (OUT_DIR / "raiz.m3u").write_text("\n".join(raiz_linhas) + "\n", encoding="utf-8")
    manifest = {
        "catalogo": catalogo_nome,
        "total_itens": len(itens),
        "total_particoes": total_particoes,
        "macros": manifest_macros,
    }
    (OUT_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Geradas {total_particoes} partições em streams/series/filmes.")


if __name__ == "__main__":
    main()
