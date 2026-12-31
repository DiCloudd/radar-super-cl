"""Exporta los datos que consume la app web (GitHub Pages).

- data.json: liviano (productos "core": errores, gangas, ofertas, bajadas, comparables) + historial + salud.
- products.json: catálogo completo con id de grupo (para el buscador con comparación).

Comparación: matcher (EAN primero; nombre+marca+contenido exacto después). Grupos cuyo más caro
cuesta >2,5× el más barato se ocultan. Si el grupo se armó por nombre el límite es 1,8×, salvo que
los nombres digan exactamente lo mismo: ahí la diferencia es una oferta real y se acepta hasta 4×.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .analysis import Finding, analyze
from .matcher import _codes, group_products, price_outliers
from .models import now_iso
from .storage import Storage
from .units import parse_content, unit_price

CORE_MAX = 3000
HIST_POINTS = 60
STORE_NAMES = {"lider": "Lider", "jumbo": "Jumbo", "santaisabel": "Santa Isabel", "acuenta": "Acuenta",
               "unimarc": "Unimarc", "alvi": "Alvi", "tottus": "Tottus",
               "super9": "Super9"}
STORE_NOTES = {
    "unimarc": "Bloquea las IPs de GitHub (Akamai). Se integra con el nodo opcional en Chile.",
    "alvi": "Mayorista SMU. Bloquea las IPs de GitHub (Akamai). Se integra con el nodo opcional en Chile.",
    "super9": "Solo publica el nombre del producto (sin marca ni código): se compara por nombre.",
    "tottus": "Integración lista; se activa cuando Tottus habilite la llave de socio en su Cloudflare.",
}


def _unit(r) -> tuple[float | None, str | None]:
    if r["unit_price"] and r["unit"]:
        return r["unit_price"], r["unit"]
    up = unit_price(r["price"], parse_content(r["net_content"] or r["name"]))
    return up if up else (None, None)


def small_img(url: str | None) -> str:
    """Miniatura de ~200 px (las de Lider llegan a 2000 px: pesadas para datos móviles)."""
    if not url:
        return ""
    if "walmartimages.cl/" in url and "odnWidth" not in url:
        return url + ("&" if "?" in url else "?") + "odnHeight=200&odnWidth=200&odnBg=FFFFFF"
    if "images.lider.cl/wmtcl" in url and "scale=" not in url:
        return url.replace("&sink", "&scale=size[200x200]&sink")
    return url


def _compact(r, gid: str | None) -> dict:
    up, un = _unit(r)
    d = {
        "k": r["key"], "s": r["store"], "n": r["name"], "b": r["brand"] or "", "e": r["ean"] or "",
        "p": r["price"], "l": r["list_price"], "c": r["card_price"], "u": round(up) if up else None, "un": un,
        "st": int(r["in_stock"] or 0), "img": small_img(r["image"]), "url": r["url"], "cat": r["category"] or "",
        "f": r["first_seen"][:10], "mk": int(r["marketplace"] or 0), "g": gid,
        "w": (r["net_content"] or "")[1:] if (r["net_content"] or "").startswith("≈") else None,
    }
    if r["promos"]:
        try:
            d["pr"] = [x.get("text") for x in json.loads(r["promos"]) if x.get("text")][:3]
        except json.JSONDecodeError:
            pass
    return {k: v for k, v in d.items() if v not in (None, "", [], 0) or k in ("st", "p")}


def _history(st: Storage, since: str) -> dict[str, list[tuple[str, float]]]:
    h: dict[str, list[tuple[str, float]]] = defaultdict(list)
    # precios de vendedores externos (marketplace) no sirven de referencia: se excluyen
    base = {r["k"][9:]: json.loads(r["v"]) for r in st.db.execute("SELECT k, v FROM meta WHERE k LIKE 'baseline:%'")}
    for row in st.db.execute("SELECT product_key, ts, price FROM prices WHERE ts >= ? "
                             "AND COALESCE(marketplace, 0) = 0 ORDER BY id", (since,)):
        b = base.get(row["product_key"].split(":", 1)[0])
        if b and row["ts"] < b:
            continue   # precio de otro local (antes del cambio de tienda): no es comparable
        h[row["product_key"]].append((row["ts"], row["price"]))
    return h


def _confirmed_by_others(x: dict, groups: dict, members: dict) -> bool:
    """El precio nuevo es coherente con el mismo producto en otra cadena (±50%)."""
    others = [o["price"] for o in members.get(groups.get(x["key"]), []) if o["store"] != x["store"]]
    return any(0.5 * o <= x["price"] <= 1.5 * o for o in others)


def _tg_status(st: Storage) -> dict:
    from .notifier import Telegram
    s = Telegram(st).status()
    return {"enabled": s["enabled"], "linked": s["linked"], "code": s["code"]}


IMPERDIBLE_CROSS = 0.60   # Godzilla/ganga solo avisa si queda <= 60% del más barato en OTRAS cadenas
IMPERDIBLE_GANGA = 45     # ganga con >= 45% menos que la mediana de otras cadenas
GANGA_ALERTS_DAY = 10     # máximo de gangas por Telegram cada 24 h (las mejores primero)
GANGA_REPEAT_DAYS = 14    # la misma ganga no se repite antes de esto, salvo que baje otro 10%


def imperdibles(findings, by_key, groups, members) -> set[str]:
    """Qué hallazgos merecen Telegram. Errores y packs: siempre (reglas ya estrictas).
    Godzilla: solo si además es MUY barato frente al mismo producto en las otras cadenas (una
    rebaja que todas las cadenas tienen, o un "precio normal" inflado, no es imperdible)."""
    out = set()
    for f in findings:
        if f.kind in ("error", "pack"):
            out.add(f.key)
        elif f.kind == "godzilla" or (f.kind == "ganga" and f.pct >= IMPERDIBLE_GANGA):
            x = by_key[f.key]
            others = [o["price"] for o in members.get(groups.get(f.key), []) if o["store"] != x["store"]
                      and not o["marketplace"] and o["in_stock"]]
            if others and f.price <= IMPERDIBLE_CROSS * min(others):
                out.add(f.key)
    return out


def queue_gangas(st: Storage, findings, by_key: dict, imper: set[str], now: datetime | None = None) -> int:
    """Encola por Telegram las gangas imperdibles, de a poco: tope diario y sin repetir."""
    now = now or datetime.now(timezone.utc)
    day = (now - timedelta(hours=24)).isoformat()
    room = GANGA_ALERTS_DAY - st.db.execute(
        "SELECT COUNT(*) FROM alerts WHERE kind='ganga' AND ts >= ?", (day,)).fetchone()[0]
    since = (now - timedelta(days=GANGA_REPEAT_DAYS)).isoformat()
    last = {r["product_key"]: json.loads(r["payload"])["price"] for r in st.db.execute(
        "SELECT product_key, payload FROM alerts WHERE kind='ganga' AND ts >= ? ORDER BY id", (since,))}
    n = 0
    for f in sorted((f for f in findings if f.kind == "ganga" and f.key in imper), key=lambda f: -f.pct):
        if n >= room:
            break
        if f.key in last and f.price > 0.9 * last[f.key]:
            continue
        p = by_key[f.key]
        st.db.execute("INSERT INTO alerts(ts, product_key, kind, payload, sent) VALUES(?,?,?,?,0)",
                      (now.isoformat(), f.key, "ganga",
                       json.dumps({"name": p["name"], "store": p["store"], "url": p["url"], "price": f.price,
                                   "why": f.basis, "image": p.get("image")}, ensure_ascii=False)))
        print(f"AUDIT-GANGA {p['store']} {p['name'][:60]} ${round(f.price)} · {f.basis}")
        n += 1
    st.commit()
    return n


def tg_snapshot(findings, imper: set[str], by_key: dict, members: dict) -> dict:
    """Resumen chico para los comandos /ofertas y /barato del bot (se guarda en la BD cifrada)."""
    tags = {"error": "💥", "pack": "📦", "godzilla": "🦖", "ganga": "🔥"}
    rank = {"error": 0, "pack": 1, "godzilla": 2, "ganga": 3}

    def ok(x):
        return x and x["in_stock"] and not x["marketplace"]
    fs = [f for f in findings if ok(by_key.get(f.key))
          and (f.key in imper or (f.kind == "ganga" and f.pct >= 30))]
    fs.sort(key=lambda f: (f.key not in imper, rank.get(f.kind, 9), -f.pct))
    top, seen = [], set()
    for f in fs:
        x = by_key[f.key]
        if f.key in seen:
            continue
        seen.add(f.key)
        top.append({"tag": tags.get(f.kind, "•") + ("⭐" if f.key in imper else ""), "name": x["name"],
                    "store": x["store"], "price": f.price, "url": x["url"], "why": f.basis})
        if len(top) >= 15:
            break
    cheap: dict[str, list[dict]] = defaultdict(list)
    for lst in members.values():
        best: dict[str, dict] = {}
        for x in lst:
            if ok(x) and (x["store"] not in best or x["price"] < best[x["store"]]["price"]):
                best[x["store"]] = x
        ms = sorted(best.values(), key=lambda x: x["price"])
        if len(ms) < 2 or ms[0]["price"] >= ms[1]["price"]:
            continue
        w, nx = ms[0], ms[1]
        cheap[w["store"]].append({"name": w["name"], "price": w["price"], "url": w["url"], "vs": nx["store"],
                                  "save": nx["price"] - w["price"], "pct": round(100 * (1 - w["price"] / nx["price"]))})
    cheap = {s: sorted(v, key=lambda c: -c["save"])[:12] for s, v in cheap.items()}
    return {"generated": now_iso(), "top": top, "cheap": cheap}


def _record_errors(st: Storage, findings, by_key, imperdible: set[str] | None = None) -> None:
    """Tabla errors (🏆 salón de la fama): abre los nuevos, cierra los que desaparecieron."""
    now = now_iso()
    current = {f.key: f for f in findings if f.kind in ("error", "godzilla", "pack")}
    open_rows = {r["product_key"]: r for r in st.db.execute("SELECT * FROM errors WHERE ended IS NULL")}
    # Primera vez que la tabla se guarda de verdad: registrar lo vigente EN SILENCIO (sin ráfaga de
    # avisos viejos). Desde ahí solo se avisa lo que aparece nuevo.
    seeded = st.get_meta("alerts_seeded")
    sent_flag = 0 if seeded else 2
    if not seeded:
        st.set_meta("alerts_seeded", now)
    for k, f in current.items():
        if k not in open_rows:
            st.db.execute("INSERT INTO errors(product_key,detected,verdict,price,reference,rule,payload) "
                          "VALUES(?,?,?,?,?,?,?)", (k, now, "sin verificar", f.price, f.reference, f.kind,
                                                    json.dumps({"basis": f.basis}, ensure_ascii=False)))
            p = by_key.get(k) or {}
            st.db.execute("INSERT INTO alerts(ts, product_key, kind, payload, sent) VALUES(?,?,?,?,?)", (now, k, f.kind,
                          json.dumps({"name": p.get("name"), "store": p.get("store"), "url": p.get("url"),
                                      "price": f.price, "why": f.basis, "image": p.get("image")}, ensure_ascii=False),
                          sent_flag if (imperdible is None or k in imperdible) else 3))   # 3 = solo app
    for k, row in open_rows.items():
        if k not in current:
            p = by_key.get(k)
            reason = ("agotado" if p and not p["in_stock"] else
                      "corregido" if p and p["price"] > row["price"] else "terminó")
            st.db.execute("UPDATE errors SET ended=?, end_reason=? WHERE id=?", (now, reason, row["id"]))
    st.commit()


def missing_matches(lonely: list[dict], rows: list[dict], top: int = 3) -> list[tuple[str, float, list[str]]]:
    """Para cada producto que quedó sin comparar, los más parecidos de las otras cadenas con el mismo
    contenido (solo para el registro: muestra qué falta por reconocer)."""
    from .matcher import similarity, tokens
    by_size: dict[tuple, list[tuple[set, dict]]] = defaultdict(list)

    def size(x):
        c = parse_content(x["net_content"] or x["name"])
        return (c.base, round(c.amount)) if c else None
    sizes = {size(x) for x in lonely} - {None}
    stores = {x["store"] for x in lonely}
    for x in rows:
        if x["store"] not in stores and not x["marketplace"] and size(x) in sizes:
            by_size[size(x)].append((tokens(f"{x['name']} {x['brand'] or ''}", None), x))
    out = []
    for x in lonely:
        t = tokens(x["name"], None)
        near = sorted(((similarity(t, o), y) for o, y in by_size.get(size(x), [])), key=lambda c: -c[0])[:top]
        out.append((x["name"], x["price"], [f"{y['store']} {y['name'][:60]} [{y['brand'] or ''}] ${round(y['price'] or 0)}"
                                            for s, y in near if s >= 0.15]))
    return out


def export(st: Storage, out: Path, active_days: int = 3, extra: dict | None = None) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    since = (now - timedelta(days=active_days)).isoformat()
    rows = [dict(r) for r in st.db.execute("SELECT * FROM products WHERE last_seen >= ?", (since,))]
    by_key = {r["key"]: r for r in rows}

    groups, method = group_products(rows)
    # guarda de seguridad por grupo
    members: dict[str, list[dict]] = defaultdict(list)
    for k, g in groups.items():
        members[g].append(by_key[k])
    for g, lst in list(members.items()):
        bad = price_outliers(lst, method[g]) if any(x["price"] for x in lst) else {x["key"] for x in lst}
        for k in bad:
            groups.pop(k, None)
        members[g] = [x for x in lst if x["key"] not in bad]
        if not members[g]:
            members.pop(g)

    # auditoría del match por nombre de tiendas sin marca ni EAN (Super9): datos públicos de productos
    s9 = [g for g, lst in members.items() if any(x["store"] == "super9" for x in lst)]
    print(f"AUDIT-S9 grupos con super9: {len(s9)}")
    for g in s9:
        print("AUDIT-S9 " + " || ".join(f"{x['store']} {x['name'][:45]} ${round(x['price'] or 0)}"
                                        for x in sorted(members[g], key=lambda y: y["store"])))

    # código de barras de Super9 (viene en el "sku"): cuántos lo traen y qué pares por nombre desmiente
    s9rows = [x for x in rows if x["store"] == "super9"]
    others = {c for x in rows if x["store"] != "super9" for c in _codes(x)}
    print(f"AUDIT-S9-CODE con código: {sum(bool(_codes(x)) for x in s9rows)} de {len(s9rows)} · "
          f"el mismo código está en otra cadena: {sum(bool(_codes(x) & others) for x in s9rows)}")
    for x in s9rows:
        twins = [y for y in rows if y["store"] != "super9" and _codes(x) & _codes(y)] if x["key"] not in groups else []
        if twins:
            print(f"AUDIT-S9-CODE descartado: {x['name'][:60]} ${round(x['price'] or 0)} ?? " + " || ".join(
                f"{y['store']} {y['name'][:50]} ${round(y['price'] or 0)}" for y in twins))
    if any(_codes(x) for x in s9rows):
        by_name, _ = group_products([{**x, "ean": None} if x["store"] == "super9" else x for x in rows])
        same: dict[str, list[dict]] = defaultdict(list)
        for k, g in by_name.items():
            same[g].append(by_key[k])
        for x in s9rows:
            if x["key"] in by_name and x["key"] not in groups:
                print(f"AUDIT-S9-CODE distinto: {x['name'][:60]} {x['ean']} ?? " + " || ".join(
                    f"{y['store']} {y['name'][:50]} {y['ean'] or '-'}" for y in same[by_name[x["key"]]] if y is not x))

    miss = missing_matches([x for x in rows if x["store"] == "super9" and x["key"] not in groups], rows)
    print(f"AUDIT-S9-MISS sin comparar: {len(miss)}")
    for name, price, near in miss:
        print(f"AUDIT-S9-MISS {name[:60]} ${round(price or 0)} ?? " + " || ".join(near))

    # auditoría del match por nombre en general: muestra al azar (cambia en cada vuelta)
    import random
    named = [g for g in members if method[g] == "nombre"]
    print(f"AUDIT-NAME grupos por nombre: {len(named)}")
    # palabras "de más" que hoy se aceptan en un solo lado (para cerrar la regla con datos reales)
    from collections import Counter
    from .matcher import infer_brands, tokens
    extra, ex = Counter(), {}
    for g in named:
        lst = infer_brands(members[g])
        for i, x in enumerate(lst):
            for y in lst[i + 1:]:
                a, b = tokens(x["name"], x.get("brand")), tokens(y["name"], y.get("brand"))
                if bool(a - b) != bool(b - a):
                    w = next(iter((a - b) or (b - a)))
                    extra[w] += 1
                    ex.setdefault(w, f"{x['name'][:40]} <> {y['name'][:40]}")
    for w, c in extra.most_common(150):
        print(f"AUDIT-EXTRA {c} {w} | {ex[w]}")
    for g in random.sample(named, min(80, len(named))):
        print("AUDIT-NAME " + " || ".join(f"{x['store']} {x['name'][:50]} ${round(x['price'] or 0)}"
                                          for x in sorted(members[g], key=lambda y: y["store"])))

    history = _history(st, (now - timedelta(days=30)).isoformat())
    findings = analyze(rows, groups, history, now)
    # 📦 pack a precio de unidad (ej. 6 cervezas a $1.090): con stock -> error con aviso; agotado -> vigilancia
    from .absurd import find_absurd
    absurd = find_absurd(rows)
    for a in absurd[:20]:   # muestra para auditar la regla (datos públicos de productos)
        x, s = by_key[a.key], by_key.get(a.single_key, {})
        print(f"AUDIT-PACK {x['store']} | {x['name'][:60]} ${round(x['price'])} | suelta: {s.get('store')} "
              f"{(s.get('name') or '')[:50]} ${round(s.get('price') or 0)}")
    # Auditada con 64 parejas reales de la nube (tests/fixtures/audit_pack_pairs.json): con stock -> aviso
    findings += [Finding(a.key, "pack", a.price, a.single_price, a.basis, a.pct)
                 for a in absurd if by_key[a.key]["in_stock"]]
    imper = imperdibles(findings, by_key, groups, members)
    _record_errors(st, findings, by_key, imper)
    print("gangas a Telegram:", queue_gangas(st, findings, by_key, imper))

    # comparables ordenados por ahorro
    compare = []
    for g, lst in members.items():
        best: dict[str, dict] = {}
        for x in lst:
            if x["store"] not in best or x["price"] < best[x["store"]]["price"]:
                best[x["store"]] = x
        ms = sorted(best.values(), key=lambda x: x["price"])
        compare.append({"g": g, "keys": [x["key"] for x in ms], "m": method[g],
                        "save": ms[-1]["price"] - ms[0]["price"],
                        "pct": round(100 * (1 - ms[0]["price"] / ms[-1]["price"]), 1)})
    compare.sort(key=lambda c: -c["save"])

    def disc(x):
        return (1 - x["price"] / x["list_price"]) * 100 if x["list_price"] and x["list_price"] > x["price"] else 0
    offers = sorted((x for x in rows if disc(x) >= 15 and not x["marketplace"] and x["in_stock"]),
                    key=disc, reverse=True)

    drops = []
    for k, h in history.items():
        x = by_key.get(k)
        if x and len(h) >= 2 and x["in_stock"] and not x["marketplace"] \
                and not (x["net_content"] or "").startswith("≈") \
                and h[-1][1] == x["price"] and h[-2][1] > x["price"] \
                and h[-1][0] >= (now - timedelta(hours=48)).isoformat() \
                and (x["price"] >= 0.4 * h[-2][1] or _confirmed_by_others(x, groups, members)):
            # caídas >60% sin respaldo de otra cadena suelen ser cambio de vendedor/pack: no se muestran
            drops.append({"k": k, "old": h[-2][1], "new": x["price"], "ts": h[-1][0],
                          "pct": round(100 * (1 - x["price"] / h[-2][1]), 1)})
    drops.sort(key=lambda d: -d["pct"])

    fl = {kind: sorted([f for f in findings if f.kind == kind], key=lambda f: -f.pct)
          for kind in ("error", "godzilla", "ganga")}
    # auditoría (datos públicos de productos): ¿bajadas/Godzilla reales o error de lectura?
    from collections import Counter
    print("AUDIT-DROPS por cadena:", dict(Counter(by_key[d["k"]]["store"] for d in drops)))
    for f in fl["godzilla"][:15]:
        x = by_key[f.key]
        print(f"AUDIT-GODZILLA {x['store']} | {x['name'][:60]} | ${round(f.reference)} -> ${round(f.price)} | {x['url']}")
    st.set_meta("tg_snapshot", tg_snapshot(findings, imper, by_key, members))
    from . import watch as watchmod
    def _reason(f):
        if f.kind == "godzilla":
            return "🦖 Godzilla imperdible" if f.key in imper else "🦖 Godzilla"
        if f.kind == "ganga":
            return f"🔥 ganga {f.pct:.0f}%" + (" imperdible" if f.pct >= IMPERDIBLE_GANGA else "")
        return {"error": "💥 error", "pack": "📦 pack a precio de unidad"}[f.kind]
    flagged = {f.key: _reason(f) for f in findings}
    flagged.update({a.key: "📦 pack a precio de unidad" for a in absurd})
    flagged.update({d["k"]: f"⚡ bajó {d['pct']}%" for d in drops if d["k"] not in flagged})
    # las bajadas solo se calculan con stock; para vigilar, también las que quedaron agotadas tras bajar
    for k, h in history.items():
        x = by_key.get(k)
        if x and not x["in_stock"] and len(h) >= 2 and h[-2][1] > x["price"] >= 0.4 * h[-2][1] and k not in flagged:
            flagged[k] = f"⚡ bajó {round(100 * (1 - x['price'] / h[-2][1]))}%"
    watchlist = watchmod.build_watchlist(st, rows, flagged)
    hof = [dict(r) for r in st.db.execute(
        "SELECT product_key k, detected, ended, end_reason, price, reference, rule FROM errors "
        "ORDER BY id DESC LIMIT 100")]

    core_keys, seen = [], set()
    for k in (list(watchlist) + [a.key for a in absurd] + [a.single_key for a in absurd] + [f.key for f in fl["error"]] + [f.key for f in fl["godzilla"]] + [h["k"] for h in hof]
              + [d["k"] for d in drops[:300]] + [f.key for f in fl["ganga"][:600]]
              + [k for c in compare[:600] for k in c["keys"]] + [x["key"] for x in offers[:800]]):
        if k not in seen and k in by_key:
            seen.add(k)
            core_keys.append(k)
        if len(core_keys) >= CORE_MAX:
            break
    # los demás miembros de cada grupo "core" también (para mostrar la comparación)
    for k in list(core_keys):
        g = groups.get(k)
        for x in members.get(g, []):
            if x["key"] not in seen:
                seen.add(x["key"])
                core_keys.append(x["key"])

    core = []
    for k in core_keys:
        d = _compact(by_key[k], groups.get(k))
        h = history.get(k, [])[-HIST_POINTS:]
        if len(h) > 1:
            d["h"] = [[t[:16], p] for t, p in h]
        core.append(d)

    health = {}
    for store, name in STORE_NAMES.items():
        n = sum(1 for x in rows if x["store"] == store)
        prefix = {"santaisabel": "sisa"}.get(store, store)
        srcs = [dict(x) for x in st.db.execute(
            "SELECT source, last_ok, last_count, last_error FROM source_stats WHERE source LIKE ?", (prefix + "-%",))]
        health[store] = {"name": name, "products": n, "blocked": st.get_meta(f"block:{store}"),
                         "sources": srcs, "with_ean": sum(1 for x in rows if x["store"] == store and x["ean"]),
                         "note": STORE_NOTES.get(store, ""),
                         "loc": __import__("radar.config", fromlist=["LOCATIONS"]).LOCATIONS.get(store, {}).get("label", "")}
    runs = [dict(x) for x in st.db.execute(
        "SELECT started, ended, runner, requests, products, changes, blocked FROM runs ORDER BY id DESC LIMIT 12")]

    fdict = lambda f: {"k": f.key, "price": f.price, "ref": f.reference, "why": f.basis, "pct": f.pct}  # noqa: E731
    data = {
        "generated": now_iso(), "health": health, "runs": runs,
        "stores": {s: n for s, n in STORE_NAMES.items() if health[s]["products"]},
        "counts": {"products": len(rows), "compare": len(compare), "offers": len(offers), "drops": len(drops),
                   "errors": len(fl["error"]), "absurd": len(absurd), "watch": len(watchlist), "godzilla": len(fl["godzilla"]), "gangas": len(fl["ganga"]),
                   "by_name": sum(1 for c in compare if c["m"] == "nombre")},
        "core": core, "compare": compare[:1500], "offers": [x["key"] for x in offers[:800]],
        "drops": drops[:300], "errors": [fdict(f) for f in fl["error"]],
        "absurd": [{"k": a.key, "price": a.price, "ref": a.single_price, "why": a.basis, "pct": a.pct,
                    "single": a.single_key} for a in absurd],
        "godzilla": [fdict(f) for f in fl["godzilla"]], "gangas": [fdict(f) for f in fl["ganga"][:600]],
        "hall": hof, **(extra or {}),
        "watch": [{"k": k, "price": w["price"], "reason": w.get("reason"), "since": w["since"][:16],
                   "checked": (w.get("checked") or "")[:16]} for k, w in watchlist.items()],
        "telegram": _tg_status(st),
    }
    (out / "data.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    allp = [_compact(x, groups.get(x["key"])) for x in rows]
    (out / "products.json").write_text(json.dumps({"generated": data["generated"], "products": allp},
                                                  ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return data["counts"] | {"core": len(core)}
