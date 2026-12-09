"""Eventos, semáforo de alertas, simulador de cierres e informe ejecutivo."""
import io, numpy as np, pandas as pd
from modelo import FERIADOS
ORDEN = ["Buenavista","Guerrero","Garibaldi/Lagunilla","Lagunilla","Tepito","Morelos","San Lázaro","Ricardo Flores Magón",
         "Romero Rubio","Oceanía","Deportivo Oceanía","Bosque de Aragón","Villa de Aragón","Nezahualcóyotl","Impulsora",
         "Río de los Remedios","Múzquiz","Ecatepec","Olímpica","Plaza Aragón","Ciudad Azteca"]
DIA = ["lunes","martes","miércoles","jueves","viernes","sábado","domingo"]
ABR = ["lun","mar","mié","jue","vie","sáb","dom"]

def pivote(d): return d.pivot_table(index="fecha", columns="estacion", values="afluencia").asfreq("D")

def causa(f):
    """Posible causa de calendario de un día atípico."""
    from dateutil.easter import easter
    E = pd.Timestamp(easter(f.year)); k = (f - E).days
    if -7 <= k <= 1:
        return "Semana Santa (" + {-3: "Jueves Santo", -2: "Viernes Santo", -1: "Sábado de Gloria", 0: "Domingo de Resurrección", 1: "Lunes de Pascua"}.get(k, "semana previa") + ")"
    fijos = {"01-01": "Año Nuevo", "01-02": "Día posterior a Año Nuevo", "01-06": "Día de Reyes", "05-01": "Día del Trabajo", "05-10": "Día de las Madres",
             "09-15": "Víspera de la Independencia", "09-16": "Día de la Independencia", "11-01": "Día de Muertos", "11-02": "Día de Muertos",
             "12-12": "Día de la Virgen de Guadalupe", "12-24": "Nochebuena", "12-25": "Navidad", "12-26": "Posnavidad", "12-31": "Fin de año"}
    md = f.strftime("%m-%d")
    if md in fijos: return fijos[md]
    if f.dayofweek == 0:
        n = (f.day - 1) // 7 + 1
        if f.month == 2 and n == 1: return "Lunes festivo (Día de la Constitución)"
        if f.month == 3 and n == 3: return "Lunes festivo (natalicio de Benito Juárez)"
        if f.month == 11 and n == 3: return "Lunes festivo (Revolución Mexicana)"
    if (f.month == 12 and f.day >= 20) or (f.month == 1 and f.day <= 5): return "Vacaciones de fin de año"
    return "Sin causa de calendario identificada: posible incidente, evento o cierre (verificar)"

def detectar_eventos(p):
    """Cierres parciales (≥2 estaciones en cero) y días con afluencia total >25 % distinta de lo esperado."""
    t = p.sum(axis=1); ep = p.groupby(p.index.dayofweek).transform(lambda s: s.shift(1).rolling(8).median())
    et = t.groupby(t.index.dayofweek).transform(lambda s: s.shift(1).rolling(8).median())   # total esperado: mediana de las últimas 8 semanas del mismo día
    dev = (t - et) / et; z = (p == 0); filas = []
    for f in p.index:
        n, dv = int(z.loc[f].sum()), dev.loc[f]
        if n < 2 and not (pd.notna(dv) and abs(dv) > 0.25): continue
        if n >= 2:
            tipo, ca = "Cierre parcial", "Cierre de estaciones (posibles trabajos programados; verificar anuncio oficial)"
            af = f"{n} estaciones sin pasajeros: " + ", ".join(z.columns[z.loc[f].values])
        else:
            tipo = "Feriado" if f.strftime("%m-%d") in FERIADOS else "Atípico"; ca = causa(f)
            s = (p.loc[f] - ep.loc[f]).dropna().sort_values(); top = s.head(3) if dv < 0 else s.tail(3)[::-1]
            af = ", ".join(f"{e} ({v:+,.0f})" for e, v in top.items())
        filas.append((f, DIA[f.dayofweek], tipo, ca, et.loc[f], t.loc[f], dv * 100, af))
    return pd.DataFrame(filas, columns=["fecha", "dia", "tipo", "causa", "esperado", "real", "impacto_pct", "afectadas"])

def fechas_a_excluir(ev): return list(ev[ev.tipo.isin(["Cierre parcial", "Atípico"])].fecha)

