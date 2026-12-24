import json
from pathlib import Path

OUT_DIR = Path("dist-pages")


def main() -> None:
    raiz = OUT_DIR / "raiz.m3u"
    manifest_p = OUT_DIR / "manifest.json"
    if not raiz.exists() or not manifest_p.exists():
        raise SystemExit("Falha: raiz.m3u ou manifest.json ausente.")

    if not raiz.read_text(encoding="utf-8").startswith("#EXTM3U"):
        raise SystemExit("Falha: raiz.m3u sem cabeçalho #EXTM3U.")

    manifest = json.loads(manifest_p.read_text(encoding="utf-8"))
    if manifest.get("total_particoes", 0) <= 0:
        raise SystemExit("Falha: nenhuma partição gerada.")

    macros = manifest.get("macros") or {}
    for macro in ("streams", "filmes", "series", "adultos"):
        index_arq = OUT_DIR / macro / "index.m3u"
        if macro not in macros or not index_arq.exists() or index_arq.stat().st_size == 0:
            raise SystemExit(f"Falha: índice ausente ou vazio para {macro}.")

    total_bytes = sum(p.stat().st_size for p in OUT_DIR.rglob("*") if p.is_file())
    print(f"OK: {manifest['total_particoes']} partições validadas ({total_bytes / (1024 * 1024):.1f} MB).")


if __name__ == "__main__":
    main()
