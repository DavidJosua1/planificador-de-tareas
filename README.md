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

## Planificar el día de ejemplo

```powershell
python -c "from planificador.modelos import cargar_dia; from planificador.solver_cpsat import resolver_cpsat; d = cargar_dia('datos/ejemplos/dia_universitario.json'); print(resolver_cpsat(d.tareas, d.eventos, d.configuracion).model_dump_json(indent=2))"
```

## Experimentos

Se ejecutan en este orden; los gráficos necesitan los CSV de los tres primeros.

```powershell
python -m experimentos.comparacion
python -m experimentos.crecimiento
python -m experimentos.ablacion
python -m experimentos.graficos
```

Los resultados quedan en `experimentos/resultados/`. `crecimiento` y `ablacion`
se pueden interrumpir y retomar con el mismo comando. Con `--rapido` hay una
prueba corta que no toca los resultados reales.

## Estado

- [x] Fase 1: modelos, conversión de tiempo y validación
- [x] Fase 2: solver CP-SAT, respaldo EDF y curva de energía
- [x] Fase 2B: algoritmos del curso (SIS214)
- [x] Fase 3: métricas y riesgo
- [x] Fase 4: aprendizaje y replanificación
- [ ] Fase 5: experimentos
- [ ] Fase 6: interfaz
