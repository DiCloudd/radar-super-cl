"""Comparación entre cadenas. Pares REALES observados; cada falso positivo encontrado queda aquí."""
import pytest

from radar.matcher import group_products, name_key, same_product


def row(key, store, name, brand, ean=None, net=None, alt=None):
    return {"key": key, "store": store, "name": name, "brand": brand, "ean": ean, "alt_eans": alt,
            "net_content": net, "marketplace": 0}


@pytest.mark.parametrize("a,b", [
    (("Sopa de Caracolitos (5 Porciones) Sobre 76 g Maggi", "Maggi"), ("Sopa Maggi caracolitos sobre 76 g", "Maggi")),
    (("Pasta Dental Pepsodent Xtra Whitening 130 g", "Pepsodent"), ("Pasta dental extra whitening 130 g Pepsodent", "Pepsodent")),
    (("Agua Botella Purificada sin Gas 500 ml Benedictino", "Benedictino"), ("Agua purificada Benedictino sin gas botella 500 ml", "Benedictino")),
    (("Cebolla Picada 250 g Lider", "Lider"), ("Cebolla Picada Congelada 250 g", "LIDER")),
    (("Compota Watt's pera pouch 90 g", "Watts"), ("Compota Watt's Pera 90 g", "Watt's")),
    (("Jabón Barra Elite Humectante 90 g", "Elite"), ("Jabón Barra Humectante 90 g Elite", "Elite")),
    (("Jabón Líquido Ballerina Yoghurt & Vainilla Coco 650 ml Ballerina", "Ballerina"),
     ("Jabón Líquido Ballerina Yogurt Vainilla y Coco Doypack 650 ml", "Ballerina")),
    (("Yerba Mate Argentina Supremo Serrana 500 g", "Serrana"), ("Yerba Mate Argentina Serrana 500 g Supremo", "Serrana")),
    (("Bebida Botella sabor Original 591 ml Coca-Cola", "CocaCola"), ("Bebida Coca-Cola Original 591 ml", "Coca-Cola")),
])
def test_same_product_real_pairs(a, b):
    assert name_key(a[0], a[1]) == name_key(b[0], b[1])
    assert same_product(a[0], a[1], b[0], b[1])


@pytest.mark.parametrize("a,b", [
    # regresiones: falsos positivos detectados en la auditoría con datos reales
    (("Pasta Dental Pepsodent Integral 18 Limpieza Profunda 75 ml", "Pepsodent"),
     ("Pasta dental Pepsodent integral 18 salud completa 75 ml", "Pepsodent")),
    (("Vino Cabernet Sauvignon Botella 750 mL", "Misiones De Rengo"),
     ("Vino Cabernet Sauvignon /Syrah Reserva 750 ml Misiones de Rengo", "Misiones De Rengo")),
    (("Alimento Húmedo Perro Adulto Sabor Pollo Pouch 100 g Pedigree", "Pedigree"),
     ("Alimento Húmedo Perro Adulto Pedigree Pequeño Pollo 100 g", "Pedigree")),
    (("Leche Cultivada Next Sabor Chirimoya Botella 1 L Soprole", "Soprole"),
     ("Leche Cultivada Soprole Proteína Chirimoya 1 L", "Soprole")),
    (("Cepillo de dientes twister Suave 2 Un Colgate", "Colgate"),
     ("Pack 2 un. Cepillo de Dientes Colgate Twister Medio", "Colgate")),
    (("Flan Soprole Zerolacto Vainilla 110 g", "Soprole"), ("Flan Sabor Vainilla Pote 110 g", "Soprole")),
    (("Cloro Gel Tradicional Doypack 650 ml Clorinda", "Clorinda"), ("Cloro Gel Clorinda Lavanda 650 ml", "Clorinda")),
    (("Vino Cabernet Sauvignon Botella 750 mL", "Misiones De Rengo"),
     ("Vino Misiones de Rengo Cuvée Cabernet Sauvignon 750 cc", "Misiones de Rengo")),
    (("Cerveza Lata Ale 470 ml", "Odissea"), ("Cerveza Odissea Pink Ale Lata 470 cc", "Odissea")),
    # variantes que nunca deben mezclarse
    (("Bebida Coca-Cola Original 591 ml", "Coca-Cola"), ("Bebida Coca-Cola Light 591 ml", "Coca-Cola")),
    (("Bebida Coca-Cola Sin Azúcar 591 ml", "Coca-Cola"), ("Bebida Coca-Cola Original 591 ml", "Coca-Cola")),
    (("Agua Mineral Con Gas 1,6 L", "Cachantun"), ("Agua Mineral Sin Gas 1,6 L", "Cachantun")),
    (("Leche Entera 1 L", "Colun"), ("Leche Descremada 1 L", "Colun")),
    (("Jugo Néctar Durazno 1,5 L", "Watts"), ("Jugo Néctar Naranja 1,5 L", "Watts")),
])
def test_not_same_product(a, b):
    k1, k2 = name_key(a[0], a[1]), name_key(b[0], b[1])
    assert k1 != k2 or not same_product(a[0], a[1], b[0], b[1])


