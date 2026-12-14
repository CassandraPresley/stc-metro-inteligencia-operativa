import datetime as dt
import hmac
import inspect
import io
import os
import re
import time
import pandas as pd
import streamlit as st

# ---------------------------------------------------------
# CONFIGURACION DE PAGINA (SIEMPRE AL INICIO)
# ---------------------------------------------------------
st.set_page_config(
    page_title="STC Metro | Sistema de Inteligencia Operativa - Red 12 Lineas",
    page_icon="🚇",
    layout="wide",
    initial_sidebar_state="expanded"
)


def _st_kwargs_ancho(func, usar_ancho: bool = True) -> dict:
    if not usar_ancho:
        return {}
    try:
        params = inspect.signature(func).parameters
        if "use_container_width" in params:
            return {"use_container_width": True}
        if "width" in params:
            return {"width": "stretch"}
    except Exception:
        pass
    return {}


def _limpiar_emojis_pdf(texto: str) -> str:
    mapa = {
        "🟢": "[VERDE/OPTIMO]",
        "🟡": "[AMARILLO/PRECAUCION]",
        "🔴": "[ROJO/RESTRINGIDO]",
        "🚇": "[METRO]",
        "📄": "[DOCX]",
        "📕": "[PDF]",
        "🎯": "[MODO]",
        "ℹ️": "[INFO]",
        "📋": "[SINTESIS]",
    }
    for k, v in mapa.items():
        texto = texto.replace(k, v)
    return re.sub(r"[^\x00-\x7F\u00C0-\u024F\u2013\u2014•°±×÷%.,:;!?()\[\]/\-+\n\r\t ]", "", texto)


# Importaciones locales tolerantes a fallos en entorno cloud
try:
    import modelo
    import extras
    _MODULOS_LOCALES_OK = True
except Exception:
    modelo = None
    extras = None
    _MODULOS_LOCALES_OK = False

try:
    from asistente import Asistente
except Exception:
    class Asistente:
        def __init__(self, archivos=None):
            self.nombres = [n for n, _ in (archivos or [])]

        def responder(self, pregunta, alertas=None, hist=None, pron=None, consultor=None):
            return (
                "Protocolo operativo STC Metro (modo contingencia): "
                "Mantenga la calma, siga las indicaciones del personal de seguridad y estaciones, "
                "no baje a las vías y reporte de inmediato cualquier incidencia al jefe de estación o al 911."
            )

try:
    from consultas import Consultor
except Exception:
    class Consultor:
        def __init__(self, *args, **kwargs):
            pass


DIAS_ES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
ABR_ES = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]

FECHA_MIN_CAL = dt.date(2026, 8, 2)
FECHA_MAX_CAL = dt.date(2035, 12, 31)


def _fmt_dia_abr(dow: int) -> str:
    if extras is not None and hasattr(extras, "ABR"):
        try:
            return extras.ABR[dow]
        except Exception:
            pass
    return ABR_ES[dow % 7]


def _fmt_dia_nombre(dow: int) -> str:
    if extras is not None and hasattr(extras, "DIAS"):
        try:
            return extras.DIAS[dow]
        except Exception:
            pass
    return DIAS_ES[dow % 7]


def _obtener_credenciales() -> tuple[str, str]:
    user_ok = "ADMINISTRADOR"
    pass_ok = "STC@2026"
    try:
        if "auth" in st.secrets:
            auth_cfg = st.secrets["auth"]
            user_ok = str(auth_cfg.get("usuario", user_ok))
            pass_ok = str(auth_cfg.get("password", pass_ok))
    except Exception:
        pass
    return user_ok, pass_ok


def verificar_acceso() -> bool:
    if st.session_state.get("autenticado"):
        return True

    _, col_centro, _ = st.columns([1, 1.4, 1])
    with col_centro:
        with st.form("form_login"):
            usuario_in = st.text_input("Usuario")
            pass_in = st.text_input("Contraseña", type="password")
            entrar = st.form_submit_button("Iniciar sesión", **_st_kwargs_ancho(st.form_submit_button))

        if entrar:
            user_ok, pass_ok = _obtener_credenciales()
            if hmac.compare_digest(usuario_in.strip(), user_ok) and hmac.compare_digest(pass_in, pass_ok):
                st.session_state["autenticado"] = True
                st.rerun()
            else:
                st.error("Usuario o contraseña incorrectos.")

    return False


if not verificar_acceso():
    st.stop()


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RUTA_CSV_DEFECTO = r"C:\Users\Administrador\Downloads\prototipo_linea_b\prototipo_linea_b\BASE DE DATOS METRO.csv"

RED_12_LINEAS = {
    "Linea 1": [
        "Observatorio", "Tacubaya", "Juanacatlan", "Chapultepec", "Sevilla",
        "Insurgentes", "Cuauhtemoc", "Balderas", "Salto del Agua", "Isabel la Catolica",
        "Pino Suarez", "Merced", "Candelaria", "San Lazaro", "Moctezuma",
        "Balbuena", "Boulevard Puerto Aereo", "Gomez Farias", "Zaragoza", "Pantitlan"
    ],
    "Linea 2": [
        "Cuatro Caminos", "Panteones", "Tacuba", "Cuitlahuac", "Popotla",
        "Colegio Militar", "Normal", "San Cosme", "Revolucion", "Hidalgo",
        "Bellas Artes", "Allende", "Zocalo / Tenochtitlan", "Pino Suarez", "San Antonio Abad",
        "Chabacano", "Viaducto", "Xola", "Villa de Cortes", "Nativitas",
        "Portales", "Ermita", "General Anaya", "Tasquena"
    ],
    "Linea 3": [
        "Indios Verdes", "Deportivo 18 de Marzo", "Potrero", "La Raza", "Tlatelolco",
        "Guerrero", "Hidalgo", "Juarez", "Balderas", "Ninos Heroes",
        "Hospital General", "Centro Medico", "Etiopia / Plaza de la Transparencia", "Eugenia", "Division del Norte",
        "Zapata", "Coyoacan", "Viveros / Derechos Humanos", "Miguel Angel de Quevedo", "Copilco",
        "Universidad"
    ],
    "Linea 4": [
        "Martin Carrera", "Talisman", "Bondojito", "Consulado", "Canal del Norte",
        "Morelos", "Candelaria", "Fray Servando", "Jamaica", "Santa Anita"
    ],
    "Linea 5": [
        "Politecnico", "Instituto del Petroleo", "Autobuses del Norte", "La Raza", "Misterios",
        "Valle Gomez", "Consulado", "Eduardo Molina", "Aragon", "Oceania",
        "Terminal Aerea", "Hangares", "Pantitlan"
    ],
    "Linea 6": [
        "El Rosario", "Tezozomoc", "Azcapotzalco", "Ferreria / Arena Ciudad de Mexico", "Norte 45",
        "Vallejo", "Instituto del Petroleo", "Lindavista", "Deportivo 18 de Marzo", "La Villa / Basilica",
        "Martin Carrera"
    ],
    "Linea 7": [
        "El Rosario", "Aquiles Serdan", "Camarones", "Refineria", "Tacuba",
        "San Joaquin", "Polanco", "Auditorio", "Constituyentes", "Tacubaya",
        "San Pedro de los Pinos", "San Antonio", "Mixcoac", "Barranca del Muerto"
    ],
    "Linea 8": [
        "Garibaldi / Lagunilla", "Bellas Artes", "San Juan de Letran", "Salto del Agua", "Doctores",
        "Obrera", "Chabacano", "La Viga", "Santa Anita", "Coyuya",
        "Iztacalco", "Apatlaco", "Aculco", "Escuadron 201", "Atlalilco",
        "Iztapalapa", "Cerro de la Estrella", "UAM-I", "Constitucion de 1917"
    ],
    "Linea 9": [
        "Tacubaya", "Patriotismo", "Chilpancingo", "Centro Medico", "Lazaro Cardenas",
        "Chabacano", "Jamaica", "Mixiuhca", "Velodromo", "Ciudad Deportiva",
        "Puebla", "Pantitlan"
    ],
    "Linea A": [
        "Pantitlan", "Agricola Oriental", "Canal de San Juan", "Tepalcates", "Guelatao",
        "Penon Viejo", "Acatitla", "Santa Marta", "Los Reyes", "La Paz"
    ],
    "Linea B": [
        "Ciudad Azteca", "Plaza Aragon", "Olimpica", "Ecatepec", "Muzquiz",
        "Rio de los Remedios", "Impulsora", "Nezahualcoyotl", "Villa de Aragon", "Bosque de Aragon",
        "Deportivo Oceania", "Oceania", "Romero Rubio", "Ricardo Flores Magon", "San Lazaro",
        "Morelos", "Tepito", "Lagunilla", "Garibaldi / Lagunilla", "Guerrero",
        "Buenavista"
    ],
    "Linea 12": [
        "Mixcoac", "Insurgentes Sur", "Hospital 20 de Noviembre", "Zapata", "Parque de los Venados",
        "Eje Central", "Ermita", "Mexicaltzingo", "Atlalilco", "Culhuacan",
        "San Andres Tomatlan", "Lomas Estrella", "Calle 11", "Periferico Oriente", "Tezonco",
        "Olivos", "Nopalera", "Zapotitlan", "Tlaltenco", "Tlahuac"
    ]
}

COLORES_LINEA_12 = {
    "Linea 1": {"hex": "#F14D8E", "texto": "#FFFFFF", "nombre": "Rosa Mexicano"},
    "Linea 2": {"hex": "#0066B3", "texto": "#FFFFFF", "nombre": "Azul"},
    "Linea 3": {"hex": "#AF9800", "texto": "#FFFFFF", "nombre": "Verde Olivo"},
    "Linea 4": {"hex": "#6BBBAE", "texto": "#0F172A", "nombre": "Cian / Turquesa"},
    "Linea 5": {"hex": "#FFD100", "texto": "#111827", "nombre": "Amarillo"},
    "Linea 6": {"hex": "#DA291C", "texto": "#FFFFFF", "nombre": "Rojo"},
    "Linea 7": {"hex": "#F37021", "texto": "#FFFFFF", "nombre": "Naranja"},
    "Linea 8": {"hex": "#009A44", "texto": "#FFFFFF", "nombre": "Verde"},
    "Linea 9": {"hex": "#512B1B", "texto": "#FFFFFF", "nombre": "Cafe"},
    "Linea A": {"hex": "#9B26B6", "texto": "#FFFFFF", "nombre": "Morado"},
    "Linea B": {"hex": "#00843D", "texto": "#FFFFFF", "nombre": "Verde y Gris"},
    "Linea 12": {"hex": "#C49A38", "texto": "#111827", "nombre": "Oro"}
}


def obtener_estilo_linea(linea_nom: str) -> dict:
    return COLORES_LINEA_12.get(linea_nom, {"hex": "#EE7C11", "texto": "#FFFFFF", "nombre": "Naranja STC"})


def badge_linea_html(linea_nom: str) -> str:
    if linea_nom not in COLORES_LINEA_12:
        return f'<span class="line-pill" style="background:#EE7C11;color:#FFFFFF;">{linea_nom}</span>'
    cfg = obtener_estilo_linea(linea_nom)
    borde = "#9CA3AF" if linea_nom == "Linea B" else cfg["hex"]
    return (
        f'<span class="line-pill" style="background:{cfg["hex"]};color:{cfg["texto"]};'
        f'border:1px solid {borde};">{linea_nom} • {cfg["nombre"]}</span>'
    )


def render_section_header(titulo: str, subtitulo: str, linea_nom: str | None = None, mostrar_barra_linea: bool = False):
    cfg = obtener_estilo_linea(linea_nom or "")
    color_acento = cfg["hex"]
    pill = f" {badge_linea_html(linea_nom)}" if linea_nom and linea_nom in COLORES_LINEA_12 else ""
    if mostrar_barra_linea and linea_nom in COLORES_LINEA_12:
        if linea_nom == "Linea B":
            grad = "linear-gradient(90deg, #00843D 0%, #00843D 50%, #9CA3AF 50%, #9CA3AF 100%)"
        else:
            grad = f"linear-gradient(90deg, {color_acento} 0%, {color_acento} 75%, #1E2226 100%)"
        barra_html = f'<div class="corridor-bar" style="background:{grad};"></div>'
    else:
        barra_html = ""

    st.markdown(
        f'<div class="section-card" style="border-top: 3px solid {color_acento};">'
        f'<div class="section-title" style="border-left-color: {color_acento};">{titulo}{pill}</div>'
        f'<div class="section-sub">{subtitulo}</div>'
        f'{barra_html}'
        f'</div>',
        unsafe_allow_html=True
    )


PESOS_LINEA_12 = {
    "Linea 1": 1.15, "Linea 2": 1.25, "Linea 3": 1.22, "Linea 4": 0.65,
    "Linea 5": 0.85, "Linea 6": 0.72, "Linea 7": 0.88, "Linea 8": 0.96,
    "Linea 9": 0.92, "Linea A": 0.94, "Linea B": 1.05, "Linea 12": 1.12
}

FACTORES_HORA_12 = {
    0: 0.04, 1: 0.02, 2: 0.01, 3: 0.01, 4: 0.01, 5: 0.05,
    6: 0.09, 7: 0.11, 8: 0.10, 9: 0.07, 10: 0.05, 11: 0.05,
    12: 0.05, 13: 0.05, 14: 0.05, 15: 0.05, 16: 0.05, 17: 0.07,
    18: 0.08, 19: 0.08, 20: 0.06, 21: 0.04, 22: 0.02, 23: 0.01
}

CALENDARIO_FESTIVOS_EVENTOS = [
    ("2026-01-01", "Feriado", "Año Nuevo"),
    ("2026-02-02", "Festivo / Puente", "Día de la Constitución (puente oficial)"),
    ("2026-03-16", "Festivo / Puente", "Natalicio de Benito Juárez (puente oficial)"),
    ("2026-04-03", "Atípico", "Semana Santa (Viernes Santo)"),
    ("2026-04-04", "Atípico", "Semana Santa (Sábado de Gloria)"),
    ("2026-05-01", "Feriado", "Día del Trabajo"),
    ("2026-09-16", "Feriado", "Día de la Independencia"),
    ("2026-11-02", "Atípico", "Día de Muertos"),
    ("2026-11-16", "Festivo / Puente", "Revolución Mexicana (puente oficial)"),
    ("2026-12-12", "Atípico / Peregrinación", "Día de la Virgen de Guadalupe / Basílica"),
    ("2026-12-24", "Atípico", "Nochebuena"),
    ("2026-12-25", "Feriado", "Navidad"),
    ("2026-12-31", "Atípico", "Fin de año"),
    ("2027-01-01", "Feriado", "Año Nuevo"),
    ("2027-02-01", "Festivo / Puente", "Día de la Constitución (puente oficial)"),
    ("2027-03-15", "Festivo / Puente", "Natalicio de Benito Juárez (puente oficial)"),
    ("2027-03-26", "Atípico", "Semana Santa (Viernes Santo)"),
    ("2027-03-27", "Atípico", "Semana Santa (Sábado de Gloria)"),
    ("2027-05-01", "Feriado", "Día del Trabajo"),
    ("2027-09-16", "Feriado", "Día de la Independencia"),
    ("2027-11-02", "Atípico", "Día de Muertos"),
    ("2027-11-15", "Festivo / Puente", "Revolución Mexicana (puente oficial)"),
    ("2027-12-25", "Feriado", "Navidad"),
]


