import json
from pathlib import Path

OUT_DIR = Path("dist-pages")


def main() -> None:
    obrigatorios = [
        OUT_DIR / "index.html",
        OUT_DIR / ".nojekyll",
        OUT_DIR / "ssiptv/raiz.m3u",
        OUT_DIR / "ssiptv/manifest.json",
        OUT_DIR / "lista_geral.m3u",
        OUT_DIR / "data/snapshot_catalogo.json",
        OUT_DIR / "data/saude_vod.json",
        OUT_DIR / "data/capas_cache.json",
        OUT_DIR / "data/colecoes.json",
        OUT_DIR / "colecoes.txt",
        OUT_DIR / "atualizacoes.txt",
        OUT_DIR / "guia.txt",
    ]
    for arq in obrigatorios:
        if arq.name == ".nojekyll":
            if not arq.exists():
                raise SystemExit("Falha: .nojekyll ausente.")
            continue
        if not arq.exists() or arq.stat().st_size == 0:
            raise SystemExit(f"Falha: ficheiro obrigatório ausente ou vazio: {arq}")

    if not (OUT_DIR / "ssiptv/raiz.m3u").read_text(encoding="utf-8").startswith("#EXTM3U"):
        raise SystemExit("Falha: raiz.m3u sem cabeçalho #EXTM3U.")

    manifest = json.loads((OUT_DIR / "ssiptv/manifest.json").read_text(encoding="utf-8"))
    for macro in ("streams", "filmes", "series", "adultos"):
        if macro not in manifest:
            raise SystemExit(f"Falha: macro {macro} ausente no manifest.json.")

    total_bytes = sum(p.stat().st_size for p in OUT_DIR.rglob("*") if p.is_file())
    print(f"OK: catálogo validado ({total_bytes / (1024 * 1024):.1f} MB).")


if __name__ == "__main__":
    main()