def test_pack_vs_unit_never_grouped():
    assert name_key("Cerveza Lager Lata 350 ml", "Cristal") != name_key("Cerveza Lager 6 x 350 ml", "Cristal")


def test_variable_weight_not_compared():
    # el nombre dice 0,950 kg y el contenido declarado 1 kg: peso variable -> no comparar
    assert name_key("Pechuga de pollo entera Super Pollo 0.950 Kg", "Super Pollo", "1 kg") is None


def test_no_brand_no_name_match():
    assert name_key("Arroz grado 1 1 kg", None) is None


def test_group_products_ean_and_name():
    rows = [
        row("a:1", "acuenta", "Bebida Coca-Cola Original 591 ml", "Coca-Cola", ean="7801610591994"),
        row("l:1", "lider", "Bebida Coca-Cola Original Botella Desechable 591 ml", "Coca-Cola", ean="7801610591994"),
        row("s:1", "santaisabel", "Sopa Maggi caracolitos sobre 76 g", "Maggi"),
        row("u:1", "unimarc", "Sopa de Caracolitos (5 Porciones) Sobre 76 g Maggi", "Maggi", ean="7891000000000"),
        row("s:2", "santaisabel", "Bebida Coca-Cola Light 591 ml", "Coca-Cola"),
    ]
    g, method = group_products(rows)
    assert g["a:1"] == g["l:1"] and method[g["a:1"]] == "ean"
    assert g["s:1"] == g["u:1"] and method[g["s:1"]] == "nombre"
    assert "s:2" not in g


def test_product_without_ean_joins_ean_group_by_name():
    rows = [
        row("a:1", "acuenta", "Bebida Botella Sin Azúcar 591 ml Coca-Cola", "Coca-Cola", ean="7801610001196"),
        row("l:1", "lider", "Bebida Coca-Cola Sin Azúcar Botella Desechable 591 ml", "Coca-Cola", ean="7801610001196"),
        row("s:1", "santaisabel", "Bebida Coca-Cola Sin Azúcar 591 ml", "Coca-Cola"),
        row("s:2", "santaisabel", "Bebida Coca-Cola Original 591 ml", "Coca-Cola"),
    ]
    g, method = group_products(rows)
    assert g["s:1"] == g["a:1"] == g["l:1"]
    assert "s:2" not in g


def test_different_eans_never_joined_by_name():
    rows = [row("a:1", "acuenta", "Jalea Soprole Guinda 110 g", "Soprole", ean="7801111111111"),
            row("u:1", "unimarc", "Jalea Soprole guinda 110 g", "Soprole", ean="7802222222222")]
    g, _ = group_products(rows)
    assert not g


