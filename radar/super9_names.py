"""Nombres del Súper El 9 revisados A MANO contra las otras cadenas (30-12-2026).

Su tienda solo publica el nombre, a veces cortado, abreviado o con errores ("LECHE CONDENENSADA",
"100B", "500M"). Aquí se reescriben SOLO los que se comprobó que son el mismo producto que en otra
cadena, tal como lo escribe esa cadena. Ante la duda no se agrega: mejor sin comparar que mal comparado.
Para ampliar la lista, mirar AUDIT-S9-MISS en el registro de la ventana.
"""
from __future__ import annotations

import re

# medidas cortadas o pegadas
_SIZES = [
    (r"\b(\d+)\s*B(?:OLSAS|OLSITAS)?$", r"\1 un"),          # TE CLUB ORIGINAL 100B
    (r"\b(\d+)\s*(?:BOLSAS|BOLSITAS)\b", r"\1 un"),         # 100BOLSAS / 100 BOLSITAS
    (r"\b(\d{3})M$", r"\1 ml"),                             # MAGISTRAL ULTRA LIMON 500M
    (r"\b750C$", "750 cc"),
    (r"\b6\s*MM\s+1$", "6mm 1 kg"),                         # LENTEJAS BONANZA 6MM 1
]
# comienzo del nombre en Super9 -> nombre en las otras cadenas (el tamaño del original se conserva)
_SAME = {
    "SOFT SUAVIZANTE DILUIDO CLASICO": "Suavizante Líquido Soft Classic",
    "SALSA PASSATA 700GR TALLIANI": "Salsa de tomate Talliani passata natural",
    "RINSO POLVO LIRIOS Y ROSAS": "Detergente en Polvo Rinso Lirios y Rosas",
    "RAFF COCOA": "Saborizante Cocoa Raff chocolate",
    "PISCO ALTO DEL CARMEN 1LT 35GL": "Pisco Alto del Carmen Especial",
    "PAPAS FRITAS FLOW BUKA": "Papas fritas flow Buka corte americano",
    "LECHE CONDENENSADA 397G.NESTLE": "Leche Condensada Nestlé",
    "HARINA CON POLVO 1KG EL PERAL": "Harina con polvos de hornear Molino El Peral",
    "GOMITAS GOMELA OSOS": "Gomitas gomela Colombina osos",
    "DETERGENTE BIO FRESCURA 800G BOLSA": "Detergente en polvo Bio frescura",
    "DRIVE EXPERT LIQ": "Detergente Líquido Drive Expert Concentrado",
    "DIP UNTABLE YOG.CIBOULETTE BUKA": "Untable yogurt ciboulette Buka",
    "DETERGENTE LIQUIDO ARIEL DOWNY": "Detergente líquido Ariel toque de downy",
    "CORONA EXTRA LN PACK": "Pack Cerveza Corona extra",
    "INCA KOLA PET": "Bebida Inca Kola",
    "CERVEZA CRISTAL VNR": "Cristal Cerveza lager",
    "CABELLITOS TALLIANI": "Cabellitos de Ángel Talliani",
    "BARQUILLO OBSESION CREMA MANI COSTA": "Galletas Obsesión Maní Costa",
    "BARQUILLO OBSESION CHOCOLANTE MENTA COSTA": "Galletas Obsesión Menta Costa",
    "BARON LACROIX MOSCATO": "Espumante Baron Lacroix Moscato",
    "BARON LACROIX DEMI-SEC": "Espumante Undurraga Baron Lacroix Demisec",
    "AZUCAR IANSA": "Azúcar granulada Iansa",
    "AXE DEO STI EPIC FRESH": "Desodorante Barra Axe Epic Fresh",
    "ATUN LOMITOS FINAS HIERBAS ROBINSON CRUSOE": "Atún Lomitos en Agua con Finas Hierbas Robinson Crusoe",
    "APEROL 750ML 11 APERITIVO": "Licor Aperol Aperitivo",
    "MERMELADA MORA ENLINEA": "Mermelada En Línea Sin Azúcar Mora",
    "MERMELADA DAMASCO ENLINEA": "Mermelada En Línea Sin Azúcar Damasco",
    "MERMELADA DURAZNO ENLINEA": "Mermelada En Línea Sin Azúcar Durazno",
    "MERMELADA FRUTILLA ENLINEA": "Mermelada En Línea Sin Azúcar Frutilla",
    "CERVEZA ODISSEA PINK": "Cerveza Odissea Pink Ale",
    "GALLETA OREO SIXM PACK 6 UNIDADES FRESA": "Galletas Dulces Oreo Sabor Frutilla Pack 6 un. 36 g",
    "CHOCOLATE GOLDEN NUSS": "Chocolate Ambrosoli Golden Nuss Costa",
    "PASTA DENTAL TRIPLE ACIÓN EXTRA-BLANCURA": "Pasta dental Colgate triple acción extra blanco",
    "CREMA DENTAL PEPSODENT CD TRIPLE 3 X 90": "Pack Pasta dental Pepsodent triple",
    "CAFE MARLEY WAKE UP & LIVE GUAT": "Café Marley Coffee Wakeup & Live Guatemala",
    "CAFE LIOF MARLEY WAKE UP & LIVE": "Café Liofilizado Marley Coffee Wake Up & Live",
    "QUIX LAVA VAJILLAS LIMON": "Lavaloza Líquido Quix Limón Recarga",
    "WHISKY JOHNNIE WALKER 40 ETIQUETA ROJA": "Whisky Red Label Johnnie Walker",
    "VINO CABERNET SAUVIGNON ALIWEN": "Vino Undurraga Aliwen Reserva Cabernet Sauvignon",
    "VINO CABERNET SAUVIGNON CARMENERE ALIWEN": "Vino Undurraga Aliwen cabernet-carmenere",
    "VINO TORO DE PIEDRA SYRAH CABERNET": "Vino Toro de Piedra Gran Reserva Syrah Cabernet Sauvignon",
    "VIENESAS TRADICIONAL 20 UNIDADES LA ESPAÑOLA": "Vienesa La Española 20 un",
    "PEPSODENT CD SENS EXP WHITENING": "Pasta Dental Pepsodent Sensitive Expert Whitening",
    "SCORE BUBBLE GUM": "Bebida Energética Score Bubblegum",
    "COCA COLA 3LT DESECHABLE": "Bebida Coca-Cola Original",
    "CERVEZ CUSQUEÑA 5 620ML": "Cerveza Cusqueña Golden Lager",
    "GALLETA TRITON VAINILLA": "Tripack galleta Triton sabor vainilla",
    "ORLY CHOCOLATE CHIRIMOYA": "Chocolate de Leche Orly Relleno Sabor Chirimoya Alegre",
    "JABON LE SANCY ACEITE ALMENDRAS": "Pack Jabón en barra Le Sancy aceite de almendras",
}
_KEYS = sorted(_SAME, key=len, reverse=True)
_PACK = re.compile(r"\b\d+\s*[xX]\s*\d+(?:[.,]\d+)?\s*(?:G|GR|GRS|ML|CC)\b", re.I)
_SIZE = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:KG|K|GR|GRS|G|ML|CC|LTS|LT|L)\b", re.I)


def canonical(name: str) -> str:
    """Nombre con que comparar un producto del Súper El 9 (el que se muestra no cambia)."""
    n = " ".join((name or "").split())
    for rx, to in _SIZES:
        n = re.sub(rx, to, n, flags=re.I)
    n = re.sub(r"\bCLASIC\.FAM\b", "", n)     # línea base de Doña Dominga: las demás solo ponen la cepa
    up = " ".join((name or "").upper().split())
    for k in _KEYS:
        if up.startswith(k):
            to = _SAME[k]
            if _SIZE.search(to):
                return to
            m = _PACK.search(n) or _SIZE.search(n)
            return f"{to} {m.group()}" if m else to
    return n
