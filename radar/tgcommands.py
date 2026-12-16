"""Comandos privados del bot de Telegram (solo responden al chat vinculado del dueño).

Responden con lo que ya está en la BD: el último resumen que dejó la exportación (meta 'tg_snapshot')
y los productos vistos en los últimos días. Nada sale del bot hacia terceros.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .matcher import group_products, norm
from .storage import Storage

STORE_NAMES = {"lider": "Lider", "jumbo": "Jumbo", "santaisabel": "Santa Isabel", "acuenta": "Acuenta",
               "unimarc": "Unimarc", "alvi": "Alvi", "tottus": "Tottus", "super9": "Super9"}
ALIASES = {"santa isabel": "santaisabel", "santa": "santaisabel", "si": "santaisabel", "el 9": "super9",
           "super 9": "super9", "a cuenta": "acuenta"}

COMMANDS = [
    ("buscar", "Compara un producto en todas las cadenas: /buscar coca cola 3 l"),
    ("ofertas", "Las mejores ofertas de este momento"),
    ("errores", "Errores de precio vigentes"),
    ("barato", "Lo más conveniente de una cadena: /barato lider"),
    ("vigilando", "Ofertas agotadas que vigilo por si vuelve el stock"),
    ("estado", "Cómo está el radar (cadenas, última vuelta)"),
    ("silencio", "Pausa los avisos: /silencio 8 (horas)"),
    ("activar", "Reanuda los avisos"),
    ("ayuda", "Lista de comandos"),
]


def fmt(n) -> str:
    return "$" + f"{round(n or 0):,}".replace(",", ".")


def esc(s) -> str:
    return str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def sn(s: str) -> str:
    return STORE_NAMES.get(s, s)


def link(url: str, text: str) -> str:
    return f'<a href="{esc(url)}">{esc(text)}</a>' if url else esc(text)


def resolve_store(q: str) -> str | None:
    q = norm(q)
    if not q:
        return None
    if q in ALIASES:
        return ALIASES[q]
    for k, v in STORE_NAMES.items():
        if q in (k, norm(v)) or norm(v).startswith(q) or k.startswith(q.replace(" ", "")):
            return k
    return None


def handle(st: Storage, text: str) -> str | None:
    """Devuelve la respuesta (HTML) para un comando del dueño, o None si no es un comando."""
    if not text.startswith("/"):
        return None
    cmd, _, arg = text[1:].partition(" ")
    cmd = cmd.split("@")[0].lower()
    arg = arg.strip()
    fn = {"buscar": cmd_buscar, "b": cmd_buscar, "ofertas": cmd_ofertas, "errores": cmd_errores,
          "barato": cmd_barato, "vigilando": cmd_vigilando, "estado": cmd_estado, "silencio": cmd_silencio,
          "activar": cmd_activar, "ayuda": cmd_ayuda, "help": cmd_ayuda}.get(cmd)
    if not fn:
        return "No conozco ese comando. Escribe /ayuda."
    return fn(st, arg)


def cmd_ayuda(st: Storage, arg: str = "") -> str:
    lines = ["🛒 <b>Radar de precios</b> — comandos:"]
    lines += [f"/{c} — {esc(d)}" for c, d in COMMANDS]
    lines.append("\nTambién puedes escribir el nombre de un producto sin comando y lo busco.")
    return "\n".join(lines)


def _snapshot(st: Storage) -> dict:
    return st.get_meta("tg_snapshot", {}) or {}


def _age(snap: dict) -> str:
    try:
        t = datetime.fromisoformat(snap["generated"])
        m = int((datetime.now(timezone.utc) - t).total_seconds() // 60)
        return f"hace {m} min" if m < 120 else f"hace {m // 60} h"
    except (KeyError, ValueError, TypeError):
        return "sin datos aún"


def cmd_ofertas(st: Storage, arg: str = "") -> str:
    snap = _snapshot(st)
    items = snap.get("top") or []
    if not items:
        return "Aún no tengo ofertas calculadas. Vuelve a preguntar en unos minutos."
    out = [f"🔥 <b>Mejores ofertas</b> ({_age(snap)})"]
    for i, x in enumerate(items[:10], 1):
        out.append(f"{i}. {x['tag']} {link(x['url'], x['name'][:70])}\n    <b>{fmt(x['price'])}</b> en {sn(x['store'])}"
                   f" · {esc(x['why'])}")
    out.append("\n<i>Revisa en la tienda antes de comprar: los errores se corrigen rápido.</i>")
    return "\n".join(out)


def cmd_errores(st: Storage, arg: str = "") -> str:
    rows = st.db.execute(
        "SELECT e.rule, e.price, e.reference, e.detected, p.name, p.store, p.url, p.in_stock FROM errors e "
        "JOIN products p ON p.key = e.product_key WHERE e.ended IS NULL ORDER BY e.id DESC LIMIT 10").fetchall()
    if not rows:
        return "✅ No hay errores de precio vigentes en este momento."
    icon = {"error": "💥", "godzilla": "🦖", "pack": "📦"}
    out = ["💥 <b>Errores de precio vigentes</b>"]
    for r in rows:
        out.append(f"{icon.get(r['rule'], '•')} {link(r['url'], r['name'][:70])}\n    <b>{fmt(r['price'])}</b> en "
                   f"{sn(r['store'])} (referencia {fmt(r['reference'])}){'' if r['in_stock'] else ' · agotado'}")
    return "\n".join(out)


def cmd_barato(st: Storage, arg: str = "") -> str:
    snap = _snapshot(st)
    cheap = snap.get("cheap") or {}
    s = resolve_store(arg)
    if not s:
        return "¿En qué cadena? Ej: /barato lider\nCadenas: " + ", ".join(sn(k) for k in cheap) if cheap else \
            "Aún no tengo datos. Vuelve a preguntar en unos minutos."
    items = cheap.get(s) or []
    if not items:
        return f"No encontré productos donde {sn(s)} sea la más barata (o aún no tengo datos)."
    out = [f"🏪 <b>Donde {sn(s)} gana</b> ({_age(snap)}) — mismo producto, con stock:"]
    for x in items[:10]:
        out.append(f"• {link(x['url'], x['name'][:65])}\n    <b>{fmt(x['price'])}</b> · ahorras {fmt(x['save'])}"
                   f" ({x['pct']}%) vs {sn(x['vs'])}")
    return "\n".join(out)


def cmd_vigilando(st: Storage, arg: str = "") -> str:
    w = st.get_meta("watch", {}) or {}
    if not w:
        return "No estoy vigilando nada por ahora."
    rows = sorted(w.items(), key=lambda kv: kv[1].get("since", ""), reverse=True)[:12]
    out = [f"👀 <b>Vigilando {len(w)} ofertas agotadas</b> (te aviso si vuelve el stock al mismo precio):"]
    for k, v in rows:
        out.append(f"• {link(v.get('url', ''), (v.get('name') or k)[:65])} — {fmt(v.get('price'))} en "
                   f"{sn(v.get('store', ''))}")
    return "\n".join(out)


def cmd_estado(st: Storage, arg: str = "") -> str:
    since = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
    counts = st.db.execute("SELECT store, COUNT(*) n, SUM(in_stock) s FROM products WHERE last_seen >= ? "
                           "GROUP BY store ORDER BY n DESC", (since,)).fetchall()
    out = ["🩺 <b>Estado del radar</b>"]
    for r in counts:
        b = st.get_meta(f"block:{r['store']}")
        out.append(f"{'⏸️' if b else '✅'} {sn(r['store'])}: {r['n']:,} productos ({r['s'] or 0:,} con stock)"
                   .replace(",", "."))
    run = st.db.execute("SELECT started, requests, changes FROM runs ORDER BY id DESC LIMIT 1").fetchone()
    if run:
        out.append(f"\nÚltima vuelta: {run['started'][11:16]} UTC · {run['requests'] or 0} consultas · "
                   f"{run['changes'] or 0} cambios de precio")
    snap = _snapshot(st)
    if snap:
        out.append(f"Ofertas calculadas {_age(snap)}.")
    mute = st.get_meta("tg_mute_until")
    if mute and mute > datetime.now(timezone.utc).isoformat():
        out.append(f"🔕 Avisos en pausa hasta las {mute[11:16]} UTC (/activar para reanudar).")
    return "\n".join(out)


def cmd_silencio(st: Storage, arg: str = "") -> str:
    try:
        h = max(1, min(72, int(arg or 8)))
    except ValueError:
        return "Uso: /silencio 8 (horas, de 1 a 72)."
    until = (datetime.now(timezone.utc) + timedelta(hours=h)).isoformat()
    st.set_meta("tg_mute_until", until)
    return f"🔕 Avisos en pausa por {h} h. Lo que aparezca queda guardado y te llega al terminar (o con /activar)."


def cmd_activar(st: Storage, arg: str = "") -> str:
    st.set_meta("tg_mute_until", None)
    return "🔔 Avisos activados."


def cmd_buscar(st: Storage, arg: str = "") -> str:
    words = [w for w in norm(arg).split() if len(w) >= 2]
    if not words:
        return "¿Qué busco? Ej: /buscar leche colun 1 l"
    since = (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
    cand = []
    for r in st.db.execute("SELECT key, store, name, brand, ean, alt_eans, net_content, marketplace, price, url, "
                           "in_stock FROM products WHERE last_seen >= ? AND in_stock = 1 AND marketplace = 0",
                           (since,)):
        n = " " + norm(f"{r['name']} {r['brand'] or ''}") + " "
        if all((" " + w) in n for w in words):
            cand.append(dict(r))
    if not cand:
        return f"No encontré «{esc(arg)}» con stock. Prueba con menos palabras."
    cand = cand[:400]
    groups, _ = group_products(cand)
    by_g: dict[str, list[dict]] = {}
    for x in cand:
        by_g.setdefault(groups.get(x["key"], x["key"]), []).append(x)
    entries = []
    for lst in by_g.values():
        best: dict[str, dict] = {}
        for x in lst:
            if x["store"] not in best or x["price"] < best[x["store"]]["price"]:
                best[x["store"]] = x
        ms = sorted(best.values(), key=lambda x: x["price"])
        entries.append(ms)
    # primero los comparados en más cadenas; luego el más barato
    entries.sort(key=lambda ms: (-len(ms), ms[0]["price"]))
    out = [f"🔎 <b>{esc(arg)}</b> — {len(cand)} resultado(s) con stock"]
    for ms in entries[:8]:
        head = ms[0]
        if len(ms) > 1:
            prices = " · ".join(f"{'🏆 ' if i == 0 else ''}{sn(x['store'])} {fmt(x['price'])}" for i, x in enumerate(ms))
            out.append(f"\n{link(head['url'], head['name'][:70])}\n{prices}\n<i>ahorras {fmt(ms[-1]['price'] - head['price'])}"
                       f" comprando en {sn(head['store'])}</i>")
        else:
            out.append(f"\n{link(head['url'], head['name'][:70])}\n{sn(head['store'])} {fmt(head['price'])}")
    if len(entries) > 8:
        out.append(f"\n…y {len(entries) - 8} más. Agrega palabras (marca, tamaño) para afinar.")
    return "\n".join(out)