def test_no_chaining_through_a_middle_product():
    # A≈B y B≈C pero A≉C: no deben quedar los tres juntos
    rows = [row("l:1", "lider", "Flan Sabor Vainilla Pote 110 g", "Soprole"),
            row("s:1", "santaisabel", "Flan Soprole Vainilla 110 g", "Soprole"),
            row("j:1", "jumbo", "Flan Soprole Zerolacto Vainilla 110 g", "Soprole")]
    g, _ = group_products(rows)
    assert g.get("l:1") == g.get("s:1")
    assert g.get("j:1") != g.get("l:1")


def test_never_two_products_of_same_store():
    rows = [
        row("s:1", "santaisabel", "Jalea Soprole Guinda 110 g", "Soprole"),
        row("s:2", "santaisabel", "Jalea Soprole sabor guinda pote 110 g", "Soprole"),
        row("u:1", "unimarc", "Jalea Soprole guinda 110 g", "Soprole"),
    ]
    g, _ = group_products(rows)
    members = [k for k in g if g[k] == g.get("u:1")]
    assert len([k for k in members if k.startswith("s:")]) <= 1


def test_internal_store_eans_not_used_for_matching():
    from radar.matcher import usable_ean
    assert not usable_ean("2164920000002")      # pesable / código interno
    assert not usable_ean("0400006130211")
    assert usable_ean("7804115001395")
    rows = [row("a:1", "acuenta", "Pollo entero con Menudencia 1900 Kg Super pollo", "Super pollo", ean="2164920000002"),
            row("l:1", "lider", "Pollo entero con Menudencia 2,3 Kg", "Super pollo", ean="2164920000002")]
    g, _ = group_products(rows)
    assert not g


def test_variable_weight_has_no_name_key():
    assert name_key("Pollo Trutro Entero Envasado 900 g Ariztia", "Ariztia", "≈0.9 kg") is None


def test_variable_weight_not_grouped_even_with_same_ean():
    rows = [row("a:1", "acuenta", "Pollo Trutro Entero Envasado 900 g Ariztia", "Ariztia", ean="7804115002446", net="≈0.9 kg"),
            row("l:1", "lider", "Pollo Trutro Entero Envasado", "Ariztia", ean="7804115002446", net="≈0.7 kg")]
    g, _ = group_products(rows)
    assert not g


def test_super9_without_brand_matches_by_inferred_brand():
    # Super9 publica solo el nombre en mayúsculas y su propio nombre como "vendor"
    rows = [
        row("j:1", "jumbo", "Mayonesa Kraft frasco 394 g", "Kraft"),
        row("9:1", "super9", "MAYONESA KRAFT 394 GR FRASCO", None),
        row("l:1", "lider", "Leche Descremada Loncoleche 1 L", "Loncoleche"),
        row("9:2", "super9", "LECHE LONCOLECHE DESCREMADA 1LT TETRA", None),
        row("9:3", "super9", "LECHE LONCOLECHE ENTERA 1LT TETRA", None),   # otra variante: no
        row("9:4", "super9", "MAYONESA KRAFT 250 GR", None),               # otro tamaño: no
    ]
    g, method = group_products(rows)
    assert g["9:1"] == g["j:1"] and method[g["9:1"]] == "nombre"
    assert g["9:2"] == g["l:1"]
    assert "9:3" not in g and "9:4" not in g


def test_generic_word_brand_not_inferred():
    from radar.matcher import infer_brands
    rows = [row("x:1", "jumbo", "Leche entera 1 L", "Leche"), row("9:1", "super9", "LECHE ENTERA 1LT", None)]
    assert not infer_brands(rows)[1].get("brand")


def test_shopify_store_vendor_is_not_brand():
    from radar.scrapers.shopify import ShopifyScraper
    s = ShopifyScraper("super9", "https://super9.cl")
    assert s._brand("Supermercados el 9") is None and s._brand("Kraft") == "Kraft"


