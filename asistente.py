import os
import glob

class Asistente:
    def __init__(self, archivos=None):
        self.secciones = {}
        self.nombres = []
        
        textos_a_procesar = []
        if archivos:
            for nombre, contenido in archivos:
                texto = contenido.decode("utf-8", errors="ignore") if isinstance(contenido, bytes) else contenido
                textos_a_procesar.append((nombre, texto))
                self.nombres.append(nombre)
        
        if not self.nombres and os.path.exists("docs"):
            for ruta_archivo in glob.glob("docs/*.*"):
                nombre = os.path.basename(ruta_archivo)
                try:
                    with open(ruta_archivo, "r", encoding="utf-8") as f:
                        textos_a_procesar.append((nombre, f.read()))
                        self.nombres.append(nombre)
                except Exception:
                    pass

        for nombre, texto in textos_a_procesar:
            partes = texto.split("# ")
            for parte in partes:
                if not parte.strip():
                    continue
                lineas = parte.strip().split("\n")
                titulo = lineas[0].strip()
                contenido_seccion = "\n".join(lineas[1:]).strip()
                self.secciones[titulo.lower()] = {
                    "titulo_original": titulo,
                    "contenido": contenido_seccion,
                    "fuente": nombre
                }

    def responder(self, consulta, al, hist=None, pron=None, consultor=None):
        consulta_limpia = consulta.strip().lower()
        
        # 1. Si la consulta es sobre dosificación, estaciones con refuerzo o saturación
        if "dosificación" in consulta_limpia or "dosificacion" in consulta_limpia:
            if al is not None and not al.empty:
                req = al[al.dosificacion == "Sí"]
                if not req.empty:
                    res = "**Estaciones que requieren dosificación operativa:**\n\n"
                    for _, row in req.iterrows():
                        fecha_str = pd.Timestamp(row.fecha).strftime('%d/%m/%Y')
                        res += f"* **{row.estacion}** (Fecha: {fecha_str})\n"
                    return res
                else:
                    return "No hay estaciones que requieran dosificación en el periodo seleccionado."
        
        # 2. Si la consulta es de comparación entre estaciones (ej. "Compara Tepito y Morelos")
        if "compara" in consulta_limpia and consultor is not None:
            estaciones_disponibles = list(hist.columns) if hist is not None else []
            encontradas = [est for est in estaciones_disponibles if est.lower() in consulta_limpia]
            if len(encontradas) >= 2:
                e1, e2 = encontradas[0], encontradas[1]
                p1, p2 = hist[e1].mean(), hist[e2].mean()
                return (f"**Comparativa de afluencia promedio:**\n\n"
                        f"* **{e1}:** Promedio histórico de {p1:,.0f} pasajeros diarios.\n"
                        f"* **{e2}:** Promedio histórico de {p2:,.0f} pasajeros diarios.\n"
                        f"* **Diferencia:** La estación con mayor afluencia promedio es {'**' + e1 + '**' if p1 > p2 else '**' + e2 + '**'}.")
        
        # 3. Búsqueda en los documentos y protocolos de texto
        mejor_coincidencia = None
        for titulo_lower, datos in self.secciones.items():
            if consulta_limpia in titulo_lower or titulo_lower in consulta_limpia:
                mejor_coincidencia = datos
                break
        
        if not mejor_coincidencia:
            for titulo_lower, datos in self.secciones.items():
                palabras = [p for p in consulta_limpia.split() if len(p) > 3]
                if any(p in datos["contenido"].lower() for p in palabras) or any(p in titulo_lower for p in palabras):
                    mejor_coincidencia = datos
                    break
        
        if mejor_coincidencia:
            titulo = mejor_coincidencia["titulo_original"]
            contenido = mejor_coincidencia["contenido"]
            
            lineas_contenido = [l.strip() for l in contenido.split("\n") if l.strip()]
            resultado = f"**{titulo}**\n\n"
            
            for linea in lineas_contenido:
                linea_limpia = linea.lstrip("•-* ").strip()
                if linea_limpia:
                    resultado += f"* {linea_limpia}\n"
            
            return resultado

        return "No se encontró un protocolo exacto o consulta analítica válida para su solicitud."