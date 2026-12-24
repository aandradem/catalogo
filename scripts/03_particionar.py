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
    cfg_path = Path("config/config.json")
    cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}

    catalogo_nome = (
        cfg.get("catalogo_nome")
        or cfg.get("fonte_nome")
        or "catalogo"
    )
    base_url = (
        cfg.get("base_url_pages")
        or "https://aandradem.github.io/catalogo"
    ).rstrip("/")

    part_cfg = cfg.get("particionamento", {})
    sin_cfg = cfg.get("sinopse", {})
    limite = int(part_cfg.get("limite_por_categoria", 500))
    inc_desc = bool(sin_cfg.get("incluir_description", False))

    normalizado_path = TMP_DIR / "normalizado.json"
    if not normalizado_path.exists():
        raise SystemExit("Falha: .tmp/normalizado.json não encontrado.")

    itens = json.loads(normalizado_path.read_text(encoding="utf-8"))

    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    part_dir = OUT_DIR / "particoes"
    part_dir.mkdir(parents=True, exist_ok=True)

    buckets = defaultdict(list)
    for item in itens:
        chave = f"{slug(item.get('grupo', 'geral'))}_{slug(item.get('letra', '0-9'))}"
        if len(buckets[chave]) < limite:
            buckets[chave].append(item)

    raiz_linhas = ["#EXTM3U"]
    entradas_manifest = []

    for chave in sorted(buckets.keys()):
        lista = buckets[chave]
        rel = f"particoes/{chave}.m3u"
        linhas = ["#EXTM3U"]
        for it in lista:
            nome = it.get("nome", "Sem Nome")
            sinopse = (it.get("sinopse") or "").strip()
            if sinopse:
                nome = f"{nome} — {sinopse}"
            logo = it.get("logo", "")
            grupo = it.get("grupo", "Geral")
            linhas.append(f'#EXTINF:-1 tvg-logo="{logo}" group-title="{grupo}",{nome}')
            if inc_desc and sinopse:
                linhas.append(f'#EXTVLCOPT:program-title={it.get("nome", "Sem Nome")}')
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
        "catalogo": catalogo_nome,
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
