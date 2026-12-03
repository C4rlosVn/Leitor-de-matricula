"""Geodésia sem dependências nativas: UTM (série de Krüger, precisão milimétrica) e conversão de datum
para SIRGAS 2000 por translação geocêntrica com os parâmetros oficiais do IBGE.

SIRGAS 2000 e WGS 84 (G1150+) coincidem em nível centimétrico; para visualização em mapa são tratados como iguais."""
import math

ELIPSOIDES = {
    "GRS80": (6378137.0, 1 / 298.257222101),
    "WGS84": (6378137.0, 1 / 298.257223563),
    "GRS67": (6378160.0, 1 / 298.25),        # SAD 69 (Elipsoide de Referência 1967)
    "HAYFORD": (6378388.0, 1 / 297.0),       # Córrego Alegre (Internacional 1924)
}

# datum: (elipsoide, (dX, dY, dZ) para SIRGAS 2000, descrição da precisão, EPSG UTM sul base)
DATUMS = {
    "SIRGAS2000": ("GRS80", (0.0, 0.0, 0.0), "exata", 31960),        # EPSG:31982 = fuso 22S
    "WGS84": ("WGS84", (0.0, 0.0, 0.0), "≈ centimétrica", 32700),    # EPSG:32722
    "SAD69": ("GRS67", (-67.35, 3.88, -38.22), "≈ 1 a 5 m (parâmetros IBGE, R.PR 1/2005)", 29170),  # EPSG:29192 (SAD69 96: 5532x)
    "CORREGO_ALEGRE": ("HAYFORD", (-206.05, 168.28, -3.82), "≈ 1 a 5 m (parâmetros IBGE)", 22500),  # EPSG:22522
}
NOME_DATUM = {"SIRGAS2000": "SIRGAS 2000", "WGS84": "WGS 84", "SAD69": "SAD 69", "CORREGO_ALEGRE": "Córrego Alegre"}


def epsg_utm(datum, fuso, sul=True):
    base = DATUMS[datum][3]
    if datum == "SIRGAS2000":
        return 31960 + fuso if sul else 31954 + fuso  # 31982 = 22S
    if datum == "WGS84":
        return (32700 if sul else 32600) + fuso
    if datum == "SAD69":
        return 29170 + fuso if sul else 29160 + fuso
    if datum == "CORREGO_ALEGRE":
        return 22500 + fuso
    return base + fuso


def _consts(a, f):
    n = f / (2 - f)
    A = a / (1 + n) * (1 + n ** 2 / 4 + n ** 4 / 64)
    alpha = (n / 2 - 2 / 3 * n ** 2 + 5 / 16 * n ** 3, 13 / 48 * n ** 2 - 3 / 5 * n ** 3, 61 / 240 * n ** 3)
    beta = (n / 2 - 2 / 3 * n ** 2 + 37 / 96 * n ** 3, 1 / 48 * n ** 2 + 1 / 15 * n ** 3, 17 / 480 * n ** 3)
    delta = (2 * n - 2 / 3 * n ** 2 - 2 * n ** 3, 7 / 3 * n ** 2 - 8 / 5 * n ** 3, 56 / 15 * n ** 3)
    return n, A, alpha, beta, delta


K0, E0 = 0.9996, 500000.0


def utm_para_geo(E, N, fuso, sul=True, elipsoide="GRS80"):
    a, f = ELIPSOIDES[elipsoide]
    n, A, alpha, beta, delta = _consts(a, f)
    N0 = 10000000.0 if sul else 0.0
    xi = (N - N0) / (K0 * A)
    eta = (E - E0) / (K0 * A)
    xi_p = xi - sum(beta[j] * math.sin(2 * (j + 1) * xi) * math.cosh(2 * (j + 1) * eta) for j in range(3))
    eta_p = eta - sum(beta[j] * math.cos(2 * (j + 1) * xi) * math.sinh(2 * (j + 1) * eta) for j in range(3))
    chi = math.asin(math.sin(xi_p) / math.cosh(eta_p))
    phi = chi + sum(delta[j] * math.sin(2 * (j + 1) * chi) for j in range(3))
    lam0 = math.radians(fuso * 6 - 183)
    lam = lam0 + math.atan2(math.sinh(eta_p), math.cos(xi_p))
    return math.degrees(phi), math.degrees(lam)


def geo_para_utm(lat, lon, fuso=None, elipsoide="GRS80"):
    a, f = ELIPSOIDES[elipsoide]
    n, A, alpha, beta, delta = _consts(a, f)
    if fuso is None:
        fuso = int((lon + 180) // 6) + 1
    sul = lat < 0
    N0 = 10000000.0 if sul else 0.0
    phi = math.radians(lat)
    dlam = math.radians(lon - (fuso * 6 - 183))
    k = 2 * math.sqrt(n) / (1 + n)
    t = math.sinh(math.atanh(math.sin(phi)) - k * math.atanh(k * math.sin(phi)))
    xi_p = math.atan2(t, math.cos(dlam))
    eta_p = math.atanh(math.sin(dlam) / math.sqrt(1 + t * t))
    E = E0 + K0 * A * (eta_p + sum(alpha[j] * math.cos(2 * (j + 1) * xi_p) * math.sinh(2 * (j + 1) * eta_p) for j in range(3)))
    N = N0 + K0 * A * (xi_p + sum(alpha[j] * math.sin(2 * (j + 1) * xi_p) * math.cosh(2 * (j + 1) * eta_p) for j in range(3)))
    return E, N, fuso, sul


def _geo_ecef(lat, lon, h, a, f):
    e2 = f * (2 - f)
    p, l = math.radians(lat), math.radians(lon)
    Nn = a / math.sqrt(1 - e2 * math.sin(p) ** 2)
    return ((Nn + h) * math.cos(p) * math.cos(l), (Nn + h) * math.cos(p) * math.sin(l), (Nn * (1 - e2) + h) * math.sin(p))


def _ecef_geo(X, Y, Z, a, f):
    e2 = f * (2 - f)
    lon = math.atan2(Y, X)
    p = math.hypot(X, Y)
    lat = math.atan2(Z, p * (1 - e2))
    for _ in range(8):
        Nn = a / math.sqrt(1 - e2 * math.sin(lat) ** 2)
        h = p / math.cos(lat) - Nn
        lat = math.atan2(Z, p * (1 - e2 * Nn / (Nn + h)))
    return math.degrees(lat), math.degrees(lon)


def para_sirgas(lat, lon, datum):
    """Converte coordenadas geográficas de um datum para SIRGAS 2000 (≈ WGS 84)."""
    if datum in ("SIRGAS2000", "WGS84"):
        return lat, lon
    elip, (dx, dy, dz), _, _ = DATUMS[datum]
    a, f = ELIPSOIDES[elip]
    X, Y, Z = _geo_ecef(lat, lon, 0.0, a, f)
    a2, f2 = ELIPSOIDES["GRS80"]
    return _ecef_geo(X + dx, Y + dy, Z + dz, a2, f2)


def utm_para_wgs84(E, N, fuso, datum, sul=True):
    elip = DATUMS[datum][0]
    lat, lon = utm_para_geo(E, N, fuso, sul, elip)
    return para_sirgas(lat, lon, datum)


def fator_escala(E):
    """Fator de escala UTM aproximado na abscissa E (para informar a distorção de área)."""
    x = (E - E0) / 6378137.0
    return K0 * (1 + x * x / 2)
