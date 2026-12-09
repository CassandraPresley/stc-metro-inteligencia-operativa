"""Pronóstico y alertas para la Línea B del Metro CDMX (prototipo).
Datos reales: CSV 'afluencia diaria simple' de datos.cdmx.gob.mx
(columnas esperadas: fecha, linea, estacion, afluencia). Sin CSV usa datos SINTÉTICOS."""
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

ESTACIONES = ["Buenavista","Guerrero","Garibaldi","Lagunilla","Tepito","Morelos","San Lázaro",
 "Ricardo Flores Magón","Romero Rubio","Oceanía","Deportivo Oceanía","Bosque de Aragón",
 "Villa de Aragón","Nezahualcóyotl","Impulsora","Río de los Remedios","Múzquiz","Ecatepec",
 "Olímpica","Plaza Aragón","Ciudad Azteca"]
FERIADOS = {"01-01","05-01","09-16","11-20","12-25"}

def datos_sinteticos(inicio="2022-01-01", fin="2026-09-30", semilla=7):
    rng = np.random.default_rng(semilla)
    fechas = pd.date_range(inicio, fin)
    filas = []
    for i, e in enumerate(ESTACIONES):
        base = rng.uniform(6000, 42000)
        for f in fechas:
            v = base * (0.62 if f.dayofweek == 6 else 0.8 if f.dayofweek == 5 else 1.0)
            v *= 1 + 0.08 * np.sin(2 * np.pi * f.dayofyear / 365)
            if f.strftime("%m-%d") in FERIADOS: v *= 0.6
            filas.append((f, "Línea B", e, max(0, v * rng.normal(1, 0.06))))
    return pd.DataFrame(filas, columns=["fecha","linea","estacion","afluencia"])

DESDE = "2022-01-01"   # 2021 aún muestra recuperación posterior a la pandemia; ajústelo si lo desea

def _arreglar(t):
    """Corrige texto con codificación doble (p. ej. 'LÃ­nea' -> 'Línea')."""
    if not isinstance(t, str): return t
    try: return t.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError): return t

def cargar(ruta=None):
    """CSV 'Afluencia Diaria del Metro (Simple)': fecha, mes, anio, linea, estacion, tipo_pago, afluencia.
    Hay una fila por tipo de pago, así que se suman. Acepta un CSV o una carpeta con varios."""
    import glob, os
    ruta = ruta.strip().strip('"').strip("'") if ruta else ruta   # acepta rutas pegadas con comillas
    if not ruta: return datos_sinteticos(), True
    rutas = sorted(glob.glob(os.path.join(ruta, "*.csv"))) if os.path.isdir(ruta) else [ruta]
    partes = []
    for r in rutas:
        try: d = pd.read_csv(r, usecols=lambda c: c.strip().lower() in ("fecha","linea","estacion","afluencia"))
        except UnicodeDecodeError: d = pd.read_csv(r, encoding="latin-1", usecols=lambda c: c.strip().lower() in ("fecha","linea","estacion","afluencia"))
        d.columns = [c.strip().lower() for c in d.columns]; partes.append(d)
    d = pd.concat(partes, ignore_index=True)
    d["linea"] = d["linea"].map(_arreglar).astype(str).str.strip()
    d = d[d["linea"].str.upper().str.endswith(" B")].copy()
    d["estacion"] = d["estacion"].map(_arreglar).astype(str).str.strip()
    d["fecha"] = pd.to_datetime(d["fecha"], errors="coerce")
    d["afluencia"] = pd.to_numeric(d["afluencia"], errors="coerce")
    d = d.dropna(subset=["fecha", "afluencia"]); d = d[d["fecha"] >= DESDE]
    if d.empty: raise ValueError("Sin filas de la Línea B: revise el archivo y la variable DESDE.")
    d = d.groupby(["fecha","estacion"], as_index=False).afluencia.sum()
    d["linea"] = "Línea B"
    return d[["fecha","linea","estacion","afluencia"]], False

def _feats(fechas, est_idx, lag7, lag14, media7):
    f = pd.DatetimeIndex(fechas)
    return pd.DataFrame({"dow": f.dayofweek, "mes": f.month, "dia": f.day,
        "feriado": [int(x.strftime("%m-%d") in FERIADOS) for x in f],
        "est": est_idx, "lag7": lag7, "lag14": lag14, "media7": media7})

