import os
import glob
import re
import pandas as pd


class Asistente:
    def __init__(self, archivos=None):
        self.secciones = {}
        self.nombres = []

        textos_a_procesar = []
        if archivos:
            for nombre, contenido in archivos:
                texto = (
                    contenido.decode("utf-8", errors="ignore")
                    if isinstance(contenido, bytes)
                    else str(contenido)
                )
                textos_a_procesar.append((nombre, texto))
                if nombre not in self.nombres:
                    self.nombres.append(nombre)

        if not textos_a_procesar:
            base_dir = os.path.dirname(os.path.abspath(__file__))
            candidatas_docs = [
                os.path.join(base_dir, "docs"),
                "docs",
            ]
            carpeta_docs = next((c for c in candidatas_docs if os.path.isdir(c)), None)

            if carpeta_docs:
                rutas = sorted(
                    glob.glob(os.path.join(carpeta_docs, "**", "*.*"), recursive=True)
                )
                for ruta_archivo in rutas:
                    if not os.path.isfile(ruta_archivo):
                        continue
                    ext = os.path.splitext(ruta_archivo)[1].lower()
                    if ext not in {".md", ".txt", ".csv"}:
                        continue
                    nombre = os.path.basename(ruta_archivo)
                    try:
                        with open(ruta_archivo, "r", encoding="utf-8", errors="ignore") as f:
                            texto = f.read()
                        if texto.strip():
                            textos_a_procesar.append((nombre, texto))
                            if nombre not in self.nombres:
                                self.nombres.append(nombre)
                    except Exception:
                        pass

        for nombre, texto in textos_a_procesar:
            texto_norm = texto.replace("\r\n", "\n").strip()
            if not texto_norm:
                continue

            # Buscar encabezados Markdown (#, ##, ###)
            matches = list(re.finditer(r"^(#{1,6})\s+(.+)$", texto_norm, flags=re.MULTILINE))

            if not matches:
                clave = os.path.splitext(nombre)[0].replace("_", " ").strip().lower()
                self.secciones[clave] = {
                    "titulo_original": os.path.splitext(nombre)[0].replace("_", " ").title(),
                    "contenido": texto_norm,
                    "fuente": nombre,
                }
                continue

            for idx, match in enumerate(matches):
                titulo = match.group(2).strip()
                inicio = match.end()
                fin = matches[idx + 1].start() if idx + 1 < len(matches) else len(texto_norm)
                contenido_seccion = texto_norm[inicio:fin].strip()

                clave = titulo.lower()
                # Evitar sobrescribir si ya existe una sección con el mismo título
                if clave in self.secciones:
                    clave = f"{clave} ({nombre} #{idx + 1})"

                self.secciones[clave] = {
                    "titulo_original": titulo,
                    "contenido": contenido_seccion if contenido_seccion else titulo,
                    "fuente": nombre,
                }

    def responder(self, consulta, al, hist=None, pron=None, consultor=None):
        if not consulta or not str(consulta).strip():
            return "Por favor, escriba una consulta sobre protocolos del STC Metro o indicadores operativos."

        consulta_limpia = str(consulta).strip().lower()

        # 1. Consulta sobre dosificación, estaciones con refuerzo o saturación
        if "dosificación" in consulta_limpia or "dosificacion" in consulta_limpia:
            if al is not None and not al.empty and "dosificacion" in al.columns:
                req = al[al["dosificacion"].astype(str).str.lower().isin(["sí", "si"])]
                if not req.empty:
                    res = "**Estaciones que requieren dosificación operativa:**\n\n"
                    for _, row in req.iterrows():
                        fecha_str = pd.Timestamp(row["fecha"]).strftime("%d/%m/%Y") if "fecha" in row else ""
                        est_str = row.get("estacion", "Estación")
                        extra = f" (Fecha: {fecha_str})" if fecha_str else ""
                        res += f"* **{est_str}**{extra}\n"
                    return res
                return "No hay estaciones que requieran dosificación en el periodo seleccionado."

        # 2. Comparación entre estaciones
        if "compara" in consulta_limpia and hist is not None:
            estaciones_disponibles = list(hist.columns)
            encontradas = [est for est in estaciones_disponibles if est.lower() in consulta_limpia]
            if len(encontradas) >= 2:
                e1, e2 = encontradas[0], encontradas[1]
                p1, p2 = hist[e1].mean(), hist[e2].mean()
                ganadora = e1 if p1 > p2 else e2
                return (
                    "**Comparativa de afluencia promedio:**\n\n"
                    f"* **{e1}:** Promedio histórico de {p1:,.0f} pasajeros diarios.\n"
                    f"* **{e2}:** Promedio histórico de {p2:,.0f} pasajeros diarios.\n"
                    f"* **Diferencia:** La estación con mayor afluencia promedio es **{ganadora}**."
                )

        # 3. Búsqueda en los documentos y protocolos cargados
        mejor_coincidencia = None

        # Coincidencia directa por título o nombre de fuente
        for titulo_lower, datos in self.secciones.items():
            fuente_limpia = os.path.splitext(datos["fuente"])[0].replace("_", " ").lower()
            if (
                consulta_limpia in titulo_lower
                or titulo_lower in consulta_limpia
                or any(p in fuente_limpia for p in consulta_limpia.split() if len(p) > 3)
            ):
                mejor_coincidencia = datos
                break

        # Coincidencia por palabras clave en título o contenido
        if not mejor_coincidencia:
            palabras = [p for p in re.findall(r"[a-záéíóúñ0-9]+", consulta_limpia) if len(p) > 3]
            mejor_puntaje = 0
            for titulo_lower, datos in self.secciones.items():
                cuerpo_lower = datos["contenido"].lower()
                fuente_lower = datos["fuente"].lower()
                puntaje = sum(
                    (3 if p in titulo_lower else 0)
                    + (2 if p in fuente_lower else 0)
                    + (1 if p in cuerpo_lower else 0)
                    for p in palabras
                )
                if puntaje > mejor_puntaje:
                    mejor_puntaje = puntaje
                    mejor_coincidencia = datos

        if mejor_coincidencia:
            titulo = mejor_coincidencia["titulo_original"]
            contenido = mejor_coincidencia["contenido"]
            fuente = mejor_coincidencia["fuente"]

            lineas_contenido = [l.strip() for l in contenido.split("\n") if l.strip()]
            resultado = f"**{titulo}** *(Fuente: {fuente})*\n\n"

            for linea in lineas_contenido:
                linea_limpia = re.sub(r"^[•\-\*]+\s*", "", linea).strip()
                if linea_limpia:
                    resultado += f"* {linea_limpia}\n"

            return resultado

        return "No se encontró un protocolo exacto o consulta analítica válida para su solicitud."