def test_flavor_and_line_words_block_match():
    # casos reales encontrados en la auditoría de la nube
    assert not same_product("Bebida Fanta Pomelo Sin Azúcar 1.5 L", "Fanta", "Bebida Fanta sin azúcar 1.5 L", "Fanta")
    assert not same_product("Huevos Cuisine & Co Extra Grandes Color 12 un.", "Cuisine & Co",
                            "Huevos Cuisine & Co Grandes Color 12 un.", "Cuisine & Co")
    assert not same_product("Desodorante para Pies Talco Brooks Clinical 120 g", "Brooks",
                            "Talco desodorante para pies Brooks 120 g", "Brooks")
    assert not same_product("Alimento Húmedo Gato Adulto Whiskas Salsa Pollo 85 g", "Whiskas",
                            "Alimento Húmedo Gato Adulto Sabor Pollo Pouch 85 g", "Whiskas")
    # y lo que estaba bien sigue bien
    assert same_product("Limpiador antigrasa Mr Músculo cocina gatillo 500 ml", "Mr Músculo",
                        "Limpiador de Cocina Mr. Músculo Antigrasa Gatillo 500 ml", "Mr Músculo")


def test_unknown_extra_word_blocks_match():
    # casos reales de AUDIT-EXTRA: una palabra de más desconocida puede ser otra línea
    assert not same_product("Desodorante Rexona men invisible spray 150 ml", "Rexona",
                            "Desodorante Spray Rexona Men 150 ml", "Rexona")
    assert not same_product("Vino Aresti bellavista reserva cabernet sauvignon 750 cc", "Aresti",
                            "Vino Aresti Reserva Cabernet Sauvignon 750 cc", "Aresti")
    assert not same_product("Alimento Húmedo Gato Adulto Cat Chow Esterilizado Pescado 85 g", "Cat Chow",
                            "Alimento Húmedo Gato Adulto Cat Chow Pescado 85 g", "Cat Chow")
    # palabras inofensivas comprobadas: siguen comparando
    assert same_product("Harina Mont Blanc sin polvos 1 Kg", "Mont Blanc",
                        "Harina Sin Polvos De Hornear Bolsa 1 Kg Mont Blanc", "Mont Blanc")
    assert same_product("Quitamanchas Clorox Colores Vivos 1.8 L", "Clorox",
                        "Quitamanchas Clorox ropa colores vivos 1.8 L", "Clorox")


def test_brand_written_together_or_apart():
    rows = [row("j:1", "jumbo", "Snack Nutribalance Tiritas de Pollo 100 g", "Nutribalance"),
            row("9:1", "super9", "SNACK NUTRI BALANCE TIRITAS DE POLLO 100GR", None)]
    g, _ = group_products(rows)
    assert g["9:1"] == g["j:1"]


def test_name_with_two_brands_matches_either():
    rows = [row("j:1", "jumbo", "Galletas Gretel Chocolate 85 g", "Costa"),
            row("j:2", "jumbo", "Galletas Gretel Vainilla 85 g", "Gretel"),
            row("9:1", "super9", "GALLETAS COSTA GRETEL CHOCOLATE 85 GR", None)]
    g, _ = group_products(rows)
    assert g["9:1"] == g["j:1"] and "j:2" not in g


def test_identical_names():
    from radar.matcher import identical_names
    a = row("j:1", "jumbo", "Snack Nutribalance Tiritas de Pollo 100 g", "Nutribalance")
    assert identical_names([a, row("9:1", "super9", "SNACK NUTRI BALANCE TIRITAS POLLO 100GR", None)])
    assert not identical_names([a, row("9:1", "super9", "NUTRI BALANCE DELUXE TIRITAS POLLO 100GR", None)])


def _pairs(*rows_):
    g, _ = group_products(list(rows_))
    return {k: v for k, v in g.items()}


