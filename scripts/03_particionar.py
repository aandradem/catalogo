import json
import re
import shutil
from collections import defaultdict
from pathlib import Path

TMP_DIR = Path(".tmp")
OUT_DIR = Path("dist-pages")


def slug(texto: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "_", (texto or "geral").strip().lower())
    return s.strip("_") or "geral"


def main() -> None:
    cfg = json.loads(Path("config/config.json").read_text(encoding="utf-8"))
    base_url = cfg["base_url_pages"].rstrip("/")
    limite = int(cfg.get("particionamento", {}).get("limite_por_categoria", 500))
    inc_desc = bool(cfg.get("sinopse", {}).get("incluir_description", False))

    itens = json.loads((TMP_DIR / "normalizado.json").read_text(encoding="utf-8"))

    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    part_dir = OUT_DIR / "particoes"
    part_dir.mkdir(parents=True, exist_ok=True)

    buckets = defaultdict(list)
    for item in itens:
        chave = f"{slug(item['grupo'])}_{slug(item['letra'])}"
        if len(buckets[chave]) < limite:
            buckets[chave].append(item)

    raiz_linhas = ["#EXTM3U"]
    entradas_manifest = []

    for chave in sorted(buckets.keys()):
        lista = buckets[chave]
        rel = f"particoes/{chave}.m3u"
        linhas = ["#EXTM3U"]
        for it in lista:
            nome = it["nome"]
            if it["sinopse"]:
                nome = f"{nome} — {it['sinopse']}"
            linhas.append(f'#EXTINF:-1 tvg-logo="{it["logo"]}" group-title="{it["grupo"]}",{nome}')
            if inc_desc and it["sinopse"]:
                linhas.append(f'#EXTVLCOPT:program-title={it["nome"]}')
            linhas.append(it["url"])

        (OUT_DIR / rel).write_text("\n".join(linhas) + "\n", encoding="utf-8")
        url_abs = f"{base_url}/{rel}"
        raiz_linhas.append(f'#EXTINF:-1 group-title="Catalogo",{chave} ({len(lista)})')
        raiz_linhas.append(url_abs)
        entradas_manifest.append({
            "particao": chave,
            "quantidade": len(lista),
            "url": url_abs,
        })

    (OUT_DIR / "raiz.m3u").write_text("\n".join(raiz_linhas) + "\n", encoding="utf-8")
    manifest = {
        "catalogo": cfg["catalogo_nome"],
        "total_itens": len(itens),
        "total_particoes": len(entradas_manifest),
        "particoes": entradas_manifest,
    }
    (OUT_DIR / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Geradas {len(entradas_manifest)} partições em dist-pages/.")


if __name__ == "__main__":
    main()