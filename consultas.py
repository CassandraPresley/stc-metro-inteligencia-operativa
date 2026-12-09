"""Entiende preguntas sobre los datos (estación, fecha, día de la semana, tipo de pregunta) y las responde
con cálculos reales sobre el histórico y el pronóstico. Sin internet ni modelos de lenguaje."""
import re, unicodedata
import pandas as pd

def _n(t):
    t = unicodedata.normalize("NFD", str(t).lower())
    return re.sub(r"\s+", " ", "".join(c for c in t if unicodedata.category(c) != "Mn")).strip()

MESES = {m: i + 1 for i, m in enumerate("enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split())}
DIAS = {"lunes": 0, "martes": 1, "miercoles": 2, "jueves": 3, "viernes": 4, "sabado": 5, "domingo": 6}
ABR = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
AYUDA = ("Puedo responder, por ejemplo:\n- *¿Qué días conviene hacer mantenimiento en Tepito?*\n"
         "- *¿Qué estaciones requieren dosificación?*\n- *¿Cuánta gente habrá en Buenavista el sábado?*\n"
         "- *¿Cuánta gente hubo en Morelos el 15 de julio?*\n- *Las 5 estaciones más concurridas*\n"
         "- *Compara Tepito y Morelos*\n- *Promedio de Ciudad Azteca*")

class Consultor:
    def __init__(self, hist, pron, pct_dosif=0.90, pct_mant=0.25, cal=None):
        self.pron, self.cal, self.tipo = pron, cal, None
        self.h = hist; self.f = pron.pivot(index="fecha", columns="estacion", values="pronostico")
        self.lo = pron.pivot(index="fecha", columns="estacion", values="bajo") if "bajo" in pron else None
        self.hi = pron.pivot(index="fecha", columns="estacion", values="alto") if "alto" in pron else None
        self.norm = {e: _n(e) for e in hist.columns}; self.pd, self.pm = pct_dosif, pct_mant
        self.rango = f"{self.f.index.min():%d/%m/%Y} al {self.f.index.max():%d/%m/%Y}"

    def _etq(self, d): return f"{ABR[d.dayofweek]} {d:%d/%m}"
    def _fmt(self, v): return f"{v:,.0f}"

    def _estaciones(self, q):
        ex = [e for e, n in self.norm.items() if re.search(r"\b" + re.escape(n) + r"\b", q)]
        ex = [e for e in ex if not any(e != o and self.norm[e] in self.norm[o] for o in ex)]
        if ex: return ex, []
        parc = []
        for e, n in self.norm.items():
            toks = [t for t in re.split(r"[ /]", n) if t not in ("de", "los", "la", "las", "del")]
            if any(len(t) > 3 and re.search(r"\b" + t + r"\b", q) for t in toks): parc.append(e)
        return (parc, []) if len(parc) == 1 else ([], parc)

    def _fechas(self, q):
        out, y = [], self.h.index.max().year
        pares = [(d, MESES[m], a) for d, m, a in re.findall(r"\b(\d{1,2}) de ([a-z]+)(?: de (\d{4}))?", q) if m in MESES]
        pares += [(d, m, a) for d, m, a in re.findall(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}))?", q)]
        for d, m, a in pares:
            try: out.append(pd.Timestamp(int(a) if a else y, int(m), int(d)))
            except ValueError: pass
        return out

    def _dias_sem(self, q):
        if "fin de semana" in q: return [5, 6]
        return [d for n, d in DIAS.items() if re.search(r"\b" + n + r"s?\b", q)]

    def _serie(self, est=None):
        return (self.f[est] if est else self.f.sum(axis=1))

    def _valor(self, fecha, est=None):
        for s, tipo in ((self.h, "real"), (self.f, "pronóstico")):
            if fecha in s.index: return (s.loc[fecha, est] if est else s.loc[fecha].sum()), tipo
        return None

    def responder(self, pregunta):
        self.tipo = None; q = _n(pregunta); ests, amb = self._estaciones(q)
        if amb: return "¿A cuál estación te refieres? " + ", ".join(amb) + "."
        fechas, dsem, est = self._fechas(q), self._dias_sem(q), (ests[0] if ests else None)
        donde = est or "toda la Línea B"; nota = ""
        if re.search(r"\b(hoy|manana|ayer|actualmente|ahorita)\b", q):
            nota = (f"\n\n*Nota: mis datos reales llegan al {self.h.index.max():%d/%m/%Y} y el pronóstico cubre "
                    f"del {self.rango}; no puedo dar información de hoy ni de mañana.*")
        r = self._intencion(q, est, ests, fechas, dsem, donde)
        return (r + nota) if r else None

    def _intencion(self, q, est, ests, fechas, dsem, donde):
        if re.search(r"que puedes|ayuda|que sabes|como funciona|que preguntas", q): return AYUDA
        
        # Corrección: Solo activar incidente si se indica explícitamente una estación y una falla/cierre
        if ests and re.search(r"cierra|cerrad|cierre|falla|fallo|averia|desperfecto|contingencia|sin servicio|suspension", q):
            self.tipo = "incidente"
            return self._incidente(ests[0], fechas)
            
        if len(ests) >= 2 and re.search(r"compar|\bvs\b|contra|diferencia|\by\b|\bo\b", q): return self._comparar(ests[:2])
        if re.search(r"mantenimiento|trabajos|obras|reparacion", q): return self._mantenimiento(est, donde)
        if re.search(r"dosific|refuerz|aglomer|saturad|lleno|llena", q): return self._dosificacion(est, donde)
        if not est and re.search(r"concurrid|mas gente|menos gente|mayor afluencia|menor afluencia|mas usada|menos usada|ranking", q):
            return self._ranking(q)
        if re.search(r"promedio|historico", q) and est: return self._promedio(est)
        if re.search(r"afluencia|pronostic|prediccion|cuanta gente|cuantas personas|gente|personas|habra|hubo|entran|entraron|van a", q) or fechas or dsem:
            return self._valores(est, donde, fechas, dsem)
        if est: return self._resumen(est)
        return None

    def _valores(self, est, donde, fechas, dsem):
        dias = list(fechas)
        if dsem: dias += [d for d in self.f.index if d.dayofweek in dsem]
        if not dias: dias = list(self.f.index[:7])
        filas, fuera = [], []
        for d in sorted(set(dias)):
            v = self._valor(d, est)
            (filas if v else fuera).append((d, v))
        def rg(d, v):
            return f" · rango probable {self._fmt(self.lo.loc[d, est])}–{self._fmt(self.hi.loc[d, est])}" if (est and v[1] != "real" and self.lo is not None) else ""
        txt = "\n".join(f"- {self._etq(d)}: {self._fmt(v[0])} personas ({'dato real' if v[1]=='real' else 'pronóstico'}{rg(d, v)})" for d, v in filas)
        if fuera: txt += "\n\n*Sin datos para: " + ", ".join(f"{d:%d/%m/%Y}" for d, _ in fuera) + f". Hay datos reales hasta el {self.h.index.max():%d/%m/%Y} y pronóstico del {self.rango}.*"
        return f"**Afluencia · {donde}:**\n{txt}" if txt else txt

    def _mantenimiento(self, est, donde):
        f = self._serie(est); n = max(1, round(len(f) * self.pm)); prom = f.mean()
        bajos, altos = f.nsmallest(n).sort_index(), f.nlargest(n).sort_index()
        l1 = "\n".join(f"- {self._etq(d)}: {self._fmt(v)} personas ({(1 - v/prom)*100:.0f} % menos que el promedio del periodo)" for d, v in bajos.items())
        l2 = "\n".join(f"- {self._etq(d)}: {self._fmt(v)} personas ({(v/prom - 1)*100:.0f} % más que el promedio del periodo)" for d, v in altos.items())
        return (f"**🟢 Mejores días para mantenimiento · {donde}** (los {n} de menor afluencia pronosticada, {self.rango}):\n{l1}\n\n"
                f"**🔴 Días que NO se recomiendan (mayor afluencia):**\n{l2}\n\n*Es una sugerencia basada en el pronóstico; la decisión y la autorización corresponden al área responsable.*")

    def _incidente(self, est, fechas):
        from extras import simular, ORDEN
        ok = bool(fechas) and fechas[0] in self.f.index; fd = fechas[0] if ok else self.f.index.min()
        base = self.f.loc[fd]; nor, tot = base[est], base.sum()
        t = f"**Si {est} se cierra por una falla imprevista el {self._etq(fd)}/{fd:%Y}** (estimación con el pronóstico de ese día):\n- Personas que normalmente atendería: {self._fmt(nor)} ({nor/tot*100:.1f} % de la línea ese día)."
        if self.cal:
            s = simular(self.pron, self.cal, est, est, fd); n, sm = s.normal.sum(), s.simulado.sum()
            t += f"\n- Efecto estimado en toda la línea: de {self._fmt(n)} a {self._fmt(sm)} personas ({(sm/n-1)*100:.0f} %), contando el efecto en cadena."
            ab = s[s.estado == "Abierta"].nsmallest(3, "cambio_pct")
            t += "\n- Estaciones abiertas más afectadas: " + ", ".join(f"{r.estacion} ({r.cambio_pct:.0f} %)" for r in ab.itertuples()) + "."
        o = [e for e in ORDEN if e in self.h.columns]; i = o.index(est) if est in o else None
        if i is not None:
            vec = [o[j] for j in (i - 1, i + 1) if 0 <= j < len(o)]
            t += "\n- Estaciones vecinas a vigilar (podrían recibir usuarios desviados): " + ", ".join(f"{v} (≈{self._fmt(base[v])} personas ese día)" for v in vec) + "."
        t += ("\n\n*Estimación aproximada: el efecto en cadena se calibró con un cierre real de 6 estaciones y se supone proporcional al número de estaciones cerradas. "
              + ("" if ok else f"No se indicó una fecha dentro del pronóstico; se usó el {fd:%d/%m/%Y}. ") + "Las acciones a seguir deben tomarse del protocolo oficial.*")
        return t

    def _dosificacion(self, est, donde):
        res = []
        for e in ([est] if est else self.h.columns):
            ult = self.h[e].tail(365)
            for d, v in self.f[e].items():
                thr = ult[ult.index.dayofweek == d.dayofweek].quantile(self.pd)
                if v > thr: res.append((d, e, v, thr))
        if not res:
            f = self._serie(est); d = f.idxmax()
            return (f"**Dosificación · {donde}:** con el umbral actual (percentil {self.pd*100:.0f} del último año) ningún día del pronóstico lo supera. "
                    f"El día de mayor afluencia esperada es {self._etq(d)} con {self._fmt(f.max())} personas.")
        lista = "\n".join(f"- {self._etq(d)} · {e}: {self._fmt(v)} personas (umbral {self._fmt(t)})" for d, e, v, t in sorted(res)[:10])
        return f"**Posible refuerzo de dosificación · {donde}** (pronóstico por encima del percentil {self.pd*100:.0f} del último año):\n{lista}"

    def _ranking(self, q):
        n = next((int(x) for x in re.findall(r"\b(\d{1,2})\b", q)), 3); asc = bool(re.search(r"\bmenos\b|menor", q))
        top = self.h.tail(30).mean().sort_values(ascending=asc).head(n)
        return (f"**Estaciones {'menos' if asc else 'más'} concurridas (promedio diario, últimos 30 días de datos reales):**\n" +
                "\n".join(f"{i}. {e}: {self._fmt(v)} personas/día" for i, (e, v) in enumerate(top.items(), 1)))

    def _comparar(self, ests):
        f = lambda e: f"**{e}:** {self._fmt(self.h[e].tail(30).mean())} personas/día (real, últimos 30 días) · {self._fmt(self.f[e].mean())} (pronóstico)"
        return "**Comparación:**\n- " + "\n- ".join(f(e) for e in ests)

    def _promedio(self, est):
        return (f"**{est}:** promedio de {self._fmt(self.h[est].tail(30).mean())} personas/día en los últimos 30 días y "
                f"{self._fmt(self.h[est].tail(365).mean())} en el último año.")

    def _resumen(self, est):
        return self._promedio(est) + f" Pronóstico próximo periodo: {self._fmt(self.f[est].mean())} personas/día.\n\n" + self._mantenimiento(est, est)