@pytest.mark.parametrize("s9,store_name,brand", [
    # nombres reales del catálogo de super9.cl (30-12-2026) frente a como los escriben las otras cadenas
    ("COCA COLA ZERO 3LT DESECHABLE", "Bebida Coca-Cola Zero 3 L", "Coca-Cola"),
    ("BEB.SPRITE 3LT DESECH", "Bebida Sprite 3 L", "Sprite"),
    ("BEBIDA KEM PINA 1250CC DESECH.", "Bebida Kem Piña 1.25 L", "Kem"),
    ("HARINA LINDEROS SIN POLVO 1 KG", "Harina Linderos Sin Polvos 1 kg", "Linderos"),
    ("LENTEJAS HOMAR 6MM 1 KILO", "Lentejas Homar 6 mm 1 kg", "Homar"),
    ("VINO DOÑA DOMINGA SYRAH 750 CC", "Vino Doña Dominga Syrah 13.5° 750 cc", "Doña Dominga"),
    ("CREMA DENTAL PEPSODENT TRIPLE ACCION 90 G", "Pasta Dental Pepsodent Triple Acción 90 g", "Pepsodent"),
])
def test_super9_real_names(s9, store_name, brand):
    g = _pairs(row("j:1", "jumbo", store_name, brand), row("9:1", "super9", s9, None))
    assert g.get("9:1") and g["9:1"] == g["j:1"]


@pytest.mark.parametrize("s9,store_name,brand", [
    ("COCA COLA 3LT DESECHABLE", "Bebida Coca-Cola Zero 3 L", "Coca-Cola"),
    ("HARINA CON POLVO 1KG EL PERAL", "Harina El Peral Sin Polvos 1 kg", "El Peral"),
    ("TALLARIN 77 TALLIANI 400 G.", "Tallarín 78 Talliani 400 g", "Talliani"),
    ("VINO TORO DE PIEDRA CARMENERE 14.5GL 750 ML", "Vino Toro de Piedra Gran Reserva Carmenere 750 ml", "Toro de Piedra"),
    ("DETERGENTE LIQUIDO ARIEL DOWNY 1.8 L", "Detergente Líquido Ariel Doble Poder 1.8 L", "Ariel"),
    ("FANTA ZERO 3 LTS.DESECHABLE", "Bebida Fanta 3 L", "Fanta"),
])
def test_super9_real_names_that_must_not_match(s9, store_name, brand):
    assert not _pairs(row("j:1", "jumbo", store_name, brand), row("9:1", "super9", s9, None))


def test_nutri_balance_snack():
    s9 = row("9:1", "super9", "NUTRI BALANCE TIRITAS DE POLLO 100GR", None)
    dog = row("l:1", "lider", "Snack Premios Para Perros Tiritas De Pollo Nutribalance 100g", "Animal Planet")
    cat = row("l:2", "lider", "Snack Premios Para Gatos Tiritas De Pollo Nutribalance 100g", "Nutribalance")
    small = row("l:3", "lider", "Snack Premios Para Gatos Trozos De Salmón Con Pollo Nutribalance 65g", "Nutribalance")
    assert _pairs(s9, dog, small)["9:1"] == _pairs(s9, dog, small)["l:1"]
    assert "9:1" not in _pairs(s9, dog, cat)      # hay de perro y de gato: no se sabe cuál es
    assert not _pairs(row("9:2", "super9", "NUTRI BALANCE TROZOS SALMON CON POLLO 100G", None), small)  # 65 g ≠ 100 g


def test_brandless_product_joins_ean_group():
    j = row("j:1", "jumbo", "Bebida Pap 1.25 L", "Pap", ean="7801620001111")
    l = row("l:1", "lider", "Pap Gaseosa Botella Familiar Retro 1.25 L", "Pap", ean="7801620001111")
    s9 = row("9:1", "super9", "BEBIDA PAP 1250CC DESECH.", None)
    g = _pairs(j, l, s9)
    assert g["9:1"] == g["j:1"] == g["l:1"]
    l["name"] = "Bebida Pap Zero 1.25 L"          # el código revela una variante que Super9 no dice
    assert "9:1" not in _pairs(j, l, s9)