def entrenar(datos, dias_prueba=60, excluir=()):
    """excluir: fechas de eventos (cierres, días atípicos) que no deben influir en el aprendizaje."""
    p = datos.pivot_table(index="fecha", columns="estacion", values="afluencia").asfreq("D")
    ex = p.index.intersection(pd.DatetimeIndex(list(excluir)))
    p.loc[ex] = np.nan; p = p.interpolate().bfill()
    filas = []
    for j, e in enumerate(p.columns):
        s = p[e]
        x = _feats(p.index, j, s.shift(7), s.shift(14), s.shift(1).rolling(7).mean())
        x["y"] = s.values; x["fecha"] = p.index; filas.append(x)
    t = pd.concat(filas).dropna()
    corte = p.index.max() - pd.Timedelta(days=dias_prueba)
    tr, te = t[t.fecha <= corte], t[t.fecha > corte]
    cols = [c for c in t.columns if c not in ("y","fecha")]
    kw = dict(max_iter=300, learning_rate=0.08, early_stopping=False, random_state=0)
    mod = {"p": HistGradientBoostingRegressor(**kw).fit(tr[cols], tr.y),
           "lo": HistGradientBoostingRegressor(loss="quantile", quantile=0.1, **kw).fit(tr[cols], tr.y),
           "hi": HistGradientBoostingRegressor(loss="quantile", quantile=0.9, **kw).fit(tr[cols], tr.y)}
    te = te[~te.fecha.isin(ex)]   # se evalúa solo en días sin eventos extraordinarios
    mae_m = float(np.mean(np.abs(mod["p"].predict(te[cols]) - te.y)))
    mae_b = float(np.mean(np.abs(te.lag7 - te.y)))   # base: mismo día de la semana pasada
    cob = float(np.mean((te.y >= mod["lo"].predict(te[cols])) & (te.y <= mod["hi"].predict(te[cols]))))
    return mod, cols, p, {"mae_modelo": mae_m, "mae_base": mae_b, "mejora_pct": 100*(1-mae_m/mae_b), "cobertura_pct": 100*cob}

def pronosticar(m, cols, p, dias=28):
    h = p.copy(); sal = []
    for _ in range(dias):
        f = h.index.max() + pd.Timedelta(days=1); fila = {}
        for j, e in enumerate(h.columns):
            s = h[e]
            x = _feats([f], j, s.iloc[-7], s.iloc[-14], s.iloc[-7:].mean())[cols]
            v = float(m["p"].predict(x)[0]); fila[e] = v
            sal.append((f, e, v, min(v, float(m["lo"].predict(x)[0])), max(v, float(m["hi"].predict(x)[0]))))
        h.loc[f] = pd.Series(fila)
    return pd.DataFrame(sal, columns=["fecha","estacion","pronostico","bajo","alto"])

def alertas(hist, pron, pct_dosif=0.90, pct_mant=0.25):
    """Reglas de ejemplo (a validar con el área): estación >P90 de su mismo día de semana (último año) = reforzar
    dosificación; día de menor afluencia del periodo pronosticado (25 % más bajo) = ventana candidata para mantenimiento."""
    out = []
    tot = pron.groupby("fecha").pronostico.sum()
    h = hist.tail(365).copy(); h["dow"] = h.index.dayofweek
    for f, g in pron.groupby("fecha"):
        hd = h[h.dow == f.dayofweek].drop(columns="dow")
        for _, r in g.iterrows():
            if r.pronostico > hd[r.estacion].quantile(pct_dosif):
                out.append((f, r.estacion, "Reforzar dosificación", f"{r.pronostico:,.0f} > percentil {pct_dosif*100:.0f} del último año"))
        if g.pronostico.sum() <= tot.quantile(pct_mant):
            out.append((f, "Toda la línea", "Ventana de mantenimiento", "Entre los días de menor afluencia del periodo"))
    return pd.DataFrame(out, columns=["fecha","donde","recomendacion","motivo"])

if __name__ == "__main__":
    d, sint = cargar(); m, c, p, met = entrenar(d); pr = pronosticar(m, c, p)
    print("SINTÉTICO" if sint else "REAL", {k: round(v, 1) for k, v in met.items()})
    print(alertas(p, pr).head(8).to_string(index=False))
