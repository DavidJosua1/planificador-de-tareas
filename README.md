# Planificador inteligente de tareas

Planificador diario que arma el horario con CP-SAT (Google OR-Tools).
Las reglas y las fases de desarrollo están en `CLAUDE.md`.

## Instalación (Windows, PowerShell)

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Tests

```powershell
pytest
```

## Planificar un día

```powershell
python -m planificador datos/ejemplos/dia_universitario.json
python -m planificador datos/ejemplos/dia_pequeno.json --solver branch_and_bound
python -m planificador datos/ejemplos/dia_infactible.json
```

Muestra el plan (hora, tarea, energía), la probabilidad de cumplir cada plazo,
las tareas que quedaron fuera con su motivo y el tiempo del solver. `--solver`
admite `cpsat` (por defecto), `edf`, `backtracking`, `branch_and_bound` y
`las_vegas`.

## Interfaz

```powershell
streamlit run app.py
```

Carga un día de `datos/ejemplos` o créalo desde cero, mira el plan como línea de
tiempo con la curva de energía, el riesgo de cada plazo y las tareas que no
cupieron, y compara los cinco solvers. CP-SAT es el predeterminado.

## Experimentos

Los hallazgos están en `experimentos/resultados/RESUMEN.md`, y todos los comandos,
con sus tiempos y un guion de demostración, en `EVIDENCIA.md`.

Se ejecutan en este orden; los gráficos necesitan los CSV de los tres primeros.

```powershell
python -m experimentos.comparacion
python -m experimentos.crecimiento
python -m experimentos.ablacion
python -m experimentos.graficos
```

Los resultados quedan en `experimentos/resultados/`. `crecimiento` y `ablacion`
se pueden interrumpir y retomar con el mismo comando; si el código cambió desde
el avance guardado, piden `--reiniciar`. Con `--rapido` hay una prueba corta que
no toca los resultados reales.

## Estado

- [x] Fase 1: modelos, conversión de tiempo y validación
- [x] Fase 2: solver CP-SAT, respaldo EDF y curva de energía
- [x] Fase 2B: algoritmos del curso (SIS214)
- [x] Fase 3: métricas y riesgo
- [x] Fase 4: aprendizaje y replanificación
- [x] Fase 5: experimentos
- [x] Fase 6: interfaz