@pytest.mark.parametrize("s9,store_name,brand", [
    # primera vuelta real (30-12-2026): quedaban en AUDIT-S9-MISS
    ("JUGO SUEROX LIMON PICA 630 ML", "Bebida Isotónica Suerox Limón de Pica 630 ml", "Suerox"),
    ("SCORE GORILLA ZERO 473ML LATA", "Bebida Energética Score Gorilla Zero 473 cc", "Score"),
    ("NECTAR WATTS PIÑA 6 X 200 CC.", "Pack néctar Watt's piña 6 un de 200 ml", "Watts"),
    ("CREMA DENTAL COLGATE 3X75ML TRIPLE ACCION", "Pasta dental Colgate triple acción 3 un de 75 ml", "Colgate"),
    ("SPAGHETTI 5 TALLIANI 400 G.", "Spaghetti N°5 Talliani Al Huevo 400 g", "Talliani"),
    ("LIMPIAPISOS DESINFECTANTE VIRUTEX 900ML LAVANDA", "Limpiador Líquido Desinfectante Virutex Lavanda 900 ml", "Virutex"),
    ("SALSA TOMATE LUCCHETTI ITALIANA DP.200 G.", "Salsa de Tomates Lucchetti Italiana Doypack 200 g", "Lucchetti"),
])
def test_super9_second_pass(s9, store_name, brand):
    assert "9:1" in _pairs(row("j:1", "jumbo", store_name, brand), row("9:1", "super9", s9, None))


@pytest.mark.parametrize("s9,store_name,brand", [
    ("COCA COLA 3LT DESECHABLE", "Bebida Coca Cola retornable 3 L + Envase", "Coca-Cola"),   # sí se había unido
    ("NECTAR WATTS NARANJA LIGHT 6 X 200CC", "Pack néctar Watt's naranja 6 un de 200 ml", "Watts"),
    ("SPAGHETTI 5 INTEGRAL 400G TALLIANI", "Spaghetti N°5 Talliani Al Huevo 400 g", "Talliani"),
    ("PISCO ALTO DEL CARMEN 1LT 35GL", "Pisco Alto del Carmen Roble del Sur 35° 1 L", "Alto del Carmen"),
    ("HARINA LINDEROS SIN POLVO 1 KG", "Harina Selecta sin polvos 1 Kg", "Selecta"),
])
def test_super9_second_pass_must_not_match(s9, store_name, brand):
    assert not _pairs(row("j:1", "jumbo", store_name, brand), row("9:1", "super9", s9, None))


def test_product_line_implies_brand():
    a = row("j:1", "jumbo", "Galleta Frac Clásica 110 g", "Costa")
    b = row("s:1", "santaisabel", "Galleta Frac Clásica 110 g", "Costa")
    g = _pairs(a, b, row("9:1", "super9", "GALLETA FRAC CLASICA 110GR", None))
    assert g["9:1"] == g["j:1"] == g["s:1"]


def test_price_outlier_leaves_alone():
    from radar.matcher import price_outliers
    def p(price, *a, **k):
        return {**row(*a, **k), "price": price}
    a = p(2000, "j:1", "jumbo", "Mayonesa Kraft Frasco 394 g", "Kraft", ean="7801111111111")
    b = p(2200, "s:1", "santaisabel", "Mayonesa Kraft Receta Casera 394 g", "Kraft", ean="7801111111111")
    c = p(900, "9:1", "super9", "MAYONESA KRAFT 394 GR FRASCO", None)
    assert price_outliers([a, b, c], "nombre") == set()                    # mismo nombre que Jumbo: oferta real
    c["name"] = "MAYONESA KRAFT RICA 394 GR"
    assert price_outliers([a, b, c], "nombre") == {"9:1"}                  # dudoso: sale solo
    a["price"] = 9000
    assert price_outliers([a, b, c], "nombre") == {"j:1", "s:1", "9:1"}


