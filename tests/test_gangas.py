"""Gangas por Telegram: solo imperdibles, sin tope y sin repetir."""
from datetime import datetime, timedelta, timezone

from radar.analysis import Finding
from radar.notifier import render
from radar.publisher import imperdibles, queue_gangas
from radar.storage import Storage

NOW = datetime(2026, 12, 30, 12, tzinfo=timezone.utc)


def prod(key, price, stock=1):
    return {"key": key, "store": key.split(":")[0], "name": "Snack " + key, "url": "https://x", "price": price,
            "in_stock": stock, "marketplace": 0, "image": None}


def test_only_big_gangas_are_imperdibles():
    a, b = prod("super9:1", 790), prod("jumbo:1", 2490)
    members, groups = {"g": [a, b]}, {"super9:1": "g", "jumbo:1": "g"}
    by = {x["key"]: x for x in (a, b)}
    assert imperdibles([Finding("super9:1", "ganga", 790, 2490, "", 68.3)], by, groups, members) == {"super9:1"}
    assert not imperdibles([Finding("super9:1", "ganga", 790, 1200, "", 34.0)], by, groups, members)
    b["in_stock"] = 0      # sin otra cadena con stock no hay con qué comparar hoy
    assert not imperdibles([Finding("super9:1", "ganga", 790, 2490, "", 68.3)], by, groups, members)


def test_no_cap_and_no_repeat(tmp_path):
    st = Storage(tmp_path / "t.db")
    by = {f"super9:{i}": prod(f"super9:{i}", 500) for i in range(35)}
    fs = [Finding(k, "ganga", 500, 1500, "67% más barato", 50 + i) for i, k in enumerate(by)]
    assert queue_gangas(st, fs, by, set(by), NOW) == 35
    assert queue_gangas(st, fs, by, set(by), NOW + timedelta(minutes=12)) == 0
    assert queue_gangas(st, fs, by, set(by), NOW + timedelta(hours=50)) == 0
    fs[0].price = 400                                                          # bajó otro 20%: avisa de nuevo
    assert queue_gangas(st, fs, by, set(by), NOW + timedelta(hours=51)) == 1


def test_render_ganga():
    t = render("ganga", {"name": "Snack", "store": "super9", "price": 790, "url": "https://x", "why": "68% más barato"})
    assert "Ganga" in t and "$790" in t and "Super9" in t


def test_flush_sends_urgent_first_and_the_rest_later(tmp_path, monkeypatch):
    import json
    from radar.notifier import Telegram
    st = Storage(tmp_path / "t.db")
    st.set_meta("tg_chat", 1)
    by = {f"super9:{i}": prod(f"super9:{i}", 500) for i in range(35)}
    queue_gangas(st, [Finding(k, "ganga", 500, 1500, "", 60) for k in by], by, set(by), NOW)
    st.db.execute("INSERT INTO alerts(ts, product_key, kind, payload, sent) VALUES(?,?,?,?,0)",
                  (NOW.isoformat(), "x", "error", json.dumps({**by["super9:0"], "name": "URGENTE"})))
    out = []
    tg = Telegram(st, token="x")
    monkeypatch.setattr(tg, "_call", lambda m, **k: out.append(k.get("text") or k.get("caption")))
    assert tg.flush() == 20 and "URGENTE" in out[0]
    assert tg.flush() == 16 and tg.flush() == 0
