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

## Estado

- [x] Fase 1: modelos, conversión de tiempo y validación
- [ ] Fase 2: solver CP-SAT, respaldo EDF y curva de energía
- [ ] Fase 3: métricas y riesgo
- [ ] Fase 4: aprendizaje y replanificación
- [ ] Fase 5: experimentos
- [ ] Fase 6: interfaz