@pytest.mark.parametrize("s9,store_name,brand", [
    # revisados a mano (radar/super9_names.py)
    ("LECHE CONDENENSADA 397G.NESTLE", "Leche Condensada Nestlé Azucarada Tarro 397 g", "Nestlé"),
    ("PISCO ALTO DEL CARMEN 1LT 35GL", "Pisco Alto del Carmen Especial 35° Botella 1 L", "Alto Del Carmen"),
    ("WHISKY JOHNNIE WALKER 40 ETIQUETA ROJA 750 CC", "Whisky Red Label 40° Botella 750 ml Johnnie Walker", "Johnnie Walker"),
    ("AXE DEO STI EPIC FRESH 45GR", "Desodorante Barra Axe Epic Fresh 45 g", "Axe"),
    ("MERMELADA MORA ENLINEA 350 G", "Mermelada En Línea Sin Azúcar Mora Doypack 350 g", "En Línea"),
    ("CERVEZA CRISTAL VNR 650CC", "Cerveza Cristal lager botella 650 cc", "Cristal Cerveza"),
    ("INCA KOLA PET 3 L.", "Bebida Inca Kola 3 L", "Inca Kola"),
    ("PASTA DENTAL TRIPLE ACIÓN EXTRA-BLANCURA 3X75ML COLGATE", "Pasta dental Colgate triple acción extra blanco 3 un de 75 ml", "Colgate"),
    ("VINO TORO DE PIEDRA SYRAH CABERNET 14.5GL 750 ML", "Vino Toro de Piedra Gran Reserva Syrah Cabernet Sauvignon 750 cc", "Toro de Piedra"),
    ("JABON LE SANCY ACEITE ALMENDRAS 3X90G", "Pack Jabón en barra Le Sancy aceite de almendras 3 un de 90 g", "Le Sancy"),
    ("ATUN LOMITOS FINAS HIERBAS ROBINSON CRUSOE 140G/91DR",
     "Atún Lomitos en Agua con Finas Hierbas 91 g drenado, 140 g neto", "Robinson Crusoe"),
])
def test_super9_reviewed_by_hand(s9, store_name, brand):
    assert "9:1" in _pairs(row("j:1", "jumbo", store_name, brand), row("9:1", "super9", s9, None))


def test_reviewed_names_have_size_and_do_not_shadow():
    from radar.super9_names import canonical
    from radar.units import parse_content
    assert parse_content(canonical("TE CLUB ORIGINAL 100B")).amount == 100
    assert parse_content(canonical("MAGISTRAL ULTRA LIMON 500M")).amount == 500
    assert canonical("ARROZ HOMAR G2 1K") == "ARROZ HOMAR G2 1K"


def test_wrong_barcode_does_not_join_unrelated_products():
    # caso real de aCuenta: un set de platos con el código de un aceite
    e = "7801111111111"
    g = _pairs(row("a:1", "acuenta", "Set de 6 Platos de Colores", "The Baby Nation", ean=e),
               row("j:1", "jumbo", "Aceite de Maravilla Natura 900 ml", "Natura", ean=e),
               row("s:1", "santaisabel", "Aceite Natura Maravilla 900 ml", "Natura", ean=e))
    assert "a:1" not in g and g["j:1"] == g["s:1"]


JUMBO_TORO = ("Vino Toro de Piedra Carmenere 14° 750 cc", "Toro de Piedra")
S9_TORO = "VINO TORO DE PIEDRA CARMENERE 14.5GL 750 ML"


