from radar.models import Product
from radar.storage import Storage
from radar.tgcommands import handle, resolve_store


def p(store, sku, name, brand, price, ean=None, stock=True):
    return Product(store=store, sku=sku, name=name, brand=brand, price=price, ean=ean, url=f"https://x/{store}/{sku}",
                   in_stock=stock)


def db():
    st = Storage(":memory:")
    st.upsert(p("lider", "1", "Bebida Coca-Cola Original 3 L", "Coca-Cola", 3290, ean="7801610001356"))
    st.upsert(p("jumbo", "1", "Bebida Coca-Cola original 3 L", "Coca-Cola", 3590, ean="7801610001356"))
    st.upsert(p("acuenta", "1", "Bebida Coca-Cola Original 3 L", "Coca-Cola", 2990, ean="7801610001356"))
    st.upsert(p("jumbo", "2", "Bebida Coca-Cola Zero 3 L", "Coca-Cola", 3590))
    st.upsert(p("lider", "3", "Bebida Coca-Cola Light 3 L agotada", "Coca-Cola", 990, stock=False))
    st.commit()
    return st


def test_buscar_compara_y_ordena():
    r = handle(db(), "/buscar coca cola original")
    assert "🏆 Acuenta $2.990" in r and "Lider $3.290" in r and "Jumbo $3.590" in r
    assert "ahorras $600" in r
    assert "agotada" not in r            # solo con stock


def test_texto_suelto_y_sin_resultados():
    st = db()
    assert "No encontré" in handle(st, "/buscar zzzz inexistente")
    assert "¿Qué busco?" in handle(st, "/buscar")


def test_ayuda_estado_y_desconocido():
    st = db()
    assert "/buscar" in handle(st, "/ayuda")
    assert "Lider" in handle(st, "/estado")
    assert "No conozco" in handle(st, "/xyz")
    assert handle(st, "hola") is None


def test_silencio_y_activar():
    st = db()
    assert "8 h" in handle(st, "/silencio")
    assert st.get_meta("tg_mute_until")
    assert "activados" in handle(st, "/activar")
    assert not st.get_meta("tg_mute_until")
    assert "Uso" in handle(st, "/silencio mucho")


def test_barato_y_ofertas_con_snapshot():
    st = db()
    assert "Aún no" in handle(st, "/ofertas")
    st.set_meta("tg_snapshot", {"generated": "2026-12-16T10:00:00+00:00",
                                "top": [{"tag": "💥⭐", "name": "Cerveza pack 6", "store": "lider", "price": 1090,
                                         "url": "https://x", "why": "pack a precio de unidad"}],
                                "cheap": {"acuenta": [{"name": "Coca 3 L", "price": 2990, "url": "https://x",
                                                       "vs": "lider", "save": 300, "pct": 9}]}})
    assert "Cerveza pack 6" in handle(st, "/ofertas")
    r = handle(st, "/barato acuenta")
    assert "Coca 3 L" in r and "ahorras $300" in r
    assert "¿En qué cadena?" in handle(st, "/barato")


def test_resolve_store():
    assert resolve_store("santa isabel") == "santaisabel"
    assert resolve_store("Líder") == "lider"
    assert resolve_store("el 9") == "super9"
    assert resolve_store("xyz") is None