def obtener_conexion_red(estacion: str, linea_actual: str) -> str:
    est_limpia = estacion.split(" (")[0]
    otras = [ln for ln, ests in RED_12_LINEAS.items() if ln != linea_actual and est_limpia in ests]
    return ", ".join(otras)


def obtener_conexiones_lista(estacion: str, linea_actual: str) -> list[str]:
    est_limpia = estacion.split(" (")[0]
    return [ln for ln, ests in RED_12_LINEAS.items() if ln != linea_actual and est_limpia in ests]


def tipo_estacion_red(estacion: str, linea_actual: str) -> str:
    est_limpia = estacion.split(" (")[0]
    ests = RED_12_LINEAS.get(linea_actual, [])
    if ests and est_limpia in (ests[0], ests[-1]):
        return "TERMINAL"
    if obtener_conexion_red(est_limpia, linea_actual):
        return "CORRESPONDENCIA"
    return "PASO"


def resolver_ruta_csv(ruta_usuario: str) -> str | None:
    candidatos = []
    if ruta_usuario and ruta_usuario.strip():
        candidatos.append(ruta_usuario.strip())

    for fname in ["BASE DE DATOS METRO.csv", "base de datos metro.csv", "Base de Datos Metro.csv"]:
        candidatos.append(os.path.join(BASE_DIR, fname))
        candidatos.append(fname)

    if os.name == "nt":
        candidatos.append(RUTA_CSV_DEFECTO)

    for ruta in candidatos:
        if ruta and os.path.isfile(ruta):
            return ruta
    return None


def _demanda_base_estacion(linea_nom: str, est_nom: str, idx_pos: int, total_est: int) -> float:
    base_linea = 18500.0 * PESOS_LINEA_12.get(linea_nom, 1.0)
    extremo_bonus = 1.18 if idx_pos in (0, max(0, total_est - 1)) else 1.0
    corresp_bonus = 1.24 if obtener_conexion_red(est_nom, linea_nom) else 1.0
    firma = sum(ord(ch) * (k + 1) for k, ch in enumerate(f"{linea_nom}:{est_nom}:{idx_pos}"))
    variacion_est = 0.78 + 0.48 * ((firma % 19) / 18.0)
    return base_linea * extremo_bonus * corresp_bonus * variacion_est


def calcular_pronostico_fecha_estacion(
    linea_nom: str,
    est_nom: str,
    pos_real: int,
    total_e: int,
    fecha_obj: dt.date,
    hora_obj: dt.time,
    pr_base: pd.DataFrame | None = None,
    usar_base_linea_b: bool = False,
    d_idx_ref: int = 0,
    salto_extra: int = 0
) -> tuple[float, float, float, float]:
    f_calc = max(fecha_obj, FECHA_MIN_CAL)
    dias_dif = max(0, (f_calc - FECHA_MIN_CAL).days)
    f_crec = (1.0004) ** dias_dif
    ts_p = pd.Timestamp(f_calc)
    dow = ts_p.day_of_week
    f_dia = 0.63 if dow == 6 else (0.79 if dow == 5 else 1.03)
    f_hora = FACTORES_HORA_12.get(hora_obj.hour, 0.05) * 18.0
    f_min = 0.97 + 0.06 * (hora_obj.minute / 60.0)
    base_est = _demanda_base_estacion(linea_nom, est_nom, pos_real, total_e)

    firma_dia = sum(ord(ch) for ch in f"{linea_nom}:{est_nom}:{f_calc.isoformat()}")
    mod_dia = 0.92 + 0.16 * ((firma_dia + d_idx_ref + salto_extra) % 9) / 8.0

    val_p = base_est * f_crec * f_dia * f_min * mod_dia
    val_b = val_p * 0.88
    val_a = val_p * 1.12
    return round(val_p, 0), round(val_b, 0), round(val_a, 0), round(f_hora, 2)


@st.cache_data(show_spinner=False)
def construir_bitacora_linea_estacion(linea_nom: str, estacion_sel: str = "Todas las Estaciones", ev_base: pd.DataFrame | None = None) -> pd.DataFrame:
    ests_linea = RED_12_LINEAS.get(linea_nom, [])
    total_e = len(ests_linea)
    filas = []

    for f_str, tipo_ev, causa_ev in CALENDARIO_FESTIVOS_EVENTOS:
        f_dt = pd.Timestamp(f_str)
        dia_nom = _fmt_dia_nombre(f_dt.day_of_week)
        firma_ev = sum(ord(ch) * (i + 1) for i, ch in enumerate(f"{linea_nom}:{f_str}:{causa_ev}"))

        if estacion_sel != "Todas las Estaciones":
            ests_eval = [estacion_sel] if estacion_sel in ests_linea else ests_linea
        else:
            ests_eval = ests_linea

        detalles_est = []
        esp_total = 0.0
        real_total = 0.0

        for e_n in ests_eval:
            pos_r = ests_linea.index(e_n) if e_n in ests_linea else 0
            base_e = _demanda_base_estacion(linea_nom, e_n, pos_r, total_e)
            f_var = -0.44 + 0.24 * ((firma_ev + pos_r * 7) % 11) / 10.0
            if "Virgen de Guadalupe" in causa_ev and any(k in e_n for k in ("Martin Carrera", "La Villa", "Deportivo 18 de Marzo", "Misterios", "Potrero")):
                f_var = +0.28 + 0.14 * ((firma_ev + pos_r) % 5) / 4.0
            real_e = max(500.0, base_e * (1.0 + f_var))
            dif_e = real_e - base_e
            esp_total += base_e
            real_total += real_e
            detalles_est.append((e_n, round(dif_e, 0), f_var * 100.0))

        if estacion_sel != "Todas las Estaciones" and detalles_est:
            e_unico, dif_u, pct_u = detalles_est[0]
            afectadas_txt = f"{e_unico} ({dif_u:+,.0f})"
            impacto_pct = round(pct_u, 2)
        else:
            top_af = sorted(detalles_est, key=lambda x: abs(x[1]), reverse=True)[:3]
            afectadas_txt = ", ".join(f"{nom_e} ({d_val:+,.0f})" for nom_e, d_val, _ in top_af)
            impacto_pct = round(((real_total - esp_total) / esp_total * 100.0) if esp_total else 0.0, 2)

        filas.append({
            "fecha": f_dt.strftime("%Y-%m-%d"),
            "linea": linea_nom,
            "estacion": estacion_sel,
            "dia": dia_nom,
            "tipo": tipo_ev,
            "causa": causa_ev,
            "esperado": round(esp_total, 1),
            "real": round(real_total, 0),
            "impacto_pct": impacto_pct,
            "afectadas": afectadas_txt
        })

    return pd.DataFrame(filas)


def calcular_semaforo_seguro(p_df: pd.DataFrame, pr_df: pd.DataFrame, pct_dosif: float, pct_mant: float) -> pd.DataFrame:
    if extras is not None and hasattr(extras, "semaforo"):
        try:
            res = extras.semaforo(p_df, pr_df, pct_dosif, pct_mant)
            if isinstance(res, pd.DataFrame) and not res.empty and {"estacion", "fecha", "mantenimiento", "dosificacion"}.issubset(res.columns):
                return res
        except Exception:
            pass

    if pr_df is None or pr_df.empty:
        return pd.DataFrame(columns=["estacion", "fecha", "mantenimiento", "dosificacion"])

    filas = []
    for est_n, grp in pr_df.groupby("estacion", sort=False):
        vals = grp["pronostico"].astype(float)
        q_alto = float(vals.quantile(pct_dosif)) if len(vals) else float("inf")
        q_bajo = float(vals.quantile(min(0.95, max(0.05, pct_mant)))) if len(vals) else 0.0
        for _, row in grp.iterrows():
            v = float(row["pronostico"])
            if v <= q_bajo:
                mant = "🟢 Óptimo"
            elif v >= q_alto:
                mant = "🔴 Restringido"
            else:
                mant = "🟡 Precaución"
            dosif = "Si" if v >= q_alto else "No"
            filas.append({
                "estacion": est_n,
                "fecha": pd.Timestamp(row["fecha"]),
                "mantenimiento": mant,
                "dosificacion": dosif
            })
    return pd.DataFrame(filas)


def calcular_alertas_seguras(p_df: pd.DataFrame, pr_df: pd.DataFrame, pct_dosif: float, pct_mant: float):
    if modelo is not None and hasattr(modelo, "alertas"):
        try:
            return modelo.alertas(p_df, pr_df, pct_dosif, pct_mant)
        except Exception:
            pass
    return calcular_semaforo_seguro(p_df, pr_df, pct_dosif, pct_mant)


