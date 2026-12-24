import json
import os
import re
from pathlib import Path
import requests

TMP_DIR = Path(".tmp")
TMP_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "User-Agent": os.getenv("M3U_USER_AGENT", "VLC/3.0.20 LibVLC/3.0.20").strip(),
}
REFERER = os.getenv("M3U_REFERER", "").strip()
if REFERER:
    HEADERS["Referer"] = REFERER

TIMEOUT = int(os.getenv("HTTP_TIMEOUT", "15"))
RETRIES = int(os.getenv("MAX_RETRIES", "1"))


def _split_urls(raw: str) -> list[str]:
    if not raw:
        return []
    return [u.strip() for u in re.split(r"[\s,]+", raw) if u.strip()]


def baixar_m3u(url: str) -> str:
    ultimo_erro = None
    for _ in range(RETRIES + 1):
        try:
            r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
            r.raise_for_status()
            return r.text
        except Exception as exc:
            ultimo_erro = exc
    raise RuntimeError(f"Falha ao baixar {url}: {ultimo_erro}")


def parse_m3u(conteudo: str, origem: str) -> list[dict]:
    itens = []
    atual = None
    for linha in conteudo.splitlines():
        linha = linha.strip()
        if not linha:
            continue
        if linha.startswith("#EXTINF:"):
            grupo_m = re.search(r'group-title="([^"]*)"', linha)
            logo_m = re.search(r'tvg-logo="([^"]*)"', linha)
            nome = linha.split(",", 1)[-1].strip() if "," in linha else "Sem Nome"
            grupo = (grupo_m.group(1) if grupo_m else "Geral").strip() or "Geral"
            g_low = grupo.lower()
            tipo = "live"
            if any(k in g_low for k in ("filme", "movie", "vod", "cinema")):
                tipo = "movie"
            elif any(k in g_low for k in ("serie", "série", "novela", "temporada", "tv")):
                tipo = "series"
            atual = {
                "nome": nome,
                "grupo": grupo,
                "logo": logo_m.group(1).strip() if logo_m else "",
                "tipo": tipo,
                "origem": origem,
                "url": "",
            }
        elif not linha.startswith("#") and atual is not None:
            atual["url"] = linha
            itens.append(atual)
            atual = None
    return itens


def main() -> None:
    urls = (
        _split_urls(os.getenv("M3U_FONTE_URL", ""))
        + _split_urls(os.getenv("M3U_RESERVA_URL", ""))
        + _split_urls(os.getenv("NOVAS_LISTAS", ""))
    )
    if not urls:
        raise SystemExit("Nenhuma URL configurada em M3U_FONTE_URL, M3U_RESERVA_URL ou NOVAS_LISTAS.")

    todos_itens = []
    fontes_ok = 0
    for idx, url in enumerate(urls, start=1):
        try:
            conteudo = baixar_m3u(url)
            parsed = parse_m3u(conteudo, f"fonte_{idx}")
            todos_itens.extend(parsed)
            fontes_ok += 1
            print(f"[OK] Fonte {idx}: {len(parsed)} itens.")
        except Exception as exc:
            print(f"[AVISO] Fonte {idx} falhou: {exc}")

    if fontes_ok == 0:
        raise SystemExit("Todas as fontes falharam na coleta.")

    (TMP_DIR / "coletado.json").write_text(
        json.dumps(todos_itens, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"Total coletado: {len(todos_itens)} itens ({fontes_ok} fontes).")


if __name__ == "__main__":
    main()
    