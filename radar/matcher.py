"""Agrupa el MISMO producto entre cadenas.

Prioridad: 1) EAN (incluye EAN alternativos); 2) marca + contenido neto normalizado + pack
+ nombre muy parecido; 3) sin match, no se compara (mejor no comparar que comparar mal).

Reglas anti-error del match por nombre:
- misma marca (normalizada) y mismo contenido total y pack exactos;
- palabras "de variante" (light, zero, sin azúcar, sabores, tallas, colores…) deben coincidir;
- similitud de palabras significativas ≥ 0,6;
- nunca dos productos de la misma cadena en un grupo;
- no se mezclan granel (x kg) ni formatos muestra/mini/viaje.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher

from .super9_names import canonical
from .units import is_small_format, parse_content

STOP = set("""
de del la las el los y con sin en para por al a x un una unid unidad unidades pack paquete
botella botellas desechable lata latas bolsa bolsas caja cajas doypack frasco tarro
sachet sobre bandeja envase pote vidrio pet tetra tetrapak display formato familiar
original clasico clasica tradicional nuevo nueva oferta promo cl chile mas
congelado congelada congelados congeladas cong envasado envasada liquido liquida sabor pouch granulado
porcion porciones aprox vnr dp bot drenado neto
g gr grs gramos kg kgs kilo kilos ml cc lt lts l litro litros cm3 mg
""".split())

# Palabras que distinguen variantes: si difieren entre dos nombres, NO es el mismo producto.
VARIANT = set("""
light zero diet sin azucar endulzado descremada descremado semidescremada semidescremado entera entero
deslactosada deslactosado lactosa integral blanco blanca negro negra tinto rosado rose espumante
frutilla fresa chocolate vainilla manjar naranja limon pina mango durazno manzana pera uva frambuesa
cereza mora maracuya platano coco menta tropical berries citrus ciruela kiwi sandia melon guinda
original picante natural ahumado ajo merken pimienta queso tomate pollo carne vacuno cerdo pavo atun
rn p m g xg xxg xxxg talla etapa recien nacido rizos liso grasa seco sensible anticaspa hombre mujer
nino nina bebe kids adulto senior cachorro gato perro pequeno pequena mediano mediana grande raza
reserva gran premium syrah merlot carmenere cabernet sauvignon chardonnay malbec cuvee especial seleccion
selection estate barrica icono limited edicion
zerolacto lavanda eucaliptus eucalipto floral citrico citrus bosque aloe vera talco primavera marina
fresh pino canela flores manzanilla avena karite rosas jazmin sandalo
gas mineral saborizada
pomelo lima toronja arandano arandanos granada guayaba papaya higo damasco membrillo nuez almendra avellana
mani caramelo cafe moka mocha capuccino cookies cranberry blueberry strawberry vanilla lemon orange apple
pistacho chirimoya lucuma tutti frutti frutos rojos multifruta jengibre hierbabuena cola
extra ultra plus max mega clinical sport intense intenso suave fuerte xl xxl invisible
castrado castrados esterilizado esterilizados medianos grandes pequenos controlados
retornable salsa gelatina pate souffle terrine trozos pure mousse
""".split())
def _singular(t: str) -> str:
    """"galletas" = "galleta", "tiritas" = "tirita"."""
    return t[:-1] if len(t) > 4 and t.endswith("s") and not t.endswith("ss") else t


# Palabras que pueden sobrar en un solo nombre sin cambiar el producto (auditadas con datos reales
# de la nube: AUDIT-EXTRA). Cualquier otra palabra de más deja el par SIN comparar.
HARMLESS = set("""
hornear cocina ropa concentrado tetrapack tetra aceite pierna desinfectante soya sucedaneo
barra snack antitranspirante antitraspirante fijador mug liofilizado polvo fritas laminado sopa
exoticos pro hidrata smooth cassata white matic crema bebida jugo galletas galleta detergente
shampoo acondicionador desodorante spray limpiador jabon pasta dental cafe instantaneo granulado
vino licor helado postre papas fideos instantaneos alimento humedo seco gato perro adulto
ambiental liquido gel pote tarro bolsa botella lata caja frasco pouch sachet premio
""".split())
HARMLESS |= {_singular(w) for w in HARMLESS}
# Tipo de producto que una cadena escribe y otra no ("COCA COLA ZERO 3LT" / "Bebida Coca-Cola Zero 3 L"):
# lo único que se acepta de más cuando el nombre es muy corto.
SPECIES = {"perro", "gato"}
TYPE_ONLY = {"bebida", "snack", "premio", "alimento", "galleta", "pasta", "fideo", "jugo"}
# sin "gas" con y sin gas distintos: "con gas" vs "sin gas" se detecta por el par
_SIN = re.compile(r"\bsin\s+(azucar|gas|lactosa|sal|alcohol|gluten)\b")
_CON = re.compile(r"\bcon\s+(gas|sal|alcohol)\b")


# Misma palabra escrita distinto (Pepsodent Xtra/Extra) y abreviaturas del catálogo real de Super9
_ABBR = {"xtra": "extra", "desech": "desechable", "beb": "bebida", "dzno": "durazno", "mzna": "manzana",
         "liq": "liquido", "liof": "liofilizado", "deo": "desodorante", "polvos": "polvo",
         "limpiapisos": "limpiador", "clorogel": "cloro gel", "rigatti": "rigati", "3sab": "3 sabores",
         "3 sab": "3 sabores", "perros": "perro", "gatos": "gato",
         "dr": "drenado", "lavavajillas": "lavalozas", "lava vajillas": "lavalozas",
         "crema dental": "pasta dental"}
_ABBR_RX = re.compile(r"\b(?:" + "|".join(sorted(_ABBR, key=len, reverse=True)) + r")\b")
# graduación alcohólica: "14.5GL", "13°", "14.0% GL" (unas cadenas la ponen y otras no)
_DEGREES = re.compile(r"\d+(?:[.,]\d+)?\s*(?:°|º|%?\s*gl\b)", re.I)


def norm(s: str | None) -> str:
    s = unicodedata.normalize("NFD", (s or "").lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    s = s.replace("’", "'").replace("&", " y ")
    s = re.sub(r"[^a-z0-9%]+", " ", s.replace("'", "")).strip()
    s = re.sub(r"\b(\d+)x(\d+)", r"\1 x \2", s)   # "3X75ML" = "3 x 75 ml"
    s = re.sub(r"\b(\d+) mm\b", r"\1mm", s)   # calibre de legumbres: "6 mm" = "6MM"
    return _ABBR_RX.sub(lambda m: _ABBR[m.group()], s)


def brand_key(brand: str | None) -> str:
    b = norm(brand)
    b = re.sub(r"\b(s ?a|ltda|spa|chile|cl)\b", "", b)
    return re.sub(r"\s+", "", b)


_MEASURE = re.compile(
    r"\b\d+(?:\s\d+)?\s*(?:g|gr|grs|k|kg|kgs|kilo|kilos|mg|ml|cc|l|lt|lts|un|und|unid|u|x|cm3|m|mts|metros|hojas)\b")


# Palabras que describen el tipo de producto y que cada cadena pone o no ("JUGO SUEROX" / "Bebida
# Isotónica Suerox"). Solo se ignoran al comparar tiendas que publican únicamente el nombre, y siempre
# con la misma marca, el mismo contenido y las mismas variantes. Auditadas con AUDIT-S9-MISS.
DESCRIPTIVE = TYPE_ONLY | {"isotonica", "energetica", "hidratante", "gaseosa", "relleno", "piso", "untable",
                           "dip", "azucarada", "corbata", "huevo", "barra", "frita"}
# Variantes que cambian el producto aunque solo una cadena las escriba
_STRONG = {"light", "zero", "diet", "descremada", "semidescremada", "deslactosada", "zerolacto", "integral",
           "retornable", "reserva", "gran", "extra"}


def _core(name: str, brand: str | None) -> set[str]:
    t = tokens(name, brand) - DESCRIPTIVE
    return t - {"leche"} if "chocolate" in t else t      # "Chocolate de leche Orly" = "Orly chocolate"


def _strip_measures(n: str) -> str:
    return _MEASURE.sub(" ", n)


def tokens(name: str, brand: str | None) -> set[str]:
    # quitar solo medidas "250 g", "1 5 l", "6 x" (van en el contenido); otros números se conservan
    n = _strip_measures(norm(_DEGREES.sub(" ", name or "")))
    bt = set(norm(brand).split())
    bk = brand_key(brand)   # "CocaCola" / "Coca-Cola" -> "cocacola": quita "coca" y "cola" del nombre
    return {_singular(t) for t in n.split()
            if (t not in STOP and t not in bt and not (len(t) >= 3 and t in bk) and len(t) > 1) or t in VARIANT}


def variant_sig(name: str) -> frozenset[str]:
    # sin medidas: la "g" de "394 g" no es la talla G (y "394 GR" no la tendría)
    n = _strip_measures(norm(name))
    sig = {v for t in n.split() for v in (t if t in VARIANT else _singular(t),) if v in VARIANT}
    sig |= {f"sin_{m}" for m in _SIN.findall(n)}
    sig |= {f"con_{m}" for m in _CON.findall(n)}
    # "sin azucar" no debe contar también "azucar" suelto
    if "sin_azucar" in sig:
        sig.discard("azucar")
    return frozenset(sig - {"sin", "con"})


@dataclass(frozen=True)
class NameKey:
    brand: str
    base: str
    amount: int
    pack: int


def usable_ean(e: str | None) -> bool:
    """EAN válido para comparar entre cadenas. Los prefijos 02/04 y 2xx son de uso interno
    (productos pesables, códigos de la propia tienda): el mismo código puede ser otro producto
    en otra cadena, o el mismo producto con otra base de precio (por kg vs por unidad)."""
    if not e or not e.isdigit() or len(e) < 8:
        return False
    e13 = e.zfill(13)
    return not (e13.startswith("2") or e13.startswith("02") or e13.startswith("04"))


def name_key(name: str, brand: str | None, net_content: str | None = None) -> NameKey | None:
    if net_content and net_content.startswith("≈"):
        return None   # peso variable: el precio depende del peso real, no se compara
    b = brand_key(brand)
    if not b or len(b) < 2 or is_small_format(name):
        return None
    cn = parse_content(net_content) if net_content else None
    cm = parse_content(name)
    if cn and cm and (cn.base != cm.base or abs(cn.amount - cm.amount) > 0.02 * max(cn.amount, cm.amount)):
        return None   # el contenido declarado no calza con el del nombre (ej. peso variable): no comparar
    c = cn or cm
    if not c or c.bulk:
        return None
    return NameKey(b, c.base, int(round(c.amount)), c.pack)


def similarity(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def same_product(n1: str, b1: str | None, n2: str, b2: str | None) -> bool:
    if variant_sig(n1) != variant_sig(n2):
        return False
    a, b = tokens(n1, b1), tokens(n2, b2)
    extra = a ^ b
    if a and b and extra and (a < b or b < a):
        # un nombre contiene al otro: lo que sobra debe ser todo inofensivo
        if extra <= TYPE_ONLY or (len(extra) <= 2 and min(len(a), len(b)) >= 3 and extra <= HARMLESS):
            return True
    # como máximo UNA palabra significativa distinta por lado (ej. "Limpieza Profunda" vs
    # "Salud Completa" son productos distintos aunque compartan marca y tamaño)
    if not (similarity(a, b) >= 0.6 and len(a - b) <= 1 and len(b - a) <= 1):
        return False
    if (a - b or b - a) and min(len(a), len(b)) < 3:
        return False  # nombre demasiado genérico ("Cerveza Lata Ale"): solo vale coincidencia exacta
    if bool(a - b) != bool(b - a):
        # una palabra de más en UN solo nombre: solo si es una palabra inofensiva comprobada (describe
        # el mismo producto: "cocina", "de hornear", "concentrado"). Una palabra desconocida puede ser
        # otra línea ("Invisible", "Castrados", "Bellavista"): mejor no comparar.
        w = next(iter((a - b) or (b - a)))
        if w not in HARMLESS and not w.isdigit():
            return False
    if a - b and b - a:
        # sustitución de una palabra: solo vale si es la MISMA palabra escrita distinto
        # (yoghurt/yogurt, xtra/extra). "Next" vs "Proteína" o "Suave" vs "Medio" = otro producto.
        x, y = next(iter(a - b)), next(iter(b - a))
        return SequenceMatcher(None, x, y).ratio() >= 0.75
    return True


class _UF:
    def __init__(self):
        self.p: dict[str, str] = {}

    def find(self, x: str) -> str:
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


# Palabras que nunca valen como marca deducida (son tipos de producto, no marcas)
_NOT_BRAND = set("""
leche pan agua vino cerveza cafe te arroz azucar sal aceite harina queso jamon pollo carne
super campo casa granja mar sur norte chile chileno chilena hogar bebida jugo galleta galletas
""".split())


def _nutri_balance(r: dict) -> dict:
    """Nutri Balance es una línea de Animal Planet: unas cadenas ponen una como marca y otras la otra."""
    if brand_key(r.get("brand")) in ("animalplanet", "nutribalance", "animalplanetnutribalance") and \
            "nutribalance" in norm(f"{r.get('brand')} {r['name']}").replace(" ", ""):
        return {**r, "brand": "Nutri Balance", "name": re.sub(r"(?i)\banimal\s+planet\b", " ", r["name"])}
    return r


def _bucketize(rows: list[dict]) -> dict[NameKey, list[dict]]:
    buckets: dict[NameKey, list[dict]] = defaultdict(list)
    for r in rows:
        if r.get("marketplace"):
            continue
        for b in r.get("brands") or [r.get("brand")]:
            k = name_key(r["name"], b, r.get("net_content"))
            if k:
                buckets[k].append(r)
    return buckets


def _species(name: str) -> set[str]:
    return {_singular(t) for t in norm(name).split()} & SPECIES


def add_species(rows: list[dict]) -> list[dict]:
    """Super9 a veces no dice si es para perro o gato. Si en las otras cadenas todo lo de esa marca y
    tamaño es para el mismo animal, se da por dicho; si hay de los dos, no se compara."""
    kind: dict[str, set[str]] = defaultdict(set)
    for lst in _bucketize(rows).values():
        kinds = set().union(*(_species(r["name"]) for r in lst))
        for r in lst:
            if r.get("brands") and not _species(r["name"]):
                kind[r["key"]] |= kinds
    return [{**r, "name": f"{r['name']} {next(iter(kind[r['key']]))}"} if len(kind.get(r["key"], ())) == 1 else r
            for r in rows]


def _brand_lines(rows: list[dict]) -> dict[str, str]:
    """Palabras que en las cadenas con marca aparecen siempre con la misma: palabra -> marca."""
    seen: dict[str, set[str]] = defaultdict(set)
    stores: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        k = brand_key(r.get("brand"))
        if not k or r.get("marketplace"):
            continue
        for t in set(norm(r["name"]).split()):
            if len(t) >= 4 and t.isalpha() and t not in STOP and t not in VARIANT and t not in _NOT_BRAND:
                seen[t].add(k)
                stores[t].add(r["store"])
    return {t: next(iter(b)) for t, b in seen.items() if len(b) == 1 and len(stores[t]) >= 2}


def infer_brands(rows: list[dict]) -> list[dict]:
    """Productos sin marca (ej. Super9, que solo publica el nombre): deduce la marca buscando
    en el nombre alguna marca conocida de las otras cadenas, también si allá se escribe junta
    ("NUTRI BALANCE" / "Nutribalance"). Como un nombre puede traer dos marcas ("Costa Gretel") y
    cada cadena usa la que quiere, se guardan todas en "brands"; "brand" es la más larga.
    Las reglas estrictas del match por nombre siguen aplicando igual."""
    # una "marca" que es el nombre de la propia tienda (Shopify: "Supermercados el 9") no es marca
    rows = [{**r, "brand": None} if "supermercado" in norm(r.get("brand")) else r for r in rows]
    rows = [{**r, "name": canonical(r["name"])} if r.get("store") == "super9" and not r.get("brand") else r
            for r in rows]
    rows = [_nutri_balance(r) for r in rows]
    known: set[str] = set()
    for r in rows:
        k = brand_key(r.get("brand"))
        words = norm(r.get("brand")).split()
        if len(k) >= 3 and not all(w in STOP or w in VARIANT or w in _NOT_BRAND or w.isdigit() for w in words):
            known.add(k)
    lines = _brand_lines(rows)
    out = []
    for r in rows:
        if r.get("brand") or not known:
            out.append(r)
            continue
        w = norm(r.get("name")).split()
        found = {brand_key(" ".join(w[i:i + n])): " ".join(w[i:i + n])
                 for n in range(1, 5) for i in range(len(w) - n + 1)}
        brands = sorted((k for k in found if k in known), key=lambda k: (-len(k), k))
        # línea que solo existe en una marca ("GALLETA FRAC" -> Costa, "ORLY" -> Ambrosoli)
        extra = sorted({lines[t] for t in w if t in lines} - set(brands))
        if brands or extra:
            r = {**r, "brand": found[brands[0]] if brands else extra[0], "brands": brands + extra}
        out.append(r)
    return out


def _brand_for(x: dict, y: dict) -> str | None:
    """Marca con que comparar x frente a y: si la de x es deducida, vale cualquiera de las halladas."""
    ky = brand_key(y.get("brand"))
    return y["brand"] if ky and ky in x.get("brands", ()) else x.get("brand")


def same_core(x: dict, y: dict) -> bool:
    """Mismos nombres una vez quitado el tipo de producto (sin contar marca, envase ni orden)."""
    a, b = _core(x["name"], _brand_for(x, y)), _core(y["name"], _brand_for(y, x))
    if not a and not b:      # "INCA KOLA 3 L" / "Bebida Inca Kola 3 L": no queda más que la marca
        a, b = {"-"}, {"-"}
    return bool(a) and a == b and variant_sig(x["name"]) == variant_sig(y["name"])


def same_row(x: dict, y: dict) -> bool:
    if (x.get("brands") or y.get("brands")) and same_core(x, y):
        return True
    return same_product(x["name"], _brand_for(x, y), y["name"], _brand_for(y, x))


def _row_key(x: dict, y: dict) -> NameKey | None:
    return name_key(x["name"], _brand_for(x, y), x.get("net_content"))


def identical_names(rows: list[dict]) -> bool:
    """¿Todos los nombres de un grupo YA armado dicen lo mismo? No cuentan la marca, el envase, el
    orden ni el tipo de producto o animal que una cadena escribe y otra no."""
    rows = infer_brands(rows)
    return all(variant_sig(x["name"]) - SPECIES == variant_sig(y["name"]) - SPECIES
               and _core(x["name"], _brand_for(x, y)) - SPECIES == _core(y["name"], _brand_for(y, x)) - SPECIES
               for i, x in enumerate(rows) for y in rows[i + 1:])


def _codes(r: dict) -> set[str]:
    return {e.zfill(13) for e in {r.get("ean")} | set((r.get("alt_eans") or "").split(",")) if usable_ean(e)}


def codes_differ(x: dict, y: dict) -> bool:
    """Los dos tienen código de barras y ninguno coincide: son productos distintos."""
    a, b = _codes(x), _codes(y)
    return bool(a and b and not a & b)


def _degrees(name: str) -> set[float]:
    return {float(re.match(r"\d+(?:[.,]\d+)?", m)[0].replace(",", ".")) for m in _DEGREES.findall(name or "")}


def _same_wine(x: dict, y: dict) -> bool:
    """Grados de alcohol declarados en los dos nombres y distintos: con una gran diferencia de precio
    es otra línea (Toro de Piedra Carmenere 14° "Edición Limitada" frente al de 14,5°)."""
    a, b = _degrees(x["name"]), _degrees(y["name"])
    return not a or not b or bool(a & b)


def _related(x: dict, y: dict) -> bool:
    """Mismo código de barras, pero ¿hablan de lo mismo? Alguna cadena carga códigos equivocados (unos
    platos infantiles con el código de un aceite): sin ninguna palabra ni marca en común no se unen."""
    if _brush_vs_paste(x, y):
        return False
    kx, ky = brand_key(x.get("brand")), brand_key(y.get("brand"))
    if kx and ky and (kx in ky or ky in kx):
        return True
    a, b = (tokens(f"{r['name']} {r.get('brand') or ''}", None) for r in (x, y))
    return not a or not b or bool(a & b)


def _brush_vs_paste(x: dict, y: dict) -> bool:
    """Súper El 9 cargó el código de un cepillo Pepsodent en la pasta dental de la misma línea."""
    a, b = (set(norm(r["name"]).split()) for r in (x, y))
    paste = {"pasta", "crema"}
    return bool(("cepillo" in a and not a & paste and b & paste and "cepillo" not in b)
                or ("cepillo" in b and not b & paste and a & paste and "cepillo" not in a))


def _same_size_as_super9(rows: list[dict]) -> list[dict]:
    """Super9 y las filas con su mismo código cuyo nombre no trae ninguna cifra distinta a las suyas (ni
    pack ni otro tamaño). Super9 vende de verdad a menos de la mitad: palmitos a $990 frente a $2.790."""
    def nums(r):
        return {float(n.replace(",", ".")) for n in re.findall(r"\d+(?:[.,]\d+)?", r["name"])}
    s9 = [r for r in rows if r["store"] == "super9"]
    return s9 + [r for r in rows if r["store"] != "super9" and nums(r)
                 and any(_codes(r) & _codes(x) and nums(r) <= nums(x) for x in s9)]


def price_outliers(rows: list[dict], method: str) -> set[str]:
    """Claves que hay que sacar de un grupo porque su precio no es creíble (todas = se deshace el grupo).

    Límites entre el más caro y el más barato: 4x si los nombres dicen exactamente lo mismo; 2,5x si lo
    confirma el código de barras; 1,8x si fue por nombre. Un producto sin marca (Super9) que se pasa sale
    solo: no arrastra la comparación de las demás cadenas."""
    rows = infer_brands(rows)
    solo = [r for r in rows if r.get("brands") and method != "ean"
            and not any(_codes(r) & _codes(y) for y in rows if y is not r)]
    rest = [r for r in rows if r not in solo]

    def ratio(lst):
        ps = [r["price"] for r in lst if r["price"]]
        return max(ps) / min(ps) if ps else 1.0
    eans = [({r.get("ean")} | set((r.get("alt_eans") or "").split(","))) - {None, ""} for r in rest]
    by_code = method == "ean" or (len(eans) > 1 and bool(set.intersection(*eans)))
    if ratio(rest) > (4.0 if identical_names(rest) else 2.5 if by_code else 1.8):
        keep = _same_size_as_super9(rest) if by_code else []
        if len({r["store"] for r in keep}) > 1 and ratio(keep) <= 4.0:
            return {r["key"] for r in rows if r not in keep}
        return {r["key"] for r in rows}
    out = {r["key"] for r in solo
           if ratio(rest + [r]) > (4.0 if any(identical_names([r, y]) and _same_wine(r, y) for y in rest) else max(1.8, ratio(rest)))}
    left = [r for r in rows if r["key"] not in out]
    return out if len({r["store"] for r in left}) > 1 else {r["key"] for r in rows}


def group_products(rows: list[dict]) -> tuple[dict[str, str], dict[str, str]]:
    """rows: dicts con key, store, name, brand, ean, alt_eans, net_content, marketplace.

    Devuelve (grupo_por_key, metodo_por_grupo) donde metodo ∈ {"ean", "nombre"}.
    Solo grupos con ≥2 cadenas distintas.
    """
    rows = add_species(infer_brands(rows))
    uf = _UF()
    by_ean: dict[str, list[dict]] = defaultdict(list)
    store_of = {r["key"]: r["store"] for r in rows}
    for r in rows:
        uf.find(r["key"])
        if (r.get("net_content") or "").startswith("≈"):
            continue   # peso variable: el precio depende del peso real; ni por EAN se compara
        for e in _codes(r):
            for other in by_ean[e]:
                if _related(other, r):
                    uf.union(other["key"], r["key"])
            by_ean[e].append(r)
    ean_groups = defaultdict(set)
    for r in rows:
        ean_groups[uf.find(r["key"])].add(r["key"])
    ean_matched = {k for g in ean_groups.values() if len({store_of[x] for x in g}) > 1 for k in g}
    root_stores: dict[str, set[str]] = defaultdict(set)
    for root, g in ean_groups.items():
        root_stores[root] = {store_of[x] for x in g}

    # --- por nombre: solo para productos que el EAN no cruzó ---
    # los ya cruzados por EAN también entran: sirven de "ancla" para que un producto sin
    # EAN de otra cadena se una a su grupo (pares ancla-ancla se saltan más abajo)
    buckets = _bucketize(rows)
    name_union: set[str] = set()
    root_rows: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        root_rows[uf.find(r["key"])].append(r)

    def compatible(ga: list[dict], gb: list[dict]) -> bool:
        """Sin encadenamientos: TODO par entre ambos grupos debe ser el mismo producto
        (salvo pares que el EAN ya confirmó).

        Un producto suelto de una tienda sin marca (Super9) frente a un grupo que el EAN ya confirmó:
        basta calzar con uno, porque el código dice que los demás son el mismo aunque cada cadena lo
        escriba a su manera. Pero ninguno puede decir una variante fuerte (light, retornable…) que
        Super9 no dice, ni la mayoría cualquier otra (Lider agrega "lima limón" a la Sprite: vale)."""
        for solo, g in ((ga, gb), (gb, ga)):
            if len(solo) == 1 and solo[0].get("brands") and all(y["key"] in ean_matched for y in g):
                x = solo[0]
                if any(codes_differ(x, y) for y in g):
                    return False
                mine = variant_sig(x["name"])
                more = Counter(v for y in g for v in variant_sig(y["name"]) - mine - HARMLESS)
                return (any(_row_key(x, y) and _row_key(x, y) == _row_key(y, x) and same_row(x, y) for y in g)
                        and not any(n * 2 > len(g) or v in _STRONG or v.startswith("sin_")
                                    for v, n in more.items()))
        for x in ga:
            for y in gb:
                if x["key"] in ean_matched and y["key"] in ean_matched:
                    continue
                if (x.get("brands") or y.get("brands")) and codes_differ(x, y):
                    return False
                kx = _row_key(x, y)
                if kx is None or kx != _row_key(y, x) or not same_row(x, y):
                    return False
        return True

    for lst in buckets.values():
        if len({r["store"] for r in lst}) < 2:
            continue
        for i, a in enumerate(lst):
            best = {}
            for b in lst[i + 1:]:
                if b["store"] == a["store"]:
                    continue
                if a["key"] in ean_matched and b["key"] in ean_matched:
                    continue  # el EAN ya decidió (mismo grupo o productos distintos)
                if usable_ean(a.get("ean")) and usable_ean(b.get("ean")) and a["ean"] != b["ean"] and \
                        not ({a["ean"]} & set((b.get("alt_eans") or "").split(","))) and \
                        not ({b["ean"]} & set((a.get("alt_eans") or "").split(","))):
                    continue  # ambos tienen EAN y son distintos: son productos distintos
                if same_row(a, b):
                    s = similarity(tokens(a["name"], _brand_for(a, b)), tokens(b["name"], _brand_for(b, a)))
                    if s > best.get(b["store"], (0, None))[0]:
                        best[b["store"]] = (s, b)
            for _, b in best.values():
                ra, rb = uf.find(a["key"]), uf.find(b["key"])
                if ra == rb or root_stores[ra] & root_stores[rb]:
                    continue  # uniría dos productos de la misma cadena: se descarta
                if not compatible(root_rows[ra], root_rows[rb]):
                    continue
                uf.union(a["key"], b["key"])
                nr = uf.find(a["key"])
                root_stores[nr] = root_stores[ra] | root_stores[rb]
                root_rows[nr] = root_rows[ra] + root_rows[rb]
                name_union |= {a["key"], b["key"]}

    groups: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        groups[uf.find(r["key"])].add(r["key"])
    out, method = {}, {}
    for root, keys in groups.items():
        if len({store_of[k] for k in keys}) < 2:
            continue
        gid = min(keys)
        for k in keys:
            out[k] = gid
        method[gid] = "nombre" if keys & name_union else "ean"
    return out, method
