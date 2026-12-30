"""Gangas por Telegram: solo imperdibles, con tope diario y sin repetir."""
from datetime import datetime, timedelta, timezone

from radar.analysis import Finding
from radar.notifier import render
from radar.publisher import GANGA_ALERTS_DAY, imperdibles, queue_gangas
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


def test_daily_cap_and_no_repeat(tmp_path):
    st = Storage(tmp_path / "t.db")
    by = {f"super9:{i}": prod(f"super9:{i}", 500) for i in range(GANGA_ALERTS_DAY + 3)}
    fs = [Finding(k, "ganga", 500, 1500, "67% más barato", 50 + i) for i, k in enumerate(by)]
    assert queue_gangas(st, fs, by, set(by), NOW) == GANGA_ALERTS_DAY
    assert queue_gangas(st, fs, by, set(by), NOW + timedelta(minutes=12)) == 0
    assert queue_gangas(st, fs, by, set(by), NOW + timedelta(hours=25)) == 3      # solo las que faltaban
    assert queue_gangas(st, fs, by, set(by), NOW + timedelta(hours=50)) == 0
    fs[0].price = 400                                                          # bajó otro 20%: avisa de nuevo
    assert queue_gangas(st, fs, by, set(by), NOW + timedelta(hours=51)) == 1


def test_render_ganga():
    t = render("ganga", {"name": "Snack", "store": "super9", "price": 790, "url": "https://x", "why": "68% más barato"})
    assert "Ganga" in t and "$790" in t and "Super9" in t
