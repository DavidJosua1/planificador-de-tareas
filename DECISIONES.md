# Decisiones tomadas sin preguntar

Registro del trabajo autónomo del 16 de diciembre de 2026 (cierre de la fase 7, fases 8 y 9).
Cada entrada dice el contexto, las alternativas, qué se eligió y por qué. Lo pendiente va primero.

## Pendiente

(se completa al final)

## Decisiones

### D1. El 📌 se queda
- **Contexto:** uno de los principios es "textos en español sin emojis", pero B1 muestra 📌 en las tareas fijadas.
- **Alternativas:** cambiarlo por un icono de Material; dejarlo.
- **Elegí:** dejarlo, y no agregar ningún emoji nuevo.
- **Por qué:** CLAUDE.md nombra la marca así ("fijada (📌)"), el encargo también, y dos tests existentes lo comprueban; la regla común prohíbe cambiar sus aserciones.

### D2. "Opcional" conserva su texto
- **Contexto:** había que unificar la opción de horario en "Que el planificador elija la hora" y "Elegir yo la hora". Las tareas frecuentes tienen una tercera opción, la opcional.
- **Alternativas:** reducir el selector a dos opciones y mover "opcional" a una casilla; renombrar solo las dos.
- **Elegí:** renombrar flexible y fijo; "Opcional: la agregas tú cuando quieras" queda igual.
- **Por qué:** no es una forma de elegir la hora, sino de decidir si la tarea entra, y las sugerencias dependen de ella.

### D3. La semana es una vista de la pestaña Plan, no una pestaña nueva
- **Contexto:** B2 necesita un sitio. Un test existente fija las seis pestañas exactas, y la regla común prohíbe cambiar sus aserciones.
- **Alternativas:** agregar la pestaña y editar el test; ponerla en la barra lateral; un selector "Día | Semana" dentro de Plan.
- **Elegí:** el selector dentro de Plan.
- **Por qué:** no toca el test, es el patrón de Google Calendar y deja la semana junto al plan que abre. Por lo mismo, importar y exportar calendario y las propuestas van como botones con diálogo, no como pestañas.

### D4. Cuándo no se aplica la duración aprendida
- **Contexto:** CLAUDE.md solo prevé el caso en que la corrección pasa del tope de 3 h. La corrección también puede dejar una tarea sin sitio en su ventana, después de su plazo duro, o volver infactibles dos obligatorias que cabían.
- **Alternativas:** corregir siempre y dejar que la tarea quede fuera o el día sin plan; extender la opción A a esos casos.
- **Elegí:** extender la opción A: esa tarea usa su estimación, con un aviso que dice por qué. Si aun así no hay plan y con las estimaciones sí, se entrega ese. Las pausas y las tareas de horario fijo nunca se corrigen.
- **Por qué:** principios 3 y 4: explicar por qué algo no cabe y degradar antes que dejar un día sin plan.

### D5. Marcar como hecha no invalida el plan guardado
- **Contexto:** una tarea hecha sale del día armado, y B1 considera desactualizado un plan cuyo día cambió. Marcar la primera tarea de la mañana habría bloqueado la edición del resto del día.
- **Alternativas:** pedir "Volver a planificar" tras cada tarea hecha; comparar el día sin contar lo hecho.
- **Elegí:** comparar sin contar lo hecho. Al mover otra tarea, lo hecho conserva su hora. Se guarda la hora planificada (esquema 5), que la fase 9 usa para los hábitos.
- **Por qué:** marcar algo como hecho no es cambiar el día.