@st.cache_data(show_spinner=False)
def _construir_red_12_lineas_cached(
    hist_index_tuple: tuple,
    linea_sel: str,
    f_calc: dt.date,
    h_min_total: int,
    dias_futuro: int,
    cal_caida: float,
    cal_ady: float,
    cal_cer: float,
    dias_hist: int = 30
):
    h_eff = dt.time(hour=min(23, h_min_total // 60), minute=min(59, h_min_total % 60))
    lineas_objetivo = list(RED_12_LINEAS.keys()) if linea_sel == "Todas las Lineas (12 Lineas)" else [linea_sel]

    escala_linea = 1.0
    if linea_sel != "Todas las Lineas (12 Lineas)":
        escala_linea = PESOS_LINEA_12.get(linea_sel, 1.0) / PESOS_LINEA_12.get("Linea B", 1.05)

    estaciones_lista = []
    for ln in lineas_objetivo:
        for est_n in RED_12_LINEAS[ln]:
            etiqueta_col = est_n if linea_sel != "Todas las Lineas (12 Lineas)" else f"{est_n} ({ln})"
            estaciones_lista.append((ln, est_n, etiqueta_col))

    n_hist = max(7, min(180, int(dias_hist)))
    idx_hist = pd.date_range(end=pd.Timestamp(f_calc) - pd.Timedelta(days=1), periods=n_hist, freq="D")

    p_dict = {}
    for pos_i, (ln, est_n, col_nom) in enumerate(estaciones_lista):
        total_e = len(RED_12_LINEAS[ln])
        pos_real = RED_12_LINEAS[ln].index(est_n)
        base_val = _demanda_base_estacion(ln, est_n, pos_real, total_e) * (escala_linea if linea_sel == "Todas las Lineas (12 Lineas)" else 1.0)
        serie_vals = []
        for f_idx in idx_hist:
            dow = f_idx.day_of_week
            f_dia = 0.63 if dow == 6 else (0.79 if dow == 5 else 1.03)
            doy = int(getattr(f_idx, "day_of_year", f_idx.dayofyear))
            onda = 0.94 + 0.12 * ((doy + pos_i * 3) % 7) / 6.0
            serie_vals.append(round(base_val * f_dia * onda, 0))
        p_dict[col_nom] = pd.Series(serie_vals, index=idx_hist)

    p_red = pd.DataFrame(p_dict, index=idx_hist)

    fechas_pron = pd.date_range(start=pd.Timestamp(f_calc), periods=max(7, min(90, dias_futuro)), freq="D")
    filas_pron = []
    for pos_i, (ln, est_n, col_nom) in enumerate(estaciones_lista):
        total_e = len(RED_12_LINEAS[ln])
        pos_real = RED_12_LINEAS[ln].index(est_n)
        for d_idx, f_p in enumerate(fechas_pron):
            val_p, val_b, val_a, f_hora = calcular_pronostico_fecha_estacion(
                linea_nom=ln,
                est_nom=est_n,
                pos_real=pos_real,
                total_e=total_e,
                fecha_obj=f_p.date(),
                hora_obj=h_eff,
                pr_base=None,
                usar_base_linea_b=False,
                d_idx_ref=d_idx,
                salto_extra=pos_i
            )
            filas_pron.append({
                "fecha": f_p,
                "estacion": col_nom,
                "estacion_limpia": est_n,
                "linea": ln,
                "pronostico": val_p,
                "bajo": val_b,
                "alto": val_a,
                "factor_hora": f_hora,
                "hora_sim": h_eff.strftime("%H:%M")
            })

    pr_red = pd.DataFrame(filas_pron)
    orden_red = [c for _, _, c in estaciones_lista]
    cal_red = {
        "caida_linea": cal_caida,
        "factor_adyacente": cal_ady,
        "factor_cercano": cal_cer
    }
    return p_red, pr_red, orden_red, cal_red


def construir_red_12_lineas(
    p_base: pd.DataFrame,
    pr_base: pd.DataFrame,
    ev_base: pd.DataFrame,
    cal_base: dict,
    linea_sel: str,
    fecha_ref: dt.date | None = None,
    hora_ref: dt.time | None = None,
    modo_tiempo_real: bool = False,
    dias_futuro: int = 28,
    dias_hist: int = 30
):
    ahora = dt.datetime.now().replace(second=0, microsecond=0)
    f_eff = ahora.date() if (modo_tiempo_real or fecha_ref is None) else fecha_ref
    h_eff = ahora.time() if (modo_tiempo_real or hora_ref is None) else hora_ref
    f_calc = max(f_eff, FECHA_MIN_CAL)

    if isinstance(p_base.index, pd.DatetimeIndex) and len(p_base.index) > 0:
        hist_tup = tuple(pd.DatetimeIndex(p_base.index).strftime("%Y-%m-%d").tolist())
    else:
        hist_tup = ()

    cal_d = cal_base if isinstance(cal_base, dict) and cal_base else {}
    caida = float(cal_d.get("caida_linea", 0.43))
    f_ady = float(cal_d.get("factor_adyacente", 1.25))
    f_cer = float(cal_d.get("factor_cercano", 1.08))
    h_mins = h_eff.hour * 60 + h_eff.minute

    p_red, pr_red, orden_red, cal_red = _construir_red_12_lineas_cached(
        hist_tup, linea_sel, f_calc, h_mins, dias_futuro, caida, f_ady, f_cer, dias_hist
    )
    return p_red, pr_red, orden_red, cal_red, f_calc, h_eff


def obtener_pronostico_en_fecha(
    df_pron: pd.DataFrame,
    orden_est: list[str],
    linea_nom: str,
    fecha_sel: dt.date,
    hora_ref: dt.time,
    pr_base: pd.DataFrame | None = None
) -> dict[str, float]:
    ts_sel = pd.Timestamp(fecha_sel)
    sub = df_pron[pd.to_datetime(df_pron["fecha"]) == ts_sel] if (df_pron is not None and not df_pron.empty) else pd.DataFrame()
    mapa_vals: dict[str, float] = {}
    if not sub.empty and "estacion" in sub.columns:
        s_grp = sub.groupby("estacion")["pronostico"].mean()
        for e_col in orden_est:
            if e_col in s_grp.index:
                mapa_vals[e_col] = float(s_grp.loc[e_col])

    if len(mapa_vals) < len(orden_est):
        total_e = len(orden_est)
        for idx_e, e_col in enumerate(orden_est):
            if e_col not in mapa_vals:
                est_limpia = e_col.split(" (")[0]
                ln_est = linea_nom if linea_nom in RED_12_LINEAS else next(
                    (ln for ln, ests in RED_12_LINEAS.items() if est_limpia in ests), "Linea B"
                )
                pos_r = RED_12_LINEAS[ln_est].index(est_limpia) if est_limpia in RED_12_LINEAS.get(ln_est, []) else idx_e
                val_p, _, _, _ = calcular_pronostico_fecha_estacion(
                    linea_nom=ln_est,
                    est_nom=est_limpia,
                    pos_real=pos_r,
                    total_e=len(RED_12_LINEAS.get(ln_est, orden_est)) or total_e,
                    fecha_obj=fecha_sel,
                    hora_obj=hora_ref,
                    pr_base=pr_base,
                    usar_base_linea_b=False,
                    d_idx_ref=max(0, (fecha_sel - FECHA_MIN_CAL).days),
                    salto_extra=idx_e
                )
                mapa_vals[e_col] = float(val_p)
    return mapa_vals


def simular_cierre_seguro(
    df_pron: pd.DataFrame,
    orden_est: list[str],
    cal_cfg: dict,
    est_a: str,
    est_b: str,
    fecha_inicio: dt.date,
    fecha_fin: dt.date | None = None,
    linea_nom: str = "Linea B",
    hora_ref: dt.time | None = None,
    pr_base: pd.DataFrame | None = None
) -> dict:
    f_ini = max(FECHA_MIN_CAL, fecha_inicio)
    f_fin = max(f_ini, fecha_fin if fecha_fin is not None else f_ini)
    num_dias = (f_fin - f_ini).days + 1

    caida = float(cal_cfg.get("caida_linea", 0.43))
    f_ady = float(cal_cfg.get("factor_adyacente", 1.25))
    f_cer = float(cal_cfg.get("factor_cercano", 1.08))
    h_eff = hora_ref or dt.datetime.now().time().replace(second=0, microsecond=0)

    i_min, i_max = sorted([orden_est.index(est_a), orden_est.index(est_b)])
    tramo_cerrado = orden_est[i_min:i_max + 1]

    adyacentes = []
    if i_min - 1 >= 0:
        adyacentes.append(orden_est[i_min - 1])
    if i_max + 1 < len(orden_est):
        adyacentes.append(orden_est[i_max + 1])

    cercanas = []
    if i_min - 2 >= 0:
        cercanas.append(orden_est[i_min - 2])
    if i_max + 2 < len(orden_est):
        cercanas.append(orden_est[i_max + 2])

    demanda_periodo = 0.0
    for offset in range(num_dias):
        f_dia = f_ini + dt.timedelta(days=offset)
        vals_dia = obtener_pronostico_en_fecha(df_pron, orden_est, linea_nom, f_dia, h_eff, pr_base=pr_base)
        demanda_periodo += sum(float(vals_dia.get(e, 0.0)) for e in tramo_cerrado)

    pasajeros_tramo_base = demanda_periodo / max(1, num_dias)
    retenidos_periodo = demanda_periodo * caida
    redistribuidos_periodo = max(0.0, demanda_periodo - retenidos_periodo)

    pasajeros_retenidos = retenidos_periodo / max(1, num_dias)
    pasajeros_redistribuidos = redistribuidos_periodo / max(1, num_dias)

    return {
        "fecha_inicio": f_ini,
        "fecha_fin": f_fin,
        "num_dias": num_dias,
        "tramo_cerrado": tramo_cerrado,
        "adyacentes": adyacentes,
        "cercanas": cercanas,
        "pasajeros_tramo_base": round(pasajeros_tramo_base, 0),
        "pasajeros_retenidos": round(pasajeros_retenidos, 0),
        "pasajeros_redistribuidos": round(pasajeros_redistribuidos, 0),
        "demanda_periodo": round(demanda_periodo, 0),
        "retenidos_periodo": round(retenidos_periodo, 0),
        "redistribuidos_periodo": round(redistribuidos_periodo, 0),
        "factor_adyacente": f_ady,
        "factor_cercano": f_cer,
    }


def _fmt_rango_fechas(f_ini: dt.date, f_fin: dt.date) -> str:
    if f_ini == f_fin:
        return f"{f_ini:%d/%m/%Y} (1 día)"
    num_d = (f_fin - f_ini).days + 1
    return f"del {f_ini:%d/%m/%Y} al {f_fin:%d/%m/%Y} ({num_d} días)"


def texto_cierre_seguro(sim_dict: dict, est_a: str, est_b: str, fecha_inicio: dt.date, fecha_fin: dt.date | None, cal_cfg: dict) -> str:
    f_ini = sim_dict.get("fecha_inicio", fecha_inicio)
    f_fin = sim_dict.get("fecha_fin", fecha_fin or f_ini)
    num_d = sim_dict.get("num_dias", 1)
    tramo_txt = ", ".join(sim_dict["tramo_cerrado"])
    ady_txt = ", ".join(sim_dict["adyacentes"]) if sim_dict["adyacentes"] else "ninguna (extremo de linea)"
    cer_txt = ", ".join(sim_dict["cercanas"]) if sim_dict["cercanas"] else "ninguna"
    caida_pct = float(cal_cfg.get("caida_linea", 0.43)) * 100.0
    rango_str = _fmt_rango_fechas(f_ini, f_fin)
    extra_per = (
        f" Acumulado del periodo ({num_d} días): {sim_dict['demanda_periodo']:,.0f} base, "
        f"{sim_dict['retenidos_periodo']:,.0f} retenidos/evadidos y {sim_dict['redistribuidos_periodo']:,.0f} redistribuidos."
        if num_d > 1 else ""
    )
    return (
        f"Suspension simulada {rango_str} entre {est_a} y {est_b} ({len(sim_dict['tramo_cerrado'])} estaciones: {tramo_txt}). "
        f"Demanda base promedio: {sim_dict['pasajeros_tramo_base']:,.0f} pasajeros/dia. "
        f"Retencion/evasion estimada ({caida_pct:.0f}%): {sim_dict['pasajeros_retenidos']:,.0f} pasajeros/dia. "
        f"Redistribucion estimada: {sim_dict['pasajeros_redistribuidos']:,.0f} pasajeros/dia hacia estaciones adyacentes ({ady_txt}) "
        f"y estaciones cercanas ({cer_txt}).{extra_per}"
    )


def lista_cierre_md(sim_dict: dict, est_a: str, est_b: str, fecha_inicio: dt.date, fecha_fin: dt.date | None, cal_cfg: dict, linea_nom: str = "") -> str:
    f_ini = sim_dict.get("fecha_inicio", fecha_inicio)
    f_fin = sim_dict.get("fecha_fin", fecha_fin or f_ini)
    num_d = sim_dict.get("num_dias", 1)
    tramo_txt = ", ".join(sim_dict["tramo_cerrado"])
    ady_txt = ", ".join(sim_dict["adyacentes"]) if sim_dict["adyacentes"] else "ninguna (extremo de linea)"
    cer_txt = ", ".join(sim_dict["cercanas"]) if sim_dict["cercanas"] else "ninguna"
    caida_pct = float(cal_cfg.get("caida_linea", 0.43)) * 100.0
    linea_linea = f"* **Línea:** {linea_nom}\n" if linea_nom else ""

    if num_d > 1:
        periodo_linea = (
            f"* **Periodo de intervención:** **del {f_ini:%d/%m/%Y} al {f_fin:%d/%m/%Y}** ({num_d} días)\n"
            f"* **Demanda base del tramo:** {sim_dict['pasajeros_tramo_base']:,.0f} pasajeros/día promedio (**{sim_dict['demanda_periodo']:,.0f}** en {num_d} días)\n"
            f"* **Retención / evasión estimada ({caida_pct:.0f}%):** {sim_dict['pasajeros_retenidos']:,.0f} pasajeros/día promedio (**{sim_dict['retenidos_periodo']:,.0f}** en {num_d} días)\n"
            f"* **Redistribución estimada:** {sim_dict['pasajeros_redistribuidos']:,.0f} pasajeros/día promedio (**{sim_dict['redistribuidos_periodo']:,.0f}** en {num_d} días)\n"
        )
    else:
        periodo_linea = (
            f"* **Periodo de intervención:** **{f_ini:%d/%m/%Y}** (1 día — *del {f_ini:%d/%m/%Y} al {f_fin:%d/%m/%Y}*)\n"
            f"* **Demanda base del tramo:** {sim_dict['pasajeros_tramo_base']:,.0f} pasajeros/día\n"
            f"* **Retención / evasión estimada ({caida_pct:.0f}%):** {sim_dict['pasajeros_retenidos']:,.0f} pasajeros/día\n"
            f"* **Redistribución estimada:** {sim_dict['pasajeros_redistribuidos']:,.0f} pasajeros/día\n"
        )

    return (
        f"{linea_linea}"
        f"{periodo_linea}"
        f"* **Tramo suspendido:** {est_a} a {est_b} ({len(sim_dict['tramo_cerrado'])} estaciones: {tramo_txt})\n"
        f"  * **Estaciones adyacentes:** {ady_txt}\n"
        f"  * **Estaciones cercanas:** {cer_txt}"
    )


# ---------------------------------------------------------
# GENERADOR DE INFORMES EN WORD (.DOCX) Y PDF (.PDF)
# ---------------------------------------------------------
@st.cache_data(show_spinner=False)
def _render_grafica_png_cached(
    titulo: str,
    x_vals: tuple,
    y_vals: tuple,
    es_barras: bool,
    col_lbl: str = "Pasajeros",
    color_hex: str = "#EE7C11"
) -> bytes | None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        return None

    fig, ax = plt.subplots(figsize=(7.6, 3.3), dpi=120)
    if x_vals and y_vals:
        if es_barras:
            x_pos = list(range(len(y_vals)))
            ax.bar(x_pos, y_vals, alpha=0.88, color=color_hex)
            paso = max(1, len(x_vals) // 12)
            ax.set_xticks(range(0, len(x_vals), paso))
            ax.set_xticklabels([x_vals[i] for i in range(0, len(x_vals), paso)], rotation=35, ha="right", fontsize=8)
        else:
            ax.plot(range(len(y_vals)), y_vals, marker="o", linewidth=2.0, color=color_hex)
            paso = max(1, len(x_vals) // 10)
            ax.set_xticks(range(0, len(x_vals), paso))
            ax.set_xticklabels([x_vals[i] for i in range(0, len(x_vals), paso)], rotation=35, ha="right", fontsize=8)
        ax.set_ylabel(col_lbl, fontsize=9)
    else:
        ax.text(0.5, 0.5, "Sin serie numerica para graficar", ha="center", va="center", fontsize=10)

    ax.set_title(_limpiar_emojis_pdf(titulo), fontsize=10, fontweight="bold", color="#1E2226")
    ax.grid(True, linestyle="--", alpha=0.35)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return buf.read()


def _render_grafica_png(titulo: str, serie_o_df, color_hex: str = "#EE7C11") -> bytes | None:
    if isinstance(serie_o_df, pd.Series) and not serie_o_df.empty:
        s = serie_o_df.dropna()
        x_t = tuple(pd.Timestamp(idx).strftime("%d/%m") if hasattr(idx, "strftime") else str(idx) for idx in s.index)
        y_t = tuple(float(v) for v in s.values)
        return _render_grafica_png_cached(titulo, x_t, y_t, False, "Pasajeros", color_hex)
    if isinstance(serie_o_df, pd.DataFrame) and not serie_o_df.empty:
        cols_num = [c for c in serie_o_df.columns if pd.api.types.is_numeric_dtype(serie_o_df[c])]
        if cols_num:
            top_df = serie_o_df[cols_num].head(15)
            x_t = tuple(str(idx) for idx in list(top_df.index))
            y_t = tuple(float(v) for v in top_df[cols_num[0]].values)
            return _render_grafica_png_cached(titulo, x_t, y_t, True, str(cols_num[0]), color_hex)
    return _render_grafica_png_cached(titulo, (), (), False, "Pasajeros", color_hex)


def _tabla_a_tupla(tabla_df: pd.DataFrame | None, max_filas: int = 25) -> tuple:
    if tabla_df is None or tabla_df.empty:
        return ()
    sub = tabla_df.head(max_filas).astype(str)
    cols = tuple(str(c) for c in sub.columns)
    rows = tuple(tuple(str(v) for v in r) for _, r in sub.iterrows())
    return (cols, rows)


@st.cache_data(show_spinner=False)
def generar_docx_con_grafica(titulo: str, resumen: str, tabla_data: tuple, png_bytes: bytes | None) -> bytes:
    try:
        from docx import Document
        from docx.shared import Inches, Pt, RGBColor
        doc = Document()

        h_inst = doc.add_paragraph()
        r_inst = h_inst.add_run(
            "STC METRO • SISTEMA DE INTELIGENCIA OPERATIVA Y APOYO A LA DECISION (RED 12 LINEAS)\n"
            f"Folio Tecnico: 12336 | Emitido: {dt.datetime.now():%d/%m/%Y %H:%M}"
        )
        r_inst.font.size = Pt(9)
        r_inst.font.color.rgb = RGBColor(0xEE, 0x7C, 0x11)

        doc.add_heading(titulo, level=1)

        for linea in resumen.splitlines():
            limpia = linea.strip()
            if not limpia:
                continue
            if limpia.startswith("===") and limpia.endswith("==="):
                doc.add_heading(limpia.strip("=").strip(), level=2)
            else:
                p_doc = doc.add_paragraph(limpia)
                p_doc.paragraph_format.space_after = Pt(4)

        if png_bytes:
            doc.add_heading("Representacion Grafica", level=2)
            doc.add_picture(io.BytesIO(png_bytes), width=Inches(6.2))

        if tabla_data and len(tabla_data) == 2:
            cols, rows = tabla_data
            if cols and rows:
                doc.add_heading("Detalle Tabular de Soporte", level=2)
                t = doc.add_table(rows=1, cols=len(cols))
                t.style = "Table Grid"
                for j, col_n in enumerate(cols):
                    t.rows[0].cells[j].text = col_n
                for r in rows:
                    celdas = t.add_row().cells
                    for j, val in enumerate(r):
                        celdas[j].text = val

        out = io.BytesIO()
        doc.save(out)
        out.seek(0)
        return out.read()
    except Exception:
        return f"{titulo}\n\n{resumen}".encode("utf-8")


@st.cache_data(show_spinner=False)
def generar_pdf_con_grafica(titulo: str, resumen: str, tabla_data: tuple, png_bytes: bytes | None) -> bytes:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.backends.backend_pdf import PdfPages
        from PIL import Image

        titulo_pdf = _limpiar_emojis_pdf(titulo)
        resumen_pdf = _limpiar_emojis_pdf(resumen)
        lineas_res = [ln for ln in resumen_pdf.splitlines() if ln.strip()]
        tiene_tabla = bool(tabla_data and len(tabla_data) == 2 and tabla_data[0] and tabla_data[1])

        pdf_buf = io.BytesIO()
        with PdfPages(pdf_buf) as pdf:
            fig = plt.figure(figsize=(8.27, 11.69), dpi=120)
            fig.text(0.06, 0.96, "STC METRO - SISTEMA DE INTELIGENCIA OPERATIVA (RED 12 LINEAS) - FOLIO 12336", fontsize=8.5, fontweight="bold", color="#EE7C11")
            fig.text(0.06, 0.935, titulo_pdf, fontsize=12.5, fontweight="bold", color="#1E2226")
            fig.text(0.06, 0.915, f"Fecha de emision: {dt.datetime.now():%d/%m/%Y %H:%M}", fontsize=8, color="#4B5563")

            if png_bytes:
                resumen_corto = "\n".join(lineas_res[:22])
                fig.text(0.06, 0.89, resumen_corto, fontsize=8, family="monospace", color="#1F2937", va="top")
                ax_img = fig.add_axes([0.08, 0.44, 0.84, 0.24])
                img = Image.open(io.BytesIO(png_bytes))
                ax_img.imshow(img)
                ax_img.axis("off")
                if tiene_tabla:
                    cols, rows = tabla_data
                    cols_c = [_limpiar_emojis_pdf(c) for c in cols]
                    rows_c = [[_limpiar_emojis_pdf(v) for v in r] for r in rows[:14]]
                    ax_tbl = fig.add_axes([0.06, 0.05, 0.88, 0.34])
                    ax_tbl.axis("off")
                    tbl = ax_tbl.table(cellText=rows_c, colLabels=cols_c, loc="center", cellLoc="left")
                    tbl.auto_set_font_size(False)
                    tbl.set_fontsize(7)
                    tbl.scale(1, 1.2)
            else:
                max_lineas_p1 = 42 if tiene_tabla else 72
                texto_p1 = "\n".join(lineas_res[:max_lineas_p1])
                fig.text(0.06, 0.89, texto_p1, fontsize=8.2, family="monospace", color="#1F2937", va="top")

                if tiene_tabla:
                    cols, rows = tabla_data
                    cols_c = [_limpiar_emojis_pdf(c) for c in cols]
                    rows_c = [[_limpiar_emojis_pdf(v) for v in r] for r in rows[:16]]
                    ax_tbl = fig.add_axes([0.06, 0.05, 0.88, 0.38])
                    ax_tbl.axis("off")
                    tbl = ax_tbl.table(cellText=rows_c, colLabels=cols_c, loc="center", cellLoc="left")
                    tbl.auto_set_font_size(False)
                    tbl.set_fontsize(7.2)
                    tbl.scale(1, 1.2)

                if len(lineas_res) > max_lineas_p1:
                    pdf.savefig(fig)
                    plt.close(fig)
                    fig2 = plt.figure(figsize=(8.27, 11.69), dpi=120)
                    fig2.text(0.06, 0.95, f"{titulo_pdf} (Continuacion)", fontsize=11.5, fontweight="bold", color="#1E2226")
                    fig2.text(0.06, 0.90, "\n".join(lineas_res[max_lineas_p1:max_lineas_p1 + 75]), fontsize=8.2, family="monospace", color="#1F2937", va="top")
                    pdf.savefig(fig2)
                    plt.close(fig2)
                    pdf_buf.seek(0)
                    return pdf_buf.read()

            pdf.savefig(fig)
            plt.close(fig)
        pdf_buf.seek(0)
        return pdf_buf.read()
    except Exception:
        return f"{titulo}\n\n{resumen}".encode("utf-8")


def botones_descarga_seccion(
    clave_sec: str,
    titulo: str,
    resumen: str,
    serie_o_df,
    tabla_df: pd.DataFrame | None = None,
    incluir_grafica: bool = True,
    color_hex: str = "#EE7C11"
):
    png_b = _render_grafica_png(titulo, serie_o_df, color_hex=color_hex) if incluir_grafica else None
    t_tup = _tabla_a_tupla(tabla_df, max_filas=25)
    etiqueta_docx = "📄 Descargar Informe Word (.docx) con Grafica" if incluir_grafica else "📄 Descargar Informe Word (.docx)"
    etiqueta_pdf = "📕 Descargar Informe PDF (.pdf) con Grafica" if incluir_grafica else "📕 Descargar Informe PDF (.pdf)"
    c_d1, c_d2 = st.columns(2)
    with c_d1:
        st.download_button(
            etiqueta_docx,
            data=generar_docx_con_grafica(titulo, resumen, t_tup, png_b),
            file_name=f"{clave_sec}.docx",
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            key=f"dl_docx_{clave_sec}",
            **_st_kwargs_ancho(st.download_button)
        )
    with c_d2:
        st.download_button(
            etiqueta_pdf,
            data=generar_pdf_con_grafica(titulo, resumen, t_tup, png_b),
            file_name=f"{clave_sec}.pdf",
            mime="application/pdf",
            key=f"dl_pdf_{clave_sec}",
            **_st_kwargs_ancho(st.download_button)
        )


# ---------------------------------------------------------
# ESTILOS INSTITUCIONALES Y TIPOGRAFIA UNIFORME
# ---------------------------------------------------------
st.markdown("""
<style>
.stApp {
    background-color: #F4F6F9;
    font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, Roboto, Helvetica, Arial, sans-serif;
    color: #1F2937;
    font-size: 14px;
    line-height: 1.45;
}
section[data-testid="stSidebar"] {
    background-color: #1B1F24;
    color: #E5E7EB;
    border-right: 1px solid #2D333B;
}
section[data-testid="stSidebar"] h1,
section[data-testid="stSidebar"] h2,
section[data-testid="stSidebar"] h3,
section[data-testid="stSidebar"] label,
section[data-testid="stSidebar"] .stMarkdown,
section[data-testid="stSidebar"] .stCaption {
    color: #E5E7EB !important;
}
.hero-card {
    background-color: #1E2226;
    padding: 20px 26px;
    border-radius: 8px;
    color: #FFFFFF;
    border-left: 6px solid #EE7C11;
    box-shadow: 0 2px 6px rgba(0, 0, 0, 0.12);
}
.hero-topbar {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 6px;
    flex-wrap: wrap;
    gap: 6px;
}
.hero-kicker {
    font-size: 11px;
    font-weight: 700;
    color: #EE7C11;
    letter-spacing: 1.2px;
    text-transform: uppercase;
}
.hero-badge {
    background-color: #2D333B;
    color: #E5E7EB;
    font-size: 10.5px;
    font-weight: 600;
    padding: 3px 10px;
    border-radius: 12px;
    border: 1px solid #444C56;
}
.hero-title {
    color: #FFFFFF !important;
    margin: 0 0 6px 0 !important;
    font-size: 20px !important;
    font-weight: 700 !important;
    letter-spacing: 0.25px;
    line-height: 1.3 !important;
}
.hero-sub {
    color: #9CA3AF;
    margin: 0;
    font-size: 13px;
    line-height: 1.45;
}
div[data-testid="stMetric"] {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-top: 4px solid #EE7C11;
    border-radius: 8px;
    padding: 14px 16px;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.05);
    min-height: 108px;
}
div[data-testid="stMetricLabel"] {
    font-size: 11px !important;
    font-weight: 700 !important;
    text-transform: uppercase;
    letter-spacing: 0.45px;
    color: #4B5563 !important;
}
div[data-testid="stMetricValue"] {
    color: #111827 !important;
    font-size: 21px !important;
    font-weight: 700 !important;
    line-height: 1.25 !important;
}
div[data-testid="stMetricDelta"] {
    font-size: 12px !important;
}
.stTabs [data-baseweb="tab-list"] {
    gap: 4px;
    background-color: #1E2226;
    padding: 6px 10px 0px 10px;
    border-radius: 8px 8px 0 0;
    flex-wrap: wrap;
}
.stTabs [data-baseweb="tab"] {
    height: 40px;
    color: #D1D5DB !important;
    font-weight: 500;
    font-size: 13px;
    border-radius: 5px 5px 0 0;
    padding: 0 14px;
}
.stTabs [aria-selected="true"] {
    background-color: #EE7C11 !important;
    color: #FFFFFF !important;
    font-weight: 600;
}
.section-card {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    padding: 16px 20px;
    margin-bottom: 14px;
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.04);
}
.section-title {
    font-size: 15.5px;
    font-weight: 700;
    color: #111827;
    border-left: 4px solid #EE7C11;
    padding-left: 10px;
    margin-bottom: 6px;
    line-height: 1.35;
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px;
}
.section-sub {
    font-size: 13px;
    color: #4B5563;
    line-height: 1.5;
    margin-bottom: 2px;
}
.section-body-pre {
    font-size: 13px;
    color: #374151;
    line-height: 1.55;
    white-space: pre-line;
    margin-top: 4px;
}
.banner-info {
    background-color: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-left: 5px solid #0284C7;
    border-radius: 8px;
    padding: 12px 16px;
    margin: 10px 0 14px 0;
    font-size: 13px;
    line-height: 1.45;
    color: #1F2937;
}
.banner-presentacion {
    background-color: #1E2226;
    color: #FFFFFF;
    border-left: 5px solid #EE7C11;
    padding: 11px 16px;
    border-radius: 8px;
    margin-bottom: 10px;
    font-size: 13px;
    line-height: 1.45;
}
.line-pill {
    display: inline-block;
    font-size: 10.5px;
    font-weight: 700;
    padding: 2px 9px;
    border-radius: 999px;
    letter-spacing: 0.3px;
    vertical-align: middle;
}
.corridor-bar {
    height: 8px;
    background: linear-gradient(90deg, #EE7C11 0%, #F59E0B 50%, #1E2226 100%);
    border-radius: 999px;
    margin: 10px 0 4px 0;
}
.maint-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
    gap: 10px;
    margin-top: 10px;
    font-size: 12.5px;
    line-height: 1.45;
}
.maint-box {
    border-radius: 6px;
    padding: 10px 12px;
}
.maint-box-title {
    font-weight: 700;
    font-size: 12.5px;
    margin-bottom: 4px;
}
.station-card {
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 6px;
    padding: 9px 11px;
    margin-bottom: 8px;
    min-height: 76px;
}
.station-card-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-weight: 700;
    font-size: 12px;
    color: #111827;
}
.station-card-meta {
    font-size: 11.5px;
    color: #4B5563;
    margin-top: 3px;
}
.badge-conn {
    background-color: #FFF7ED;
    color: #C2410C;
    border: 1px solid #FDBA74;
    font-size: 9px;
    font-weight: 700;
    padding: 1px 6px;
    border-radius: 999px;
    margin-left: 4px;
}
.badge-term {
    background-color: #EFF6FF;
    color: #1D4ED8;
    border: 1px solid #93C5FD;
    font-size: 9px;
    font-weight: 700;
    padding: 1px 6px;
    border-radius: 999px;
    margin-left: 4px;
}
.conn-badges-wrap {
    margin-top: 5px;
    display: flex;
    flex-wrap: wrap;
    gap: 3px;
}
.conn-pill {
    font-size: 9.5px;
    font-weight: 700;
    padding: 1px 6px;
    border-radius: 4px;
    display: inline-block;
}
.footer-bar {
    margin-top: 28px;
    padding-top: 12px;
    border-top: 1px solid #D1D5DB;
    display: flex;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 8px;
    font-size: 11.5px;
    color: #6B7280;
}
</style>
""", unsafe_allow_html=True)


# ---------------------------------------------------------
# ENCABEZADO INSTITUCIONAL
# ---------------------------------------------------------
col_img, col_txt = st.columns([1, 2.3], gap="medium")
logo_path = os.path.join(BASE_DIR, "stc logo.jpg")

with col_img:
    if os.path.isfile(logo_path):
        st.image(logo_path, **_st_kwargs_ancho(st.image))
    else:
        st.markdown(
            '<div style="background-color:#EE7C11;color:white;padding:26px;border-radius:8px;text-align:center;">'
            '<div style="font-size:28px;font-weight:800;letter-spacing:2px;">METRO CDMX</div>'
            '<div style="font-size:11px;letter-spacing:1px;margin-top:4px;">SISTEMA DE TRANSPORTE COLECTIVO</div>'
            '</div>',
            unsafe_allow_html=True
        )

with col_txt:
    st.markdown(
        '<div class="hero-card">'
        '<div class="hero-topbar">'
        '<span class="hero-kicker">Sistema de Transporte Colectivo • Direccion de Operacion</span>'
        '<span class="hero-badge">RESIDENCIA PROFESIONAL v4.2 • RED 12 LINEAS</span>'
        '</div>'
        '<h1 class="hero-title">SISTEMA DE INTELIGENCIA OPERATIVA Y APOYO A LA DECISION — 12 LINEAS DEL METRO</h1>'
        '<p class="hero-sub">Pronostico por linea y estacion, calendario de consulta, esquema de mantenimiento, simulador de cierres, asistente protocolario e informes en PDF y Word.</p>'
        '</div>',
        unsafe_allow_html=True
    )

st.markdown("<div style='height:12px;'></div>", unsafe_allow_html=True)


# ---------------------------------------------------------
# BARRA LATERAL
# ---------------------------------------------------------
st.sidebar.markdown(
    '<div style="padding:8px 0px 14px 0px;border-bottom:1px solid #30363D;margin-bottom:14px;">'
    '<div style="font-size:11px;color:#EE7C11;font-weight:700;letter-spacing:1px;">PANEL DE CONTROL OPERATIVO</div>'
    '<div style="font-size:15px;color:#FFFFFF;font-weight:600;margin-top:2px;">STC Metro — Red 12 Lineas</div>'
    '</div>',
    unsafe_allow_html=True
)

linea_activa = "Todas las Lineas (12 Lineas)"
estacion_activa = "Todas las Estaciones"
ahora_real = dt.datetime.now().replace(second=0, microsecond=0)
modo_tr_global = False
fecha_red = max(FECHA_MIN_CAL, ahora_real.date())
hora_red = ahora_real.time()

pd_ = 90
pm_ = 25
pico_extra_pct = 0
estacion_pico = None

st.sidebar.markdown("**Identificacion del Proyecto**")
st.sidebar.caption("• **Folio Tecnico:** 12336\n• **Cobertura:** 12 Lineas y Estaciones\n• **Area:** Soporte Tecnico y Desarrollo de Software")
modo_presentacion = st.sidebar.toggle("Modo Exposicion / Defensa", value=False)

st.sidebar.markdown("---")
st.sidebar.markdown("**Paleta Oficial de las 12 Lineas**")
leyenda_html = '<div style="display:flex;flex-wrap:wrap;gap:4px;margin-bottom:8px;">'
for ln_k, cfg_k in COLORES_LINEA_12.items():
    etq_corta = ln_k.replace("Linea ", "L")
    leyenda_html += (
        f'<span style="background:{cfg_k["hex"]};color:{cfg_k["texto"]};font-size:10px;'
        f'font-weight:700;padding:2px 6px;border-radius:4px;">{etq_corta}</span>'
    )
leyenda_html += "</div>"
st.sidebar.markdown(leyenda_html, unsafe_allow_html=True)

st.sidebar.markdown("---")
st.sidebar.markdown("**Fuentes de Datos y Normatividad**")
subidos = st.sidebar.file_uploader(
    "Anexar manuales o protocolos (PDF, DOCX, MD, TXT)",
    type=["pdf", "docx", "md", "txt"],
    accept_multiple_files=True
)
ruta_input = st.sidebar.text_input(
    "Ruta alternativa de CSV (opcional)",
    value="",
    placeholder="Usando BASE DE DATOS METRO.csv por defecto"
)
ruta_efectiva = resolver_ruta_csv(ruta_input)


# ---------------------------------------------------------
# CARGA, ENTRENAMIENTO Y CACHE DEL MODELO
# ---------------------------------------------------------
def _serie_respaldo_base() -> pd.DataFrame:
    idx = pd.date_range(end=pd.Timestamp(FECHA_MIN_CAL) - pd.Timedelta(days=1), periods=30, freq="D")
    return pd.DataFrame({"Buenavista": [25000.0] * len(idx)}, index=idx)


@st.cache_resource(show_spinner=False)
def preparar(ruta):
    t_ini = time.perf_counter()
    if modelo is not None and extras is not None and ruta and os.path.isfile(ruta):
        try:
            d, sint = modelo.cargar(ruta)
            piv = extras.pivote(d)
            ev = extras.detectar_eventos(piv)
            m, c, p, met = modelo.entrenar(d, excluir=extras.fechas_a_excluir(ev))
            pr = modelo.pronosticar(m, c, p)
            cal = extras.calibrar_cierre(piv, ev)
            t_total = round(time.perf_counter() - t_ini, 2)
            return p, pr, met, bool(sint), ev, cal, t_total
        except Exception:
            pass

    p_fb = _serie_respaldo_base()
    pr_fb = pd.DataFrame(columns=["fecha", "estacion", "pronostico", "bajo", "alto"])
    ev_fb = pd.DataFrame(columns=["fecha", "tipo", "causa"])
    cal_fb = {"caida_linea": 0.43, "factor_adyacente": 1.25, "factor_cercano": 1.08}
    t_total = round(time.perf_counter() - t_ini, 2)
    return p_fb, pr_fb, {}, True, ev_fb, cal_fb, t_total


def aplicar_pico_extra(df_pron: pd.DataFrame, pct: int, est_objetivo: str | None = None) -> pd.DataFrame:
    if pct <= 0 or df_pron is None or df_pron.empty:
        return df_pron
    factor = 1.0 + (pct / 100.0)
    out = df_pron.copy()
    if est_objetivo and "estacion" in out.columns:
        mask = (out["estacion"] == est_objetivo) | (out["estacion"].astype(str).str.startswith(f"{est_objetivo} ("))
    else:
        mask = pd.Series(True, index=out.index)
    for col in ["pronostico", "bajo", "alto"]:
        if col in out.columns:
            out.loc[mask, col] = out.loc[mask, col] * factor
    return out


def grafica_con_banda(h, df_pron, color_linea: str = "#EE7C11"):
    try:
        import altair as alt
        hist_df = h.rename("personas").to_frame()
        hist_df.index.name = "fecha"
        hist_df = hist_df.reset_index().assign(serie="Historico", bajo=None, alto=None)

        pron_df = df_pron[["pronostico", "bajo", "alto"]].rename(columns={"pronostico": "personas"}).copy()
        pron_df.index.name = "fecha"
        pron_df = pron_df.reset_index().assign(serie="Pronostico")

        if not hist_df.empty and not pron_df.empty:
            ultimo_hist = hist_df.iloc[[-1]].copy()
            ultimo_hist["serie"] = "Pronostico"
            ultimo_hist["bajo"] = ultimo_hist["personas"] * 0.88
            ultimo_hist["alto"] = ultimo_hist["personas"] * 1.12
            pron_df = pd.concat([ultimo_hist, pron_df], ignore_index=True)

        d = pd.concat([hist_df, pron_df], ignore_index=True)
        d["fecha"] = pd.to_datetime(d["fecha"])
        d["etiqueta"] = d["fecha"].map(lambda x: f"{_fmt_dia_abr(x.day_of_week)} {x:%d/%m}")
        d["valor_txt"] = d["personas"].map(lambda v: f"{v:,.0f}" if pd.notna(v) else "")

        x = alt.X("fecha:T", title="Fecha de operacion", axis=alt.Axis(format="%a %d %b", labelAngle=-40))

        banda = (
            alt.Chart(pron_df.dropna(subset=["bajo", "alto"]))
            .mark_area(opacity=0.20, color=color_linea)
            .encode(x="fecha:T", y=alt.Y("bajo:Q", title="Pasajeros por dia", scale=alt.Scale(zero=False)), y2="alto:Q")
        )
        base = alt.Chart(d).encode(
            x=x,
            y=alt.Y("personas:Q", title="Pasajeros por dia", scale=alt.Scale(zero=False)),
            color=alt.Color("serie:N", title="Serie temporal", scale=alt.Scale(domain=["Historico", "Pronostico"], range=["#1E2226", color_linea]))
        )
        linea = base.mark_line(strokeWidth=2.6).encode(
            strokeDash=alt.StrokeDash("serie:N", legend=None, scale=alt.Scale(domain=["Historico", "Pronostico"], range=[[1, 0], [6, 3]]))
        )
        cerca = alt.selection_point(nearest=True, on="mouseover", fields=["fecha"], empty=False)
        zona = base.mark_point().encode(opacity=alt.value(0)).add_params(cerca)
        puntos = base.mark_point(size=85, filled=True).encode(
            opacity=alt.condition(cerca, alt.value(1), alt.value(0)),
            tooltip=[
                alt.Tooltip("etiqueta:N", title="Fecha"),
                alt.Tooltip("serie:N", title="Serie"),
                alt.Tooltip("valor_txt:N", title="Pasajeros")
            ]
        )
        guia = alt.Chart(d).mark_rule(color="gray", opacity=0.45).encode(x="fecha:T").transform_filter(cerca)
        st.altair_chart(alt.layer(banda, linea, zona, guia, puntos, data=d).interactive(bind_y=False), **_st_kwargs_ancho(st.altair_chart))
    except Exception:
        st.line_chart(pd.concat([h.rename("historico"), df_pron["pronostico"].rename("pronostico")], axis=1), **_st_kwargs_ancho(st.line_chart))


def grafica_comparativa(df_comp, color_principal: str = "#EE7C11"):
    try:
        import altair as alt
        d = df_comp.reset_index().melt("fecha", var_name="estacion", value_name="personas").dropna()
        d["fecha"] = pd.to_datetime(d["fecha"])
        x = alt.X("fecha:T", title="Fecha proyectada", axis=alt.Axis(format="%a %d %b", labelAngle=-40))
        paleta_comp = [color_principal, "#1E2226", "#0284C7", "#16A34A", "#7C3AED", "#D97706"]
        chart = (
            alt.Chart(d)
            .mark_line(point=True, strokeWidth=2.5)
            .encode(
                x=x,
                y=alt.Y("personas:Q", title="Afluencia pronosticada (pasajeros/dia)", scale=alt.Scale(zero=False)),
                color=alt.Color("estacion:N", title="Estacion", scale=alt.Scale(range=paleta_comp)),
                tooltip=[
                    alt.Tooltip("fecha:T", title="Fecha", format="%d/%m/%Y"),
                    alt.Tooltip("estacion:N", title="Estacion"),
                    alt.Tooltip("personas:Q", title="Pronostico", format=",.0f")
                ]
            )
            .interactive(bind_y=False)
        )
        st.altair_chart(chart, **_st_kwargs_ancho(st.altair_chart))
    except Exception:
        st.line_chart(df_comp, **_st_kwargs_ancho(st.line_chart))


def grafica_pastel_participacion(df_pron: pd.DataFrame, modo: str = "estaciones", linea_ref: str = "Linea B"):
    try:
        import altair as alt
        color_ln = obtener_estilo_linea(linea_ref)["hex"]
        if modo == "tipo":
            agg = df_pron.groupby("estacion", as_index=False)["pronostico"].mean()
            agg["categoria"] = agg["estacion"].map(lambda e: tipo_estacion_red(e.split(" (")[0], linea_ref))
            df_pie = agg.groupby("categoria", as_index=False)["pronostico"].sum().rename(columns={"categoria": "etiqueta", "pronostico": "valor"})
        else:
            agg = df_pron.groupby("estacion", as_index=False)["pronostico"].mean().sort_values("pronostico", ascending=False)
            top_n = agg.head(6).copy()
            resto = agg.iloc[6:]["pronostico"].sum()
            if resto > 0:
                top_n = pd.concat([top_n, pd.DataFrame([{"estacion": "Otras estaciones", "pronostico": resto}])], ignore_index=True)
            df_pie = top_n.rename(columns={"estacion": "etiqueta", "pronostico": "valor"})

        total_v = df_pie["valor"].sum()
        df_pie["pct"] = (df_pie["valor"] / total_v * 100).round(1) if total_v else 0.0
        df_pie["pct_txt"] = df_pie["pct"].map(lambda v: f"{v:.1f}%")

        base = alt.Chart(df_pie).encode(
            theta=alt.Theta("valor:Q", stack=True),
            color=alt.Color("etiqueta:N", title="Segmento", scale=alt.Scale(range=[color_ln, "#1E2226", "#0284C7", "#16A34A", "#7C3AED", "#D97706", "#9CA3AF"])),
            tooltip=[
                alt.Tooltip("etiqueta:N", title="Segmento"),
                alt.Tooltip("valor:Q", title="Afluencia prom.", format=",.0f"),
                alt.Tooltip("pct:Q", title="Participacion (%)", format=".1f")
            ]
        )
        pastel = base.mark_arc(outerRadius=115, innerRadius=48, stroke="#FFFFFF", strokeWidth=2)
        etiquetas = base.mark_text(radius=135, size=11, fontWeight="bold", color="#1F2937").encode(
            text=alt.condition(alt.datum.pct >= 5, "pct_txt:N", alt.value(""))
        )
        st.altair_chart(pastel + etiquetas, **_st_kwargs_ancho(st.altair_chart))
    except Exception:
        pass


def construir_df_simulacion_cierre(
    df_pron: pd.DataFrame,
    orden_est: list[str],
    est_a: str,
    est_b: str,
    fecha_inicio: dt.date,
    fecha_fin: dt.date | None,
    cal_cfg: dict,
    linea_nom: str = "Linea B",
    hora_ref: dt.time | None = None,
    pr_base: pd.DataFrame | None = None
) -> pd.DataFrame:
    f_ini = max(FECHA_MIN_CAL, fecha_inicio)
    f_fin = max(f_ini, fecha_fin if fecha_fin is not None else f_ini)
    num_dias = (f_fin - f_ini).days + 1

    f_ady = float(cal_cfg.get("factor_adyacente", 1.25))
    f_cer = float(cal_cfg.get("factor_cercano", 1.08))
    h_eff = hora_ref or dt.datetime.now().time().replace(second=0, microsecond=0)

    i_min, i_max = sorted([orden_est.index(est_a), orden_est.index(est_b)])
    idx_ini = max(0, i_min - 2)
    idx_fin = min(len(orden_est) - 1, i_max + 2)
    ventana_est = orden_est[idx_ini:idx_fin + 1]

    acum_base = {e_nom: 0.0 for e_nom in ventana_est}
    for offset in range(num_dias):
        f_dia = f_ini + dt.timedelta(days=offset)
        vals_dia = obtener_pronostico_en_fecha(df_pron, orden_est, linea_nom, f_dia, h_eff, pr_base=pr_base)
        for e_nom in ventana_est:
            acum_base[e_nom] += float(vals_dia.get(e_nom, 0.0))

    filas = []
    for e_nom in ventana_est:
        base_val = acum_base[e_nom] / max(1, num_dias)
        idx_e = orden_est.index(e_nom)
        if i_min <= idx_e <= i_max:
            sim_val = 0.0
        elif idx_e == max(0, i_min - 1) or idx_e == min(len(orden_est) - 1, i_max + 1):
            sim_val = base_val * f_ady
        else:
            sim_val = base_val * f_cer
        filas.append({"Estacion": e_nom, "Base": round(base_val, 0), "Simulado": round(sim_val, 0)})
    return pd.DataFrame(filas)


def grafica_simulador_cierre(df_sim: pd.DataFrame, orden_est: list[str], color_linea: str = "#EE7C11"):
    try:
        import altair as alt
        d_melt = df_sim.melt("Estacion", value_vars=["Base", "Simulado"], var_name="Escenario", value_name="Pasajeros")
        orden_presente = [e for e in orden_est if e in set(df_sim["Estacion"])] or list(df_sim["Estacion"])
        chart = (
            alt.Chart(d_melt)
            .mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3)
            .encode(
                x=alt.X("Estacion:N", title="Estacion de la linea", sort=orden_presente, axis=alt.Axis(labelAngle=-35)),
                y=alt.Y("Pasajeros:Q", title="Afluencia estimada (pasajeros/dia)"),
                color=alt.Color("Escenario:N", title="Escenario", scale=alt.Scale(domain=["Base", "Simulado"], range=["#1E2226", color_linea])),
                xOffset="Escenario:N",
                tooltip=[
                    alt.Tooltip("Estacion:N", title="Estacion"),
                    alt.Tooltip("Escenario:N", title="Escenario"),
                    alt.Tooltip("Pasajeros:Q", title="Pasajeros", format=",.0f")
                ]
            )
            .properties(height=360)
        )
        st.altair_chart(chart, **_st_kwargs_ancho(st.altair_chart))
    except Exception:
        st.bar_chart(df_sim.set_index("Estacion")[["Base", "Simulado"]], **_st_kwargs_ancho(st.bar_chart))


p_base, pr_base_raw, met, sint, ev, cal_base, t_prep = preparar(ruta_efectiva)

linea_trabajo = st.session_state.get("lin_t1", linea_activa if linea_activa in RED_12_LINEAS else linea_activa)
dias_hist_cfg = int(st.session_state.get("nh_pron", 30))

p, pr_raw, orden, cal, f_act_red, h_act_red = construir_red_12_lineas(
    p_base=p_base,
    pr_base=pr_base_raw,
    ev_base=ev,
    cal_base=cal_base,
    linea_sel=linea_trabajo,
    fecha_ref=fecha_red,
    hora_ref=hora_red,
    modo_tiempo_real=modo_tr_global,
    dias_futuro=28,
    dias_hist=dias_hist_cfg
)

pr = aplicar_pico_extra(pr_raw, pico_extra_pct, estacion_pico)
pr_vista = pr
orden_vista = orden

al = calcular_alertas_seguras(p, pr, pd_ / 100, pm_ / 100)
sem = calcular_semaforo_seguro(p, pr, pd_ / 100, pm_ / 100)
sem_base = calcular_semaforo_seguro(p, pr_raw, 0.90, 0.25)


@st.cache_resource(show_spinner=False)
def crear_asistente(firma, archivos):
    try:
        return Asistente(archivos=archivos)
    except Exception:
        return Asistente(archivos=[])


arch = [(f.name, f.getvalue()) for f in subidos or []]
asis = crear_asistente(tuple((n, len(b)) for n, b in arch), arch)

if not modo_presentacion:
    nombres_repo = getattr(asis, "nombres", None) or []
    st.sidebar.caption(f"**Repositorio activo:** {', '.join(nombres_repo) if nombres_repo else 'Base normativa docs/'}")
    st.sidebar.caption(f"**Origen de series:** {'BASE DE DATOS METRO.csv' if not sint else 'Serie calibrada de respaldo'}")
    st.sidebar.caption(f"**Tiempo de compilacion:** {t_prep} s")

if st.sidebar.button("Cerrar sesión", **_st_kwargs_ancho(st.sidebar.button)):
    st.session_state["autenticado"] = False
    st.rerun()

if modo_presentacion:
    st.markdown(
        '<div class="banner-presentacion">'
        '<strong>🎯 MODO EXPOSICIÓN / DEFENSA ACTIVO:</strong> Vista enfocada en presentación de resultados, '
        'indicadores clave y toma de decisiones (avisos técnicos de depuración ocultos).'
        '</div>',
        unsafe_allow_html=True
    )
elif sint:
    st.info("ℹ️ **Aviso de Fuente de Datos:** Operando con serie calibrada de respaldo (BASE DE DATOS METRO.csv no detectado en el entorno).")


# ---------------------------------------------------------
# INDICADORES CLAVE DE DESEMPENO
# ---------------------------------------------------------
afluencia_diaria_linea = pr_vista.groupby("fecha")["pronostico"].sum()
prom_diario_linea = float(afluencia_diaria_linea.mean()) if not afluencia_diaria_linea.empty else 0.0
fecha_pico = afluencia_diaria_linea.idxmax() if not afluencia_diaria_linea.empty else pd.Timestamp(f_act_red)
val_pico = float(afluencia_diaria_linea.max()) if not afluencia_diaria_linea.empty else 0.0

prom_por_est = pr_vista.groupby("estacion")["pronostico"].mean().sort_values(ascending=False)
est_max = prom_por_est.index[0] if not prom_por_est.empty else "Sin estacion"
est_max_val = float(prom_por_est.iloc[0]) if not prom_por_est.empty else 0.0
linea_de_est_max = (
    pr_vista[pr_vista["estacion"] == est_max]["linea"].iloc[0]
    if "linea" in pr_vista.columns and not pr_vista[pr_vista["estacion"] == est_max].empty
    else linea_trabajo
)

sem_vista = sem[sem["estacion"].isin(orden_vista)] if not sem.empty else sem
total_alertas_dos = int((sem_vista["dosificacion"] == "Si").sum()) if not sem_vista.empty else 0
dias_horizonte = int(pr_vista["fecha"].nunique()) if not pr_vista.empty else 28

kpi1, kpi2, kpi3, kpi4, kpi5 = st.columns(5)
kpi1.metric("Afluencia Diaria Prom.", f"{prom_diario_linea:,.0f} pas.", f"{linea_trabajo} • {dias_horizonte}d")
kpi2.metric("Dia de Mayor Demanda", f"{pd.Timestamp(fecha_pico):%d/%m}", f"{val_pico:,.0f} pas.")
kpi3.metric("Estacion Mayor Afluencia", est_max, f"{linea_de_est_max} • {est_max_val:,.0f} pas./dia")
kpi4.metric(f"Alertas Dosificacion (P{pd_})", f"{total_alertas_dos} eventos", f"{len(orden_vista)} estaciones")
kpi5.metric("Fecha / Hora Sim.", f"{f_act_red:%d/%m/%Y}", f"{h_act_red:%H:%M}")

top_dos_est = sem_vista[sem_vista["dosificacion"] == "Si"]["estacion"].value_counts().head(3).index.tolist() if not sem_vista.empty else []
txt_dos = f"Priorizar dosificacion en **{', '.join(top_dos_est)}**." if top_dos_est else "Sin saturaciones criticas por encima del umbral configurado."
ventanas_opt = int(sem_vista["mantenimiento"].str.startswith("🟢").sum()) if not sem_vista.empty else 0
sem_base_v = sem_base[sem_base["estacion"].isin(orden_vista)] if not sem_base.empty else sem_base
ventanas_base = int(sem_base_v["mantenimiento"].str.startswith("🟢").sum()) if not sem_base_v.empty else 0
dos_base = int((sem_base_v["dosificacion"] == "Si").sum()) if not sem_base_v.empty else 0
dia_pico_fmt = f"{_fmt_dia_abr(pd.Timestamp(fecha_pico).day_of_week)} {pd.Timestamp(fecha_pico):%d/%m/%Y}"

detalle_base_sintesis = "" if modo_presentacion else (
    f" <em>(vs. {dos_base} alertas de dosificacion y {ventanas_base} ventanas verdes bajo referencia base P90/25%)</em>"
)

st.markdown(
    f'<div class="banner-info">'
    f'<strong>📋 Sintesis Operativa ({linea_trabajo}):</strong> El pico maximo de demanda se proyecta para el <strong>{dia_pico_fmt}</strong> ({val_pico:,.0f} pasajeros), liderado por <strong>{est_max}</strong> ({linea_de_est_max}). '
    f'{txt_dos} Se identifican <strong>{ventanas_opt}</strong> ventanas estacion-dia optimas (🟢) para mantenimiento preventivo'
    f'{detalle_base_sintesis}.'
    f'</div>',
    unsafe_allow_html=True
)


def rango_fechas(valor):
    v = list(valor) if isinstance(valor, (tuple, list)) else [valor]
    return pd.Timestamp(v[0]), pd.Timestamp(v[-1])


# ---------------------------------------------------------
# MODULOS OPERATIVOS (7 PESTANAS)
# ---------------------------------------------------------
t1, t2, t3, t4, t5, t6, t7 = st.tabs([
    "1. Pronostico y Comparativa",
    "2. Esquema y Mantenimiento",
    "3. Bitacora de Eventos",
    "4. Simulador de Cierres",
    "5. Asistente Protocolario",
    "6. Reporte Ejecutivo",
    "7. Ficha Tecnica y Auditoria"
])

with t1:
    lista_lineas_12 = list(RED_12_LINEAS.keys())
    idx_lin_t1 = lista_lineas_12.index(linea_trabajo) if linea_trabajo in lista_lineas_12 else 0
    linea_actual_t1 = st.session_state.get("lin_t1", lista_lineas_12[idx_lin_t1])

    render_section_header(
        "Modelado Predictivo de Demanda por Linea y Estacion",
        "Al elegir una linea se selecciona automaticamente su estacion con mayor afluencia; al elegir la estacion puedes seleccionar la fecha de consulta.",
        linea_nom=linea_actual_t1
    )

    c_lin1, s1, s2 = st.columns([1.2, 1, 1])
    linea_t1 = c_lin1.selectbox("Linea del Metro", lista_lineas_12, index=idx_lin_t1, key="lin_t1")
    nh = s1.slider("Ventana historica (dias)", 7, 120, 30, key="nh_pron")
    npn = s2.slider("Horizonte de pronostico (dias)", 7, 90, 28, key="np_pron")
    color_t1 = obtener_estilo_linea(linea_t1)["hex"]

    p_t1, pr_t1, orden_t1, _, f_eff_t1, h_eff_t1 = construir_red_12_lineas(
        p_base, pr_base_raw, ev, cal_base, linea_t1, fecha_red, hora_red, False, npn, dias_hist=nh
    )
    pr_t1 = aplicar_pico_extra(pr_t1, pico_extra_pct, estacion_pico)

    estaciones_t1 = RED_12_LINEAS[linea_t1]
    ranking_t1 = pr_t1.groupby("estacion")["pronostico"].mean().sort_values(ascending=False)
    est_mas_afluencia_t1 = ranking_t1.index[0]
    def_idx_est = estaciones_t1.index(est_mas_afluencia_t1) if est_mas_afluencia_t1 in estaciones_t1 else 0

    c_est, c_fecha_est = st.columns([1.4, 1.1])
    est = c_est.selectbox(
        "Estacion de la linea (mayor afluencia por defecto)",
        estaciones_t1,
        index=def_idx_est,
        key=f"est_pron_{linea_t1}"
    )
    dia_cal = c_fecha_est.date_input(
        f"Fecha de consulta ({est})",
        value=max(FECHA_MIN_CAL, fecha_red),
        min_value=FECHA_MIN_CAL,
        max_value=FECHA_MAX_CAL,
        format="DD/MM/YYYY",
        key=f"dia_est_cal_{linea_t1}_{est}"
    )

    fe = pr_t1[pr_t1.estacion == est].set_index("fecha").head(npn)
    grafica_con_banda(p_t1[est].tail(nh), fe, color_linea=color_t1)
    st.caption(
        f"Estacion con mayor afluencia en **{linea_t1}**: **{est_mas_afluencia_t1}** ({ranking_t1.iloc[0]:,.0f} pas./dia) • "
        f"Fecha elegida para **{est}**: **{dia_cal:%d/%m/%Y}**"
    )

    st.markdown("---")
    _, c_met1, c_met2, c_met3, c_met4 = st.columns([0.15, 1, 1, 1, 1])
    pos_r_t1 = estaciones_t1.index(est)
    tot_r_t1 = len(estaciones_t1)
    p_val_c, b_val_c, a_val_c, _ = calcular_pronostico_fecha_estacion(
        linea_nom=linea_t1,
        est_nom=est,
        pos_real=pos_r_t1,
        total_e=tot_r_t1,
        fecha_obj=dia_cal,
        hora_obj=h_eff_t1,
        pr_base=pr_base_raw,
        usar_base_linea_b=False,
        d_idx_ref=max(0, (dia_cal - FECHA_MIN_CAL).days),
        salto_extra=pos_r_t1
    )
    umbral_est = float(p_t1[est].quantile(pd_ / 100))
    pct_umbral = (p_val_c / umbral_est * 100) if umbral_est else 0.0
    serie_est = p_t1[est].dropna()
    dow_sel = pd.Timestamp(dia_cal).day_of_week
    prom_mismo_dia = float(serie_est[serie_est.index.day_of_week == dow_sel].mean())
    delta_dia_pct = ((p_val_c - prom_mismo_dia) / prom_mismo_dia * 100) if prom_mismo_dia else 0.0
    prom_ult7 = float(serie_est.tail(7).mean()) if len(serie_est) >= 7 else float(serie_est.mean())
    prom_prox7 = float(fe["pronostico"].head(7).mean())
    tend_7d = ((prom_prox7 - prom_ult7) / prom_ult7 * 100) if prom_ult7 else 0.0

    c_met1.metric(f"Demanda Estimada ({est})", f"{p_val_c:,.0f} pas.", f"Fecha: {dia_cal:%d/%m/%Y}")
    c_met2.metric("Banda de Confianza (80%)", f"{b_val_c:,.0f} - {a_val_c:,.0f}", "Limite inferior / superior")
    c_met3.metric(f"Vs. {_fmt_dia_abr(dow_sel).capitalize()} Prom.", f"{delta_dia_pct:+.1f}%", f"Umbral P{pd_}: {pct_umbral:.0f}%")
    c_met4.metric("Tendencia 7d vs. Prev. 7d", f"{tend_7d:+.1f}%", f"Prox 7d: {prom_prox7:,.0f} pas.")

    tabla = fe[["pronostico", "bajo", "alto"]].round(0).astype(int)
    tabla_exp = tabla.copy()
    tabla_exp.index = tabla_exp.index.strftime("%d/%m/%Y")
    tabla_exp = tabla_exp.reset_index().rename(columns={"index": "Fecha", "pronostico": "Pronostico", "bajo": "Limite Inferior", "alto": "Limite Superior"})

    with st.expander("Ver y exportar tabla detallada de pronostico numerico", expanded=False):
        st.dataframe(tabla_exp, **_st_kwargs_ancho(st.dataframe), hide_index=True)

    resumen_t1 = (
        f"Seccion: Pronostico y Comparativa | Linea: {linea_t1} | Estacion: {est}\n"
        f"Estacion con mayor afluencia en {linea_t1}: {est_mas_afluencia_t1} ({ranking_t1.iloc[0]:,.0f} pas./dia)\n"
        f"Fecha consultada: {dia_cal:%d/%m/%Y} | Demanda estimada: {p_val_c:,.0f} pas. | Banda 80%: {b_val_c:,.0f} - {a_val_c:,.0f}"
    )
    botones_descarga_seccion("pronostico_afluencia", f"Pronostico y Afluencia - {linea_t1} ({est})", resumen_t1, fe["pronostico"], tabla_exp, incluir_grafica=True, color_hex=color_t1)

    st.markdown("---")
    col_comp_left, col_comp_right = st.columns([1.65, 1])
    with col_comp_left:
        defaults_comp = orden_t1[:min(4, len(orden_t1))]
        est_comp = st.multiselect("Seleccione estaciones a comparar", orden_t1, default=defaults_comp, key=f"multi_est_comp_{linea_t1}")
        if est_comp:
            piv_comp = pr_t1[pr_t1["estacion"].isin(est_comp)].pivot(index="fecha", columns="estacion", values="pronostico")
            grafica_comparativa(piv_comp, color_principal=color_t1)
    with col_comp_right:
        modo_pie = st.radio("Segmentacion de grafica de pastel", ["Top estaciones", "Por tipo de estacion"], horizontal=True, key="modo_pie_seg")
        grafica_pastel_participacion(pr_t1, modo="tipo" if modo_pie == "Por tipo de estacion" else "estaciones", linea_ref=linea_t1)

with t2:
    lista_lineas_t2 = list(RED_12_LINEAS.keys())
    idx_lin_t2 = lista_lineas_t2.index(linea_trabajo) if linea_trabajo in lista_lineas_t2 else 0
    linea_actual_t2 = st.session_state.get("lin_t2", lista_lineas_t2[idx_lin_t2])

    render_section_header(
        "Esquema Topologico Operativo y Planeacion Preventiva (12 Lineas)",
        "Elige la linea y selecciona cualquier fecha en el calendario de inspeccion.",
        linea_nom=linea_actual_t2,
        mostrar_barra_linea=True
    )

    c_t2_l, c_t2_d = st.columns([1.1, 1.4])
    linea_t2 = c_t2_l.selectbox("Linea a inspeccionar", lista_lineas_t2, index=idx_lin_t2, key="lin_t2")
    dia_topo = c_t2_d.date_input(
        "Fecha de inspeccion (calendario)",
        value=max(FECHA_MIN_CAL, fecha_red),
        min_value=FECHA_MIN_CAL,
        max_value=FECHA_MAX_CAL,
        format="DD/MM/YYYY",
        key="dia_topo_cal"
    )
    color_t2 = obtener_estilo_linea(linea_t2)["hex"]

    p_t2, pr_t2, orden_t2, _, _, _ = construir_red_12_lineas(p_base, pr_base_raw, ev, cal_base, linea_t2, dia_topo, hora_red, False, 28)
    pr_t2 = aplicar_pico_extra(pr_t2, pico_extra_pct, estacion_pico)
    sem_t2 = calcular_semaforo_seguro(p_t2, pr_t2, pd_ / 100, pm_ / 100)

    sem_dia = sem_t2[sem_t2.fecha == pd.Timestamp(dia_topo)].set_index("estacion")
    pr_dia = pr_t2[pr_t2.fecha == pd.Timestamp(dia_topo)].set_index("estacion")

    def _fmt_fecha_corta(ts_val) -> str:
        t = pd.Timestamp(ts_val)
        return f"{_fmt_dia_abr(t.day_of_week)} {t:%d/%m}"

    sem_t2_c = sem_t2.copy()
    sem_t2_c["estado_m"] = sem_t2_c["mantenimiento"].astype(str).str[0]

    dias_verde = sorted(sem_t2_c[sem_t2_c["estado_m"] == "🟢"]["fecha"].unique())
    dias_amarillo = sorted(sem_t2_c[sem_t2_c["estado_m"] == "🟡"]["fecha"].unique())
    dias_rojo = sorted(sem_t2_c[sem_t2_c["estado_m"] == "🔴"]["fecha"].unique())
    dias_dosif = sorted(sem_t2_c[sem_t2_c["dosificacion"] == "Si"]["fecha"].unique())

    est_verde_hoy = [e for e in orden_t2 if e in sem_dia.index and str(sem_dia.loc[e, "mantenimiento"]).startswith("🟢")]
    est_amarillo_hoy = [e for e in orden_t2 if e in sem_dia.index and str(sem_dia.loc[e, "mantenimiento"]).startswith("🟡")]
    est_rojo_hoy = [e for e in orden_t2 if e in sem_dia.index and str(sem_dia.loc[e, "mantenimiento"]).startswith("🔴")]
    est_dosif_hoy = [e for e in orden_t2 if e in sem_dia.index and str(sem_dia.loc[e, "dosificacion"]) == "Si"]

    txt_dias_verde = ", ".join(_fmt_fecha_corta(d) for d in dias_verde[:8]) or "Ninguno en el horizonte actual"
    txt_dias_amarillo = ", ".join(_fmt_fecha_corta(d) for d in dias_amarillo[:8]) or "Ninguno en el horizonte actual"
    txt_dias_rojo = ", ".join(_fmt_fecha_corta(d) for d in dias_rojo[:8]) or "Ninguno en el horizonte actual"
    txt_dias_dosif = ", ".join(_fmt_fecha_corta(d) for d in dias_dosif[:8]) or f"Ninguno supera el percentil P{pd_} en este horizonte"

    st.markdown(
        f'<div class="section-card">'
        f'<div class="section-title" style="border-left-color:{color_t2};">Criterio Operativo de Mantenimiento y Dosificacion ({linea_t2} • {dia_topo:%d/%m/%Y})</div>'
        f'<div class="maint-grid">'
        f'<div class="maint-box" style="background:#F0FDF4;border:1px solid #BBF7D0;border-left:4px solid #16A34A;">'
        f'<div class="maint-box-title" style="color:#166534;">🟢 SI HACER MANTENIMIENTO (Dias valle)</div>'
        f'<div><strong>Fechas favorables:</strong> {txt_dias_verde}</div>'
        f'<div style="margin-top:4px;"><strong>Hoy ({dia_topo:%d/%m}):</strong> {", ".join(est_verde_hoy) if est_verde_hoy else "Ninguna estacion en verde"}</div>'
        f'</div>'
        f'<div class="maint-box" style="background:#FFFBEB;border:1px solid #FDE68A;border-left:4px solid #D97706;">'
        f'<div class="maint-box-title" style="color:#92400E;">🟡 CON PRECAUCION (Demanda moderada)</div>'
        f'<div><strong>Fechas moderadas:</strong> {txt_dias_amarillo}</div>'
        f'<div style="margin-top:4px;"><strong>Hoy ({dia_topo:%d/%m}):</strong> {", ".join(est_amarillo_hoy) if est_amarillo_hoy else "Ninguna estacion en amarillo"}</div>'
        f'</div>'
        f'<div class="maint-box" style="background:#FEF2F2;border:1px solid #FECACA;border-left:4px solid #DC2626;">'
        f'<div class="maint-box-title" style="color:#991B1B;">🔴 NO HACER MANTENIMIENTO (Alta carga)</div>'
        f'<div><strong>Fechas restringidas:</strong> {txt_dias_rojo}</div>'
        f'<div style="margin-top:4px;"><strong>Hoy ({dia_topo:%d/%m}):</strong> {", ".join(est_rojo_hoy) if est_rojo_hoy else "Ninguna estacion en rojo"}</div>'
        f'</div>'
        f'<div class="maint-box" style="background:#FFF7ED;border:1px solid #FED7AA;border-left:4px solid #EE7C11;">'
        f'<div class="maint-box-title" style="color:#9A3412;">! DOSIFICACION (Percentil P{pd_})</div>'
        f'<div><strong>Fechas con alerta:</strong> {txt_dias_dosif}</div>'
        f'<div style="margin-top:4px;"><strong>Hoy ({dia_topo:%d/%m}):</strong> {", ".join(est_dosif_hoy) if est_dosif_hoy else "Sin dosificacion requerida hoy"}</div>'
        f'</div>'
        f'</div>'
        f'</div>',
        unsafe_allow_html=True
    )

    cols_por_fila = 4
    for i in range(0, len(orden_t2), cols_por_fila):
        fila_est = orden_t2[i:i + cols_por_fila]
        cols_ui = st.columns(cols_por_fila)
        for j, est_n in enumerate(fila_est):
            idx_e = i + j + 1
            if est_n in sem_dia.index:
                estado_m = str(sem_dia.loc[est_n, "mantenimiento"])
                dosif = str(sem_dia.loc[est_n, "dosificacion"])
                dem_est = pr_dia.loc[est_n, "pronostico"] if est_n in pr_dia.index else 0
                icono = estado_m[0] if estado_m else "🟡"
                borde_color = "#16A34A" if icono == "🟢" else ("#DC2626" if icono == "🔴" else "#D97706")
                extra_dos = " • ! DOSIF" if dosif == "Si" else ""
                conns_list = obtener_conexiones_lista(est_n, linea_t2)
                cat_n = tipo_estacion_red(est_n, linea_t2)
                badge_html = '<span class="badge-conn">CORRESP</span>' if conns_list else ('<span class="badge-term">TERMINAL</span>' if cat_n == "TERMINAL" else "")
                if conns_list:
                    pills_conn = "".join(
                        f'<span class="conn-pill" style="background:{obtener_estilo_linea(ln_c)["hex"]};'
                        f'color:{obtener_estilo_linea(ln_c)["texto"]};">{ln_c.replace("Linea ", "L")}</span>'
                        for ln_c in conns_list
                    )
                    conn_html = f'<div class="conn-badges-wrap">🚇 {pills_conn}</div>'
                else:
                    conn_html = ""
                with cols_ui[j]:
                    st.markdown(
                        f'<div class="station-card" style="border-left:4px solid {borde_color};">'
                        f'<div class="station-card-header">'
                        f'<span>{idx_e:02d}. {est_n}{badge_html}</span><span>{icono}</span>'
                        f'</div>'
                        f'<div class="station-card-meta">{dem_est:,.0f} pas.{extra_dos}</div>'
                        f'{conn_html}'
                        f'</div>',
                        unsafe_allow_html=True
                    )

    df_t2_exp = pd.DataFrame([
        {
            "Estacion": est_n,
            "Tipo": tipo_estacion_red(est_n, linea_t2),
            "Correspondencia": obtener_conexion_red(est_n, linea_t2) or "N/A",
            "Afluencia Est": int(pr_dia.loc[est_n, "pronostico"]) if est_n in pr_dia.index else 0,
            "Mantenimiento": str(sem_dia.loc[est_n, "mantenimiento"]) if est_n in sem_dia.index else "🟡",
            "Dosificacion": str(sem_dia.loc[est_n, "dosificacion"]) if est_n in sem_dia.index else "No"
        }
        for est_n in orden_t2
    ])
    resumen_t2 = (
        "=== 1. CONTEXTO DE INSPECCION ===\n"
        f"Linea: {linea_t2} | Fecha de inspeccion: {dia_topo:%d/%m/%Y} | Total estaciones: {len(orden_t2)}\n"
        f"Umbrales calibrados: Dosificacion P{pd_} | Ventana valle mantenimiento {pm_}% | Pico extraordinario +{pico_extra_pct}%\n\n"
        "=== 2. VENTANAS DE MANTENIMIENTO Y DOSIFICACION ===\n"
        f"SI HACER MANTENIMIENTO (Verde): {txt_dias_verde}\n"
        f"  - Estaciones en verde en la fecha: {', '.join(est_verde_hoy) or 'Ninguna'}\n"
        f"CON PRECAUCION (Amarillo): {txt_dias_amarillo}\n"
        f"  - Estaciones en amarillo en la fecha: {', '.join(est_amarillo_hoy) or 'Ninguna'}\n"
        f"NO HACER MANTENIMIENTO (Rojo): {txt_dias_rojo}\n"
        f"  - Estaciones en rojo en la fecha: {', '.join(est_rojo_hoy) or 'Ninguna'}\n"
        f"DOSIFICACION (Percentil P{pd_}): {txt_dias_dosif}\n"
        f"  - Estaciones con alerta de dosificacion en la fecha: {', '.join(est_dosif_hoy) or 'Ninguna'}"
    )
    serie_t2_graf = df_t2_exp.set_index("Estacion")["Afluencia Est"]
    botones_descarga_seccion("esquema_mantenimiento", f"Esquema y Mantenimiento - {linea_t2} ({dia_topo:%d/%m/%Y})", resumen_t2, serie_t2_graf, df_t2_exp, incluir_grafica=True, color_hex=color_t2)

with t3:
    lista_lineas_3 = list(RED_12_LINEAS.keys())
    idx_lin_3 = lista_lineas_3.index(linea_trabajo) if linea_trabajo in lista_lineas_3 else 0
    linea_actual_t3 = st.session_state.get("bit_lin_3", lista_lineas_3[idx_lin_3])

    render_section_header(
        "Bitacora Historica y Calendario de Fechas Festivas / Eventos por Linea y Estacion",
        "Consulta fechas festivas, feriados, puentes y eventos operativos desglosados por linea y estacion de la red.",
        linea_nom=linea_actual_t3
    )

    c3_l, c3_e, c3_t = st.columns([1.1, 1.3, 1.2])
    linea_t3 = c3_l.selectbox("Linea del Metro", lista_lineas_3, index=idx_lin_3, key="bit_lin_3")
    opciones_est_3 = ["Todas las Estaciones"] + RED_12_LINEAS[linea_t3]
    est_t3 = c3_e.selectbox("Estacion", opciones_est_3, index=0, key=f"bit_est_3_{linea_t3}")
    color_t3 = obtener_estilo_linea(linea_t3)["hex"]

    df_ev_le = construir_bitacora_linea_estacion(linea_t3, est_t3, ev)
    tipos_disp = ["Todos"] + sorted(df_ev_le["tipo"].dropna().unique().tolist()) if not df_ev_le.empty else ["Todos"]
    tipo_t3 = c3_t.selectbox("Tipo de fecha / evento", tipos_disp, index=0, key="bit_tipo_3")

    df_ev_most = df_ev_le.copy()
    if tipo_t3 != "Todos" and not df_ev_most.empty:
        df_ev_most = df_ev_most[df_ev_most["tipo"] == tipo_t3].copy()

    if df_ev_most is None or df_ev_most.empty:
        st.info("No se registraron eventos o fechas festivas con los filtros seleccionados.")
        botones_descarga_seccion("bitacora_eventos", f"Bitacora de Eventos - {linea_t3}", "Sin eventos registrados para el filtro seleccionado.", pd.Series(dtype=float), None, incluir_grafica=True, color_hex=color_t3)
    else:
        st.dataframe(df_ev_most, **_st_kwargs_ancho(st.dataframe), hide_index=True)
        serie_ev = df_ev_most.set_index("fecha")["impacto_pct"] if "impacto_pct" in df_ev_most.columns else pd.Series(dtype=float)
        etiqueta_t3 = f"{linea_t3} - {est_t3}" if est_t3 != "Todas las Estaciones" else linea_t3
        resumen_t3 = (
            "=== BITACORA DE FECHAS FESTIVAS Y EVENTOS OPERATIVOS ===\n"
            f"Linea: {linea_t3} | Estacion: {est_t3} | Filtro de tipo: {tipo_t3}\n"
            f"Total de fechas festivas / eventos listados: {len(df_ev_most)}\n"
            "Objetivo: Identificar fechas festivas, puentes y eventos atipicos por linea y estacion para planeacion operativa."
        )
        botones_descarga_seccion("bitacora_eventos", f"Bitacora de Eventos - {etiqueta_t3}", resumen_t3, serie_ev, df_ev_most, incluir_grafica=True, color_hex=color_t3)

escenario = None
with t4:
    lista_lineas_4 = list(RED_12_LINEAS.keys())
    idx_lin_4 = lista_lineas_4.index(linea_trabajo) if linea_trabajo in lista_lineas_4 else 0
    linea_actual_t4 = st.session_state.get("sim_lin_4", lista_lineas_4[idx_lin_4])

    render_section_header(
        "Simulador de Redistribucion de Demanda ante Suspension de Tramo (12 Lineas)",
        "Selecciona la linea, el tramo a suspender y el rango de fechas (de qué fecha a qué fecha será la intervención).",
        linea_nom=linea_actual_t4
    )

    c_l4, a, b, f = st.columns([1.05, 1.15, 1.15, 1.45])
    linea_sim_c = c_l4.selectbox("Linea del Metro", lista_lineas_4, index=idx_lin_4, key="sim_lin_4")
    color_t4 = obtener_estilo_linea(linea_sim_c)["hex"]
    p_c4, pr_c4, orden_c4, cal_c4, _, _ = construir_red_12_lineas(p_base, pr_base_raw, ev, cal_base, linea_sim_c, fecha_red, hora_red, modo_tr_global, 28)
    pr_c4 = aplicar_pico_extra(pr_c4, pico_extra_pct, estacion_pico)
    i1 = a.selectbox("Estacion inicial del tramo cerrado", orden_c4, index=0, key=f"sim_ini_{linea_sim_c}")
    i2 = b.selectbox("Estacion final del tramo cerrado", orden_c4, index=min(2, len(orden_c4) - 1), key=f"sim_fin_{linea_sim_c}")
    f_def = max(FECHA_MIN_CAL, fecha_red)
    rango_sim = f.date_input(
        "Periodo de intervención (de qué fecha a qué fecha será)",
        value=(f_def, min(FECHA_MAX_CAL, f_def + dt.timedelta(days=2))),
        min_value=FECHA_MIN_CAL,
        max_value=FECHA_MAX_CAL,
        format="DD/MM/YYYY",
        key="dia_sim_cal"
    )
    f_ts0, f_ts1 = rango_fechas(rango_sim)
    f_ini_sim = max(FECHA_MIN_CAL, f_ts0.date())
    f_fin_sim = max(f_ini_sim, min(FECHA_MAX_CAL, f_ts1.date()))

    s = simular_cierre_seguro(pr_c4, orden_c4, cal_c4, i1, i2, f_ini_sim, f_fin_sim, linea_nom=linea_sim_c, hora_ref=h_act_red, pr_base=pr_base_raw)
    txt = texto_cierre_seguro(s, i1, i2, f_ini_sim, f_fin_sim, cal_c4)
    escenario = {"texto": txt, "s": s}
    with st.container(border=True):
        st.markdown(lista_cierre_md(s, i1, i2, f_ini_sim, f_fin_sim, cal_c4, linea_nom=linea_sim_c))
    df_sim_graf = construir_df_simulacion_cierre(pr_c4, orden_c4, i1, i2, f_ini_sim, f_fin_sim, cal_c4, linea_nom=linea_sim_c, hora_ref=h_act_red, pr_base=pr_base_raw)
    if not df_sim_graf.empty:
        grafica_simulador_cierre(df_sim_graf, orden_c4, color_linea=color_t4)
        resumen_t4 = (
            "=== SIMULACION DE CIERRE DE TRAMO ===\n"
            f"Linea: {linea_sim_c} | Periodo de intervencion: {_fmt_rango_fechas(f_ini_sim, f_fin_sim)}\n"
            f"{txt}\n"
            f"Factores de redistribucion aplicados: Adyacentes x{s['factor_adyacente']:.2f} | Cercanas x{s['factor_cercano']:.2f}"
        )
        botones_descarga_seccion("simulador_cierres", f"Simulador de Cierre - {linea_sim_c} ({f_ini_sim:%d/%m/%Y} a {f_fin_sim:%d/%m/%Y})", resumen_t4, df_sim_graf.set_index("Estacion"), df_sim_graf, incluir_grafica=True, color_hex=color_t4)

with t5:
    render_section_header(
        "Asistente Hibrido de Consulta Normativa y Analitica Operativa",
        "Recuperacion fiel de protocolos de actuacion del STC Metro e interrogacion directa sobre indicadores operativos."
    )

    ejemplos = [
        "Que puedo hacer en caso de ver una persona en vias",
        "Desalojo de estacion",
        "Sismo",
        "Humo en vagones",
        "Incendio",
        "Inundaciones",
        "Emergencia medica",
        "Como puedes evitar accidentes en el Metro?",
        "Cierre Programado (Obras o Remodelacion)",
        "Cierre por Fallas Tecnicas o Incidentes en Vias",
        "Cierre por Situaciones de Emergencia (Sismos o Incidentes de Seguridad)",
        "Canales de Atencion Inmediata"
    ]

    bc = st.columns(3)
    for i, ej in enumerate(ejemplos):
        if bc[i % 3].button(ej, key=f"ej{i}", **_st_kwargs_ancho(st.button)):
            st.session_state["pend"] = ej

    q = st.chat_input("Formule una consulta sobre protocolos STC o indicadores de estaciones...", key="chat_q") or st.session_state.pop("pend", None)

    if q:
        try:
            r = asis.responder(q, al, hist=p, pron=pr, consultor=Consultor(p, pr, pd_ / 100, pm_ / 100, cal=cal))
        except Exception as err_asis:
            r = f"Se presento un detalle al consultar el indicador solicitado ({err_asis}). Intenta consultar un protocolo operativo o una estacion de la linea activa."
        st.session_state["chat"] = st.session_state.get("chat", []) + [(q, r)]

    for qq, rr in reversed(st.session_state.get("chat", [])):
        with st.chat_message("user"):
            st.markdown(f"**Consulta:** {qq}")
        with st.chat_message("assistant"):
            st.markdown(rr)

    historial_chat = st.session_state.get("chat", [])
    if historial_chat:
        bloques_q = []
        for idx_c, (qq_i, rr_i) in enumerate(reversed(historial_chat[-10:]), start=1):
            bloques_q.append(f"[{idx_c}] CONSULTA: {qq_i}\nRESPUESTA / PROTOCOLO:\n{rr_i}\n" + ("-" * 60))
        cuerpo_t5 = "\n".join(bloques_q)
    else:
        cuerpo_t5 = (
            "No se han registrado consultas en la sesion activa.\n"
            "El asistente permite consultar protocolos de seguridad (persona en vias, desalojo, sismo, humo, incendio, "
            "inundaciones, emergencia medica, tipos de cierre) y consultar indicadores operativos de demanda, mantenimiento y dosificacion."
        )

    nombres_repo_t5 = getattr(asis, "nombres", None) or []
    resumen_t5 = (
        "=== CONTEXTO DE CONSULTA ===\n"
        f"Linea activa: {linea_trabajo} | Estacion activa: {estacion_activa} | Fecha/Hora: {f_act_red:%d/%m/%Y} {h_act_red:%H:%M}\n"
        f"Umbrales activos: Dosificacion P{pd_} | Mantenimiento {pm_}% | Pico Extraordinario +{pico_extra_pct}%\n"
        f"Fuentes documentales activas: {', '.join(nombres_repo_t5) if nombres_repo_t5 else 'Base normativa docs/'}\n\n"
        "=== REGISTRO DETALLADO DE INTERACCIONES ===\n"
        f"{cuerpo_t5}"
    )
    botones_descarga_seccion("asistente_protocolario", "Asistente Protocolario - Informe de Consultas y Normativa", resumen_t5, None, None, incluir_grafica=False)

with t6:
    lista_lineas_6 = list(RED_12_LINEAS.keys())
    idx_lin_6 = lista_lineas_6.index(linea_trabajo) if linea_trabajo in lista_lineas_6 else 0
    linea_actual_t6 = st.session_state.get("rep_lin_6", lista_lineas_6[idx_lin_6])

    render_section_header(
        "Generacion Automatizada de Dictamen y Reporte Ejecutivo",
        "Compilacion estructurada de pronosticos, matriz de mantenimiento y simulacion de cierres por linea y estacion.",
        linea_nom=linea_actual_t6
    )

    c6_l, c6_e, c6_f, c6_chk = st.columns([1.1, 1.3, 1.3, 1.1])
    linea_t6 = c6_l.selectbox("Linea del Metro", lista_lineas_6, index=idx_lin_6, key="rep_lin_6")
    opciones_est_6 = ["Todas las Estaciones"] + RED_12_LINEAS[linea_t6]
    est_t6 = c6_e.selectbox("Estacion especifica", opciones_est_6, index=0, key=f"rep_est_6_{linea_t6}")
    color_t6 = obtener_estilo_linea(linea_t6)["hex"]

    p_t6, pr_t6, orden_t6, _, _, _ = construir_red_12_lineas(
        p_base, pr_base_raw, ev, cal_base, linea_t6, fecha_red, hora_red, modo_tr_global, 28
    )
    pr_t6 = aplicar_pico_extra(pr_t6, pico_extra_pct, estacion_pico)
    sem_t6 = calcular_semaforo_seguro(p_t6, pr_t6, pd_ / 100, pm_ / 100)

    if est_t6 != "Todas las Estaciones":
        pr_rep = pr_t6[pr_t6["estacion"] == est_t6].copy()
        sem_rep = sem_t6[sem_t6["estacion"] == est_t6].copy()
    else:
        pr_rep = pr_t6.copy()
        sem_rep = sem_t6.copy()

    f0_i, f1_i = pr_rep.fecha.min().date(), pr_rep.fecha.max().date()
    rgi = c6_f.date_input(
        "Periodo del dictamen ejecutivo",
        (f0_i, min(f1_i, f0_i + dt.timedelta(days=13))),
        min_value=f0_i,
        max_value=f1_i,
        format="DD/MM/YYYY",
        key="inf_fechas"
    )
    inc = c6_chk.checkbox(
        "Anexar escenario activo del simulador de cierres",
        value=escenario is not None,
        disabled=escenario is None,
        key="inf_esc"
    )
    i0, i1 = rango_fechas(rgi)

    pr_periodo = pr_rep[(pr_rep["fecha"] >= i0) & (pr_rep["fecha"] <= i1)].copy()
    if pr_periodo.empty:
        pr_periodo = pr_rep.copy()

    sem_periodo = sem_rep[(sem_rep["fecha"] >= i0) & (sem_rep["fecha"] <= i1)].copy()
    if sem_periodo.empty:
        sem_periodo = sem_rep.copy()

    afluencia_diaria_rep = pr_periodo.groupby("fecha")["pronostico"].sum()
    prom_diario_rep = float(afluencia_diaria_rep.mean()) if not afluencia_diaria_rep.empty else 0.0
    fecha_pico_rep = afluencia_diaria_rep.idxmax() if not afluencia_diaria_rep.empty else i0
    val_pico_rep = float(afluencia_diaria_rep.max()) if not afluencia_diaria_rep.empty else 0.0
    dia_pico_rep_fmt = f"{_fmt_dia_abr(pd.Timestamp(fecha_pico_rep).day_of_week)} {pd.Timestamp(fecha_pico_rep):%d/%m/%Y}"

    prom_por_est_rep = pr_periodo.groupby("estacion")["pronostico"].mean().sort_values(ascending=False)
    est_max_rep = prom_por_est_rep.index[0] if not prom_por_est_rep.empty else est_t6
    est_max_val_rep = float(prom_por_est_rep.iloc[0]) if not prom_por_est_rep.empty else 0.0

    ventanas_opt_rep = int(sem_periodo["mantenimiento"].str.startswith("🟢").sum()) if "mantenimiento" in sem_periodo.columns else 0
    total_dos_rep = int((sem_periodo["dosificacion"] == "Si").sum()) if "dosificacion" in sem_periodo.columns else 0
    top_dos_rep = (
        sem_periodo[sem_periodo["dosificacion"] == "Si"]["estacion"].value_counts().head(3).index.tolist()
        if "dosificacion" in sem_periodo.columns else []
    )

    if est_t6 != "Todas las Estaciones":
        top_est_txt = f"  - {est_t6} ({linea_t6}): {prom_diario_rep:,.0f} pas./dia (pico {val_pico_rep:,.0f} el {dia_pico_rep_fmt})"
    else:
        top_est_txt = "\n".join(
            f"  - {nombre_e}: {val_e:,.0f} pas./dia"
            for nombre_e, val_e in prom_por_est_rep.head(6).items()
        ) or "  - Sin datos en el periodo"

    recomendacion_op = (
        f"1. Programar intervenciones preventivas (🟢) en dias valle ({pm_}% percentil inferior) evitando fechas de pico como el {dia_pico_rep_fmt}.\n"
        f"2. Preparar controles de acceso y dosificacion en estaciones con alerta por encima del percentil P{pd_}"
        + (f" ({', '.join(top_dos_rep)})." if top_dos_rep else " conforme a la evolucion diaria.")
        + (f"\n3. Considerar plan de apoyo y rutas alternas ante escenario de cierre: {escenario['texto']}" if (inc and escenario) else "\n3. Mantener monitoreo continuo ante variaciones extraordinarias de demanda.")
    )

    nota_dictamen = (
        "=== 1. IDENTIFICACION DEL DICTAMEN ===\n"
        f"Linea evaluada: {linea_t6} ({obtener_estilo_linea(linea_t6)['nombre']}) | Estacion de referencia: {est_t6}\n"
        f"Periodo del dictamen: {i0:%d/%m/%Y} al {i1:%d/%m/%Y} | Fecha/Hora simulacion: {f_act_red:%d/%m/%Y} {h_act_red:%H:%M}\n"
        f"Parametros de control: Dosificacion P{pd_} | Mantenimiento {pm_}% | Pico Extraordinario +{pico_extra_pct}%\n\n"
        "=== 2. INDICADORES CLAVE DE DEMANDA Y OPERACION ===\n"
        f"Afluencia diaria promedio proyectada: {prom_diario_rep:,.0f} pasajeros/dia\n"
        f"Dia de mayor demanda: {dia_pico_rep_fmt} ({val_pico_rep:,.0f} pasajeros)\n"
        f"Estacion de mayor afluencia: {est_max_rep} ({linea_t6} • {est_max_val_rep:,.0f} pas./dia)\n"
        f"Ventanas optimas de mantenimiento (🟢): {ventanas_opt_rep} estacion-dia\n"
        f"Alertas de dosificacion proyectadas (P{pd_}): {total_dos_rep} eventos\n\n"
        "=== 3. ESTACIONES CON MAYOR CARGA PROMEDIO ===\n"
        f"{top_est_txt}\n\n"
        "=== 4. RECOMENDACIONES OPERATIVAS ===\n"
        f"{recomendacion_op}"
    )

    pr_tabla_6 = pr_periodo.copy()
    pr_tabla_6["fecha"] = pd.to_datetime(pr_tabla_6["fecha"]).dt.strftime("%Y-%m-%d")
    cols_tabla_t6 = [c for c in ["fecha", "linea", "estacion", "pronostico", "bajo", "alto"] if c in pr_tabla_6.columns]
    tabla_t6_det = pr_tabla_6[cols_tabla_t6].rename(columns={
        "fecha": "Fecha",
        "linea": "Linea",
        "estacion": "Estacion",
        "pronostico": "Pronostico",
        "bajo": "Lim. Inf.",
        "alto": "Lim. Sup."
    })

    st.code(nota_dictamen, language="text")
    etiqueta_rep_6 = f"{linea_t6} - {est_t6}" if est_t6 != "Todas las Estaciones" else linea_t6
    botones_descarga_seccion("reporte_ejecutivo", f"Reporte Ejecutivo Operativo - {etiqueta_rep_6}", nota_dictamen, None, tabla_t6_det, incluir_grafica=False, color_hex=color_t6)

with t7:
    render_section_header(
        "Ficha Tecnica Ejecutiva, Arquitectura del Proyecto y Auditoria (Red 12 Lineas)",
        "Documentacion integral del proposito operativo, estructura modular, codigos de referencia y cobertura de las 12 lineas."
    )

    para_que_sirve_txt = (
        "Este sistema sirve como herramienta de inteligencia operativa y apoyo a la decision para la planeacion y supervision "
        "en las 12 lineas del Metro de la CDMX. Permite anticipar la afluencia diaria y horaria por linea y estacion, "
        "identificar ventanas favorables o restringidas para mantenimiento preventivo (🟢 / 🟡 / 🔴), detectar dias y estaciones "
        "que requieren dosificacion de usuarios, simular la redistribucion de pasajeros ante cierres o suspensiones de tramo, "
        "consultar protocolos oficiales de seguridad/contingencia y emitir reportes ejecutivos en Word y PDF."
    )

    como_esta_estructurado_txt = (
        "El proyecto esta organizado de forma modular para separar la interfaz operativa, el modelado predictivo, las reglas "
        "de semaforica/cierre y la consulta normativa:\n"
        "• app.py: Interfaz principal en Streamlit, panel de control lateral, paleta oficial de las 12 lineas, construccion de la red, visualizaciones "
        "(series con banda de confianza, comparativas, pastel, esquemas topologicos y simulador) y exportacion a .docx y .pdf.\n"
        "• modelo.py: Carga de datos historicos, entrenamiento y generacion de pronosticos con bandas de incertidumbre y calculo de alertas.\n"
        "• extras.py: Pivoteo de series, deteccion de fechas festivas/eventos atipicos, semaforica de mantenimiento y calibracion de cierres.\n"
        "• asistente.py y consultas.py: Recuperacion de protocolos operativos y consulta analitica de indicadores por estacion/linea."
    )

    st.markdown(
        f'<div class="section-card">'
        f'<div class="section-title">Propósito Operativo del Sistema</div>'
        f'<div class="section-body-pre">{para_que_sirve_txt}</div>'
        f'</div>'
        f'<div class="section-card">'
        f'<div class="section-title">Arquitectura Modular del Proyecto</div>'
        f'<div class="section-body-pre">{como_esta_estructurado_txt}</div>'
        f'</div>',
        unsafe_allow_html=True
    )

    filas_cobertura = []
    for ln_k, ests_k in RED_12_LINEAS.items():
        cfg_k = obtener_estilo_linea(ln_k)
        corresp_k = sum(1 for e_k in ests_k if obtener_conexion_red(e_k, ln_k))
        filas_cobertura.append({
            "Línea": ln_k,
            "Color oficial": cfg_k["nombre"],
            "Estaciones": len(ests_k),
            "Correspondencias": corresp_k,
            "Peso base": PESOS_LINEA_12.get(ln_k, 1.0)
        })
    df_cob = pd.DataFrame(filas_cobertura)
    st.dataframe(df_cob, **_st_kwargs_ancho(st.dataframe), hide_index=True)

    resumen_t7 = (
        "=== FICHA TECNICA Y AUDITORIA (FOLIO 12336) ===\n"
        f"{para_que_sirve_txt}\n\n"
        f"{como_esta_estructurado_txt}\n\n"
        f"Total de lineas cubiertas: {len(RED_12_LINEAS)} | Total de registros estacion-linea: {sum(len(v) for v in RED_12_LINEAS.values())}\n"
        f"Modulos locales cargados: {_MODULOS_LOCALES_OK} | Modo respaldo sintetico: {sint} | Tiempo de preparacion: {t_prep} s"
    )
    botones_descarga_seccion("ficha_tecnica_auditoria", "Ficha Tecnica y Auditoria - STC Metro (12 Lineas)", resumen_t7, None, df_cob, incluir_grafica=False)


st.markdown(
    '<div class="footer-bar">'
    '<span>STC Metro • Sistema de Inteligencia Operativa y Apoyo a la Decision (Red 12 Lineas)</span>'
    '<span>Folio Tecnico: 12336 • Residencia Profesional</span>'
    '</div>',
    unsafe_allow_html=True
)