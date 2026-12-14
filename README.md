# Sistema de Inteligencia Operativa y Apoyo a la Decisión — Línea B (STC Metro)

Prototipo desarrollado en el marco de **Residencia Profesional** (con enfoque de titulación en **Ingeniería en Tecnologías de la Información y Comunicaciones**) para el análisis predictivo de afluencia, planeación preventiva de mantenimiento, simulación de cierres de tramo y consulta normativa en el corredor **Ciudad Azteca – Buenavista** de la Línea B del Sistema de Transporte Colectivo (STC) Metro de la Ciudad de México.

## Arquitectura del Sistema

El proyecto sigue una estructura modular en **Python**:

* **`app.py`**: Interfaz ejecutiva en **Streamlit**, indicadores globales de línea, esquema topológico de estaciones, comparador multi-estación, bitácora de sesión, exportación en CSV y descarga de dictamen en `.docx`.
* **`modelo.py`**: Carga y preparación de series históricas, detección/exclusión de atípicos, entrenamiento de modelo predictivo (`HistGradientBoostingRegressor` con *scikit-learn*) y cálculo de pronósticos con bandas de confianza.
* **`extras.py`**: Detección de eventos atípicos, generación de semáforo operativo de mantenimiento y dosificación, calibración y simulación de cierres de tramo, y generación del informe ejecutivo en `.docx`.
* **`consultas.py`**: Consultas analíticas sobre datos históricos y pronosticados.
* **`asistente.py`**: Recuperación de protocolos y lineamientos operativos del STC Metro a partir de documentos normativos.

## Fuente de Datos

El sistema está configurado para utilizar por defecto:
* `C:\Users\Administrador\Downloads\prototipo_linea_b\prototipo_linea_b\BASE DE DATOS METRO.csv`

*(Con respaldo automático a `BASE DE DATOS METRO.csv` dentro de la misma carpeta del proyecto y opción para indicar una ruta CSV alternativa desde la barra lateral).*

## Ejecución en Entorno Local (Windows)

1. Activar el entorno virtual:
   ```powershell
   C:\v\Scripts\Activate.ps1