def test_different_barcode_beats_same_name():
    # confirmado por Diego con las etiquetas: el de Jumbo es "Edición Limitada"
    j = row("j:1", "jumbo", *JUMBO_TORO, ean="7802940000019")
    assert not _pairs(j, row("9:1", "super9", S9_TORO, None, ean="7802940001795"))
    # el tercero sin código no puede hacer de puente
    s = row("s:1", "santaisabel", *JUMBO_TORO)
    g, _ = group_products([j, s, row("9:1", "super9", S9_TORO, None, ean="7802940001795")])
    assert g.get("9:1") is None or g.get("9:1") != g.get("j:1")


def test_different_degrees_with_big_price_gap():
    from radar.matcher import price_outliers
    j = {**row("j:1", "jumbo", *JUMBO_TORO), "price": 16490}
    s9 = {**row("9:1", "super9", S9_TORO, None), "price": 6990}
    assert price_outliers([j, s9], "nombre") == {"j:1", "9:1"}
    j["price"] = 7990                                   # diferencia normal: la graduación varía por cosecha
    assert price_outliers([j, s9], "nombre") == set()


def test_same_barcode_matches_without_similar_name():
    g, method = group_products([
        row("u:1", "unimarc", "Vino Requingua Toro de Piedra gran reserva carmenere 750 cc", "Toro De Piedra", ean="7802940001795"),
        row("9:1", "super9", S9_TORO, None, ean="7802940001795")])
    assert g["9:1"] == g["u:1"] and method[g["9:1"]] == "ean"


def test_same_barcode_and_name_allows_big_discount():
    from radar.matcher import price_outliers
    # caso real: mismo código y mismo nombre, $998 frente a $3.750
    s = {**row("s:1", "santaisabel", "Desodorante Barra Axe Epic Fresh 45 g", "Axe", ean="75076221"), "price": 3750}
    x = {**row("9:1", "super9", "AXE DEO STI EPIC FRESH 45GR", None, ean="75076221"), "price": 998}
    assert price_outliers([s, x], "ean") == set()
    x["price"] = 500                                    # más de 4 veces: no es creíble
    assert price_outliers([s, x], "ean") == {"s:1", "9:1"}


def test_toothbrush_barcode_loaded_on_toothpaste():
    assert not _pairs(
        row("a:1", "acuenta", "Cepillo de Dientes Pepsodent Triple Defense Suave", "Pepsodent", ean="7805000321622"),
        row("9:1", "super9", "CREMA DENTAL PEPSODENT TRIPLE ACCION DEFENSE", None, ean="7805000321622"))


@pytest.mark.parametrize("s9,others,out", [
    # casos reales con el mismo código de barras (31-12-2026)
    (("PALMITO RODAJA ESMERALDA 400G/220G DR", 990),
     [("acuenta", "Palmitos Rodajas 400 Neto -Denado 220 Esmeralda", 2150),
      ("jumbo", "Palmitos en Rodajas Esmeralda 220 g drenado", 2790)], set()),
    (("LIMPIADOR CREMA BIODEGRADABLEX 750G VTX", 998),                     # aCuenta usa el código en 500 ml
     [("acuenta", "Limpiador En Crema Bio Original 500 ml Virutex", 1000),
      ("alvi", "Limpiador crema Virutex biodegradable 750 gr", 2950)], {"acuenta:1"}),
    (("MAGISTRAL ULTRA LIMON 500M", 2490),                                 # pack de 2: no es lo mismo
     [("jumbo", "Pack 2 un. Lavalozas Magistral 500 ml", 7490)], {"super9:1", "jumbo:1"}),
])
def test_super9_same_barcode_big_gap(s9, others, out):
    from radar.matcher import price_outliers
    rows = [{**row(f"{st}:1", st, n, None if st == "super9" else "Marca", ean="7802940001795"), "price": p}
            for st, n, p in [("super9", *s9), *others]]
    assert price_outliers(rows, "ean") == out