def calibrar_cierre(p, ev):
    """Mide cuánto cayó la afluencia de las estaciones abiertas según su distancia a las cerradas, en cierres reales."""
    cier = ev[ev.tipo == "Cierre parcial"]; orden = [e for e in ORDEN if e in p.columns]; r, obs, ks = [], [], []
    for f in cier.fecha:
        cerr = [e for e in orden if p.loc[f, e] == 0]
        refs = [f + pd.Timedelta(weeks=k) for k in (-3, -2, -1, 1, 2, 3)]
        refs = [x for x in refs if x in p.index and x not in set(cier.fecha) and x.strftime("%m-%d") not in FERIADOS and p.loc[x].notna().all()]
        if len(cerr) < 2 or len(refs) < 2: continue
        ref = p.loc[refs].median(); ic = [orden.index(e) for e in cerr]; ks.append(len(cerr)); obs.append((f, (p.loc[f].sum() / ref.sum() - 1) * 100))
        for i, e in enumerate(orden):
            if e not in cerr and ref[e] > 0: r.append((min(abs(i - j) for j in ic), p.loc[f, e] / ref[e]))
    if not r: return None
    df = pd.DataFrame(r, columns=["d", "r"]); df["g"] = np.where(df.d == 1, 1, np.where(df.d <= 3, 2, 3))
    return {"factores": df.groupby("g").r.mean().to_dict(), "dias": len(cier), "eventos": cier.fecha.dt.strftime("%d/%m/%Y").tolist(),
            "observados": [(f"{f:%d/%m/%Y}", c) for f, c in obs], "k_ref": float(np.median(ks))}

def simular(pr, cal, desde, hasta, fecha):
    orden = [e for e in ORDEN if e in set(pr.estacion)]; a, b = sorted((orden.index(desde), orden.index(hasta)))
    f = pr[pr.fecha == fecha].set_index("estacion").pronostico; filas = []
    esc = (b - a + 1) / cal.get("k_ref", b - a + 1)   # el efecto en cadena se supone proporcional al número de estaciones cerradas
    fx = {g: max(0.0, 1 - (1 - v) * esc) for g, v in cal["factores"].items()}
    for k, e in enumerate(orden):
        if a <= k <= b: s, est = 0.0, "Cerrada"
        else:
            d = min(abs(k - a), abs(k - b)); g = 1 if d == 1 else 2 if d <= 3 else 3
            s, est = f[e] * fx.get(g, np.mean(list(fx.values()))), "Abierta"
        filas.append((e, est, f[e], s))
    df = pd.DataFrame(filas, columns=["estacion", "estado", "normal", "simulado"]); df["cambio_pct"] = (df.simulado / df.normal - 1) * 100
    df["nivel"] = np.where(df.estado == "Cerrada", "Cerrada", np.where(df.cambio_pct <= -30, "Caída fuerte", np.where(df.cambio_pct <= -10, "Caída moderada", "Casi sin cambio")))
    return df

def texto_simulacion(s, desde, hasta, fecha, cal):
    n, sm = s.normal.sum(), s.simulado.sum(); cer, ab = s[s.estado == "Cerrada"], s[s.estado == "Abierta"]
    perd, directa = n - sm, s[s.estado == "Cerrada"].normal.sum()
    t = (f"Si se cierran **{len(cer)} estaciones** (de **{cer.estacion.iloc[0]}** a **{cer.estacion.iloc[-1]}**) el **{DIA[fecha.dayofweek]} {fecha:%d/%m/%Y}**, "
         f"la línea pasaría de **{n:,.0f}** a **{sm:,.0f}** personas: **{(sm/n-1)*100:.0f} %** ({perd:,.0f} personas menos).")
    if perd > 0:
        t += (f" De esa pérdida, {directa/perd*100:.0f} % corresponde a las estaciones cerradas y {(perd-directa)/perd*100:.0f} % al efecto en cadena: "
              "quien no puede cruzar el tramo cerrado deja de viajar o cambia de ruta.")
    if len(ab):
        t += " Entre las abiertas, las más afectadas serían " + ", ".join(f"{r.estacion} ({r.cambio_pct:.0f} %)" for r in ab.nsmallest(3, "cambio_pct").itertuples()) + "."
    if cal.get("observados"): t += f" Como referencia, en el cierre real del {cal['observados'][0][0]} la línea completa cayó {abs(cal['observados'][0][1]):.0f} %."
    return t

