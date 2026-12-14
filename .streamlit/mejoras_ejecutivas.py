def simular_profecia_sin_bd(
    hora: int = 8,
    tipo_dia: str = "Día laboral",
    clima: str = "Despejado",
    quincena_o_evento: bool = False,
    estaciones_cerradas: list[str] | None = None,
) -> pd.DataFrame:
    """
    Simulación ("profecía" operativa) 100% independiente de BASE DE DATOS METRO.csv.
    Estima qué estaciones concentrarán mayor saturación según hora, jornada, clima y cierres.
    """
    estaciones_cerradas = set(estaciones_cerradas or [])

    # Perfil estructural de presión por estación en Línea B (sin depender de BD externa)
    base_estructura = {
        "Ciudad Azteca": 1.48,
        "Plaza Aragón": 1.05,
        "Olímpica": 0.72,
        "Ecatepec": 0.96,
        "Múzquiz": 0.85,
        "Río de los Remedios": 1.12,
        "Impulsora": 0.98,
        "Nezahualcóyotl": 1.04,
        "Villa de Aragón": 0.88,
        "Bosques de Aragón": 0.80,
        "Deportivo Oceanía": 0.65,
        "Oceanía": 1.24,
        "Romero Rubio": 0.62,
        "Ricardo Flores Magón": 0.58,
        "San Lázaro": 1.22,
        "Flores Magón / Morelos": 0.86,
        "Tepito": 0.82,
        "Lagunilla": 0.80,
        "Garibaldi / Lagunilla": 1.14,
        "Guerrero": 1.18,
        "Buenavista": 1.32,
    }

    mult_dia = {"Día laboral": 1.0, "Sábado": 0.76, "Domingo / Festivo": 0.58}.get(tipo_dia, 1.0)
    mult_clima = {"Despejado": 1.0, "Lluvia moderada": 1.16, "Lluvia fuerte": 1.32}.get(clima, 1.0)
    mult_evento = 1.18 if quincena_o_evento else 1.0

    # Curva horaria típica (05:00 a 23:00)
    if hora in (7, 8, 9):
        mult_hora = 1.42
        franja = "Pico Matutino"
    elif hora in (18, 19, 20):
        mult_hora = 1.38
        franja = "Pico Vespertino"
    elif hora in (6, 10, 13, 14, 17, 21):
        mult_hora = 1.05
        franja = "Demanda Media"
    else:
        mult_hora = 0.68
        franja = "Valle / Baja"

    filas = []
    for nombre, lat, lon, tipo, conexiones in ESTACIONES_LINEA_B:
        peso = base_estructura.get(nombre, 0.85)
        # En la mañana pesa más el sentido hacia Buenavista; en la tarde, hacia Ciudad Azteca
        sesgo_sentido = 1.08 if (hora <= 11 and tipo in ("Terminal", "Correspondencia")) else (
            1.06 if (hora >= 17 and tipo in ("Terminal", "Correspondencia")) else 1.0
        )
        indice_saturacion = round(peso * mult_dia * mult_clima * mult_evento * mult_hora * sesgo_sentido * 55, 1)
        afluencia_estimada = int(round(indice_saturacion * 340))

        if nombre in estaciones_cerradas:
            filas.append(
                {
                    "Estación": nombre,
                    "Tipo": tipo,
                    "Franja": franja,
                    "Índice Presión": 0.0,
                    "Afluencia Estimada": 0,
                    "Pronóstico": "⚫ Cerrada (demanda desviada)",
                }
            )
        else:
            if indice_saturacion >= 95:
                pronostico = "🔴 Muy probable saturación alta"
            elif indice_saturacion >= 72:
                pronostico = "🟠 Presión elevada en andén/acceso"
            elif indice_saturacion >= 50:
                pronostico = "🟡 Flujo moderado-alto"
            else:
                pronostico = "🟢 Flujo fluido"

            filas.append(
                {
                    "Estación": nombre,
                    "Tipo": tipo,
                    "Franja": franja,
                    "Índice Presión": indice_saturacion,
                    "Afluencia Estimada": afluencia_estimada,
                    "Pronóstico": pronostico,
                }
            )

    df_sim = pd.DataFrame(filas)
    demanda_fuga = sum(
        round(base_estructura.get(c, 0.85) * mult_dia * mult_clima * mult_evento * mult_hora * 55 * 340)
        for c in estaciones_cerradas
    )
    activas = df_sim[df_sim["Afluencia Estimada"] > 0]
    if demanda_fuga > 0 and not activas.empty:
        total_act = activas["Afluencia Estimada"].sum()
        if total_act > 0:
            for idx in activas.index:
                extra = int(round(demanda_fuga * (df_sim.loc[idx, "Afluencia Estimada"] / total_act)))
                df_sim.loc[idx, "Afluencia Estimada"] += extra
                df_sim.loc[idx, "Índice Presión"] = round(df_sim.loc[idx, "Afluencia Estimada"] / 340, 1)

    return df_sim.sort_values("Índice Presión", ascending=False).reset_index(drop=True)


def render_simulador_profecia(estaciones_cerradas: list[str] | None = None):
    st.subheader("Simulador / Pronóstico Independiente (Sin Base de Datos)")
    st.caption("Estima qué estaciones tenderán a llenarse más según hora, jornada, clima y cierres, sin leer ningún CSV.")

    c1, c2, c3, c4 = st.columns(4)
    hora_sim = c1.slider("Hora del día", min_value=5, max_value=23, value=8)
    dia_sim = c2.selectbox("Jornada", ["Día laboral", "Sábado", "Domingo / Festivo"], key="profecia_dia")
    clima_sim = c3.selectbox("Clima", ["Despejado", "Lluvia moderada", "Lluvia fuerte"], key="profecia_clima")
    evento_sim = c4.checkbox("Quincena / Evento masivo", value=False, key="profecia_evento")

    df_profecia = simular_profecia_sin_bd(
        hora=hora_sim,
        tipo_dia=dia_sim,
        clima=clima_sim,
        quincena_o_evento=evento_sim,
        estaciones_cerradas=estaciones_cerradas,
    )

    top_3 = df_profecia[df_profecia["Afluencia Estimada"] > 0].head(3)["Estación"].tolist()
    if top_3:
        st.info(f"**Estaciones con mayor presión pronosticada:** {', '.join(top_3)}")

    st.bar_chart(df_profecia.set_index("Estación")["Índice Presión"])
    st.dataframe(df_profecia, use_container_width=True, hide_index=True)