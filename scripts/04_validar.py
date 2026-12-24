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

    for p in manifest["particoes"]:
        arq = OUT_DIR / "particoes" / f"{p['particao']}.m3u"
        if not arq.exists() or arq.stat().st_size == 0:
            raise SystemExit(f"Falha: partição vazia ou ausente: {arq}")

    print(f"OK: {manifest['total_particoes']} partições validadas.")


if __name__ == "__main__":
    main()