def semaforo(hist, pron, pct_dosif=0.90, pct_mant=0.25):
    """Por estación y día: ¿es buen día para mantenimiento?, ¿hay que reforzar la dosificación? y por qué."""
    h, filas = hist.tail(365), []
    for r in pron.itertuples():
        s = h[r.estacion]; hab = s[s.index.dayofweek == r.fecha.dayofweek]
        pct = float((s < r.pronostico).mean() * 100); dos = r.pronostico > hab.quantile(pct_dosif)
        if dos: man, exp = "🔴 No recomendado", "Habrá más gente de lo habitual para este día de la semana: conviene vigilar la dosificación y evitar trabajos."
        elif pct >= 100 * (1 - pct_mant): man, exp = "🔴 No recomendado", f"Afluencia alta: solo {100-pct:.0f} % de los días del último año tuvo más gente. Evitar trabajos que afecten el servicio."
        elif pct <= 100 * pct_mant: man, exp = "🟢 Recomendado", f"Afluencia baja: {100-pct:.0f} % de los días del último año tuvo más gente. Buen día para trabajos."
        else: man, exp = "🟡 Con precaución", f"Afluencia media ({pct:.0f} % de los días del último año tuvo menos gente). Posible con cuidado y en horarios de poca afluencia."
        est = "Reforzar dosificación" if dos else "Buena ventana de mantenimiento" if man.startswith("🟢") else "Normal"
        filas.append((r.fecha, r.estacion, est, r.pronostico, hab.mean(), (r.pronostico / hab.mean() - 1) * 100, man, "Sí" if dos else "No", exp))
    return pd.DataFrame(filas, columns=["fecha", "estacion", "estado", "pronostico", "habitual", "diferencia_pct", "mantenimiento", "dosificacion", "explicacion"])

def _tabla(doc, cab, filas):
    t = doc.add_table(rows=1, cols=len(cab)); t.style = "Light Grid Accent 1"
    for i, c in enumerate(cab): t.rows[0].cells[i].text = c
    for fila in filas:
        cel = t.add_row().cells
        for i, v in enumerate(fila): cel[i].text = str(v)

def informe_docx(p, pr, met, ev, desde, hasta, pct_dosif=0.90, pct_mant=0.25, escenario=None):
    from docx import Document; from docx.shared import Inches
    desde, hasta = pd.Timestamp(desde), pd.Timestamp(hasta)
    prr = pr[(pr.fecha >= desde) & (pr.fecha <= hasta)]; tot = prr.groupby("fecha").pronostico.sum()
    sem = semaforo(p, prr, pct_dosif, pct_mant); dos = sem[sem.estado == "Reforzar dosificación"].sort_values("diferencia_pct", ascending=False)
    top = p.tail(30).mean().sort_values(ascending=False).head(3); eti = lambda f: f"{ABR[f.dayofweek]} {f:%d/%m}"
    d = Document(); d.add_heading("Informe ejecutivo · Línea B del Metro CDMX", 0)
    d.add_paragraph(f"Periodo analizado: {desde:%d/%m/%Y} a {hasta:%d/%m/%Y}. Datos reales hasta el {p.index.max():%d/%m/%Y}.")
    d.add_heading("¿Qué es este informe?", 1)
    d.add_paragraph("Resume, en lenguaje sencillo, cuánta gente se espera en la Línea B durante estos días, qué días y estaciones requieren atención y qué eventos "
                    "extraordinarios ha tenido la línea. Lo genera automáticamente un prototipo a partir de los datos abiertos de afluencia del Metro. "
                    "Las recomendaciones son sugerencias: la decisión corresponde siempre al área responsable.")
    d.add_heading("Lo más importante", 1)
    for t in [f"Se esperan en promedio {tot.mean():,.0f} personas al día en toda la línea.",
              f"El día más concurrido será el {eti(tot.idxmax())} ({tot.max():,.0f} personas) y el menos concurrido el {eti(tot.idxmin())} ({tot.min():,.0f}).",
              "Las estaciones con más afluencia últimamente son " + ", ".join(f"{e} ({v:,.0f} al día)" for e, v in top.items()) + ".",
              (f"Hay {len(dos)} casos (estación y día) con afluencia superior a lo habitual que podrían requerir refuerzo de dosificación." if len(dos) else "Ningún día supera de forma importante lo habitual: no se prevén refuerzos especiales."),
              f"En el modelo, el error típico es de {met['mae_modelo']:,.0f} personas por estación y día, y es {met['mejora_pct']:.0f} % menor que el de una predicción simple."]:
        d.add_paragraph(t, style="List Bullet")
    d.add_heading("Qué se recomienda hacer", 1)
    d.add_paragraph(f"Mejores días para trabajos de mantenimiento en la línea (los de menor afluencia): " + ", ".join(eti(f) for f in tot.nsmallest(min(3, len(tot))).sort_index().index) + ". "
                    "Programar trabajos en esos días afecta a menos personas.")
    if len(dos):
        d.add_paragraph("Estaciones y días donde conviene vigilar o reforzar la dosificación (más gente de lo habitual para ese día de la semana):")
        _tabla(d, ["Fecha", "Estación", "Pronóstico", "Lo habitual", "Diferencia"], [(eti(r.fecha), r.estacion, f"{r.pronostico:,.0f}", f"{r.habitual:,.0f}", f"{r.diferencia_pct:+.0f} %") for r in dos.head(10).itertuples()])
    d.add_heading("Pronóstico diario de la línea", 1)
    d.add_paragraph("Cada barra es el total de personas que se espera en toda la línea ese día. Los fines de semana (naranja) suelen tener menos afluencia.")
    try:
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(7, 3)); ax.bar([eti(f) for f in tot.index], tot.values, color=["#E8731A" if f.dayofweek >= 5 else "#1F3A5F" for f in tot.index])
        ax.set_ylabel("Personas por día"); plt.xticks(rotation=60, fontsize=7); fig.tight_layout(); b = io.BytesIO(); fig.savefig(b, dpi=150); plt.close(fig); d.add_picture(b, width=Inches(6))
    except ImportError: d.add_paragraph("(Para incluir gráficas en el informe instale matplotlib: pip install matplotlib)")
    _tabla(d, ["Fecha", "Personas esperadas"], [(eti(f), f"{v:,.0f}") for f, v in tot.items()])
    d.add_heading("Estaciones con más afluencia esperada", 1)
    pe = prr.groupby("estacion").pronostico.mean().sort_values(ascending=False).head(5)
    _tabla(d, ["Estación", "Promedio diario esperado", "Frente a lo habitual (último año)"], [(e, f"{v:,.0f}", f"{(v/p[e].tail(365).mean()-1)*100:+.0f} %") for e, v in pe.items()])
    d.add_heading("Eventos extraordinarios recientes", 1)
    d.add_paragraph("El sistema detecta solo los días en que la afluencia fue muy distinta de lo esperado (cierres de estaciones, feriados, vacaciones u otros). Estos son los de los últimos 12 meses:")
    rec = ev[ev.fecha >= p.index.max() - pd.Timedelta(days=365)]
    if len(rec): _tabla(d, ["Fecha", "Tipo", "Posible causa", "Impacto"], [(f"{r.fecha:%d/%m/%Y}", r.tipo, r.causa[:70], f"{r.impacto_pct:+.0f} %" if pd.notna(r.impacto_pct) else "") for r in rec.itertuples()])
    else: d.add_paragraph("No hubo eventos en el periodo.")
    if escenario:
        d.add_heading("Escenario simulado de cierre", 1); d.add_paragraph(escenario["texto"].replace("**", ""))
        s = escenario["s"]; _tabla(d, ["Estación", "Situación", "Normal", "Con cierre", "Cambio"], [(r.estacion, r.nivel, f"{r.normal:,.0f}", f"{r.simulado:,.0f}", f"{r.cambio_pct:.0f} %") for r in s.itertuples()])
    d.add_heading("¿Qué tan confiable es?", 1)
    d.add_paragraph(f"En los últimos 60 días de datos, el modelo se equivocó en promedio {met['mae_modelo']:,.0f} personas por estación y día (una predicción simple, repetir la semana anterior, "
                    f"se equivocó {met['mae_base']:,.0f}). El rango probable del 80 % contuvo el dato real en {met['cobertura_pct']:.0f} % de los días.")
    d.add_heading("Glosario", 1)
    for t in ["Pronóstico: cálculo del modelo a partir del comportamiento de años anteriores; no es una certeza.", "Rango probable (80 %): intervalo donde se espera que caiga el dato real en 8 de cada 10 casos.",
              "Dosificación: control del acceso a andenes cuando hay mucha gente.", "Ventana de mantenimiento: día de baja afluencia, adecuado para trabajos.",
              "Efecto en cadena: caída de viajes en estaciones abiertas cuando otras se cierran."]: d.add_paragraph(t, style="List Bullet")
    d.add_heading("Limitaciones", 1)
    for t in ["Los datos son diarios por estación; no hay detalle por hora.", "El pronóstico no incorpora clima ni eventos futuros conocidos.",
              "Las reglas de alerta son de ejemplo y deben validarse con el área.", "El simulador se calibra con pocos cierres reales y es aproximado."]: d.add_paragraph(t, style="List Bullet")
    b = io.BytesIO(); d.save(b); return b.getvalue()
