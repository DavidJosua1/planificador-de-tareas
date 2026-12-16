# Decisiones tomadas sin preguntar

Registro del trabajo autónomo del 16 de diciembre de 2026 (cierre de la fase 7, fases 8 y 9).
Cada entrada dice el contexto, las alternativas, qué se eligió y por qué. Lo pendiente va primero.

## Pendiente

Ordenado por importancia.

1. **Comprobar si Google Calendar respeta los recordatorios del `.ics`.** Necesita tu cuenta. Los pasos están en D6 y el archivo, en `docs/prueba-recordatorios.ics`.
2. **Probar la importación con tu dirección secreta real.** El código y sus tests están, pero nunca se descargó nada de Google (ver D7). El camino por archivo `.ics` sí se probó en el navegador.
3. **Un rechazo no se puede deshacer desde la interfaz.** Ni "No sugerir" en un hábito ni "Rechazar" en la semana propuesta tienen todavía un botón para recuperarlos. La función existe para hábitos (`habitos.olvidar_rechazos`); falta decidir dónde ponerla.
4. **"Planificar la semana" y "Proponer mi semana" se parecen.** El primero reparte solo las tareas para repartir, a 28 días; el segundo propone 7 días, con hábitos, uno por uno. Funcionan, pero conviene que los uses y decidas si deberían ser un solo botón.
5. **Revisar qué aprende cada edición** (D11). Es una heurística razonable, sin datos tuyos detrás.
6. **La probabilidad de la semana solo se calcula si todos los bloques nuevos de la tarea caen en los 7 días con hora.** Más allá no se muestra ninguna, en vez de inventarla.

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

### D6. El .ics se construyó antes de comprobar los recordatorios en Google
- **Contexto:** CLAUDE.md decía comprobar con una importación real, antes de hacer la interfaz, si Google respeta los `VALARM`. Esa prueba necesita tu cuenta, y el encargo pide no iniciar sesión y dejarte las instrucciones.
- **Alternativas:** detener la etapa C; construirla y dejar la prueba lista.
- **Elegí:** construirla. **Sigue sin comprobarse que Google respete los recordatorios.**
- **Cómo comprobarlo (unos minutos):**
  1. En Google Calendar, crea un calendario nuevo de prueba: Configuración > Añadir calendario > Crear calendario, llámalo "Prueba planificador".
  2. Configuración > Importar y exportar > Importar. Elige `docs/prueba-recordatorios.ics` y, como calendario de destino, "Prueba planificador". **No lo importes en tu calendario principal.**
  3. Ve al lunes 21 de diciembre de 2026. Debe haber dos eventos: "Prueba 1" de 10:00 a 11:00 y "Prueba 2" de 16:00 a 17:00 (hora de este equipo al generarlo).
  4. Abre cada uno y mira sus notificaciones: la primera debería decir 10 minutos antes y la segunda 1 hora antes. Si ves otra cosa (ninguna, o la predeterminada del calendario), Google no respeta el `VALARM`.
  5. Para limpiar, elimina el calendario "Prueba planificador".
- Si no los respeta, el selector "Recordatorio" del diálogo de exportación sobra y conviene cambiarlo por un aviso de que se configuran en Google.

### D7. Cómo se trata la dirección secreta de Google Calendar
- **Contexto:** la dirección da acceso de lectura al calendario entero.
- **Alternativas:** cifrarla (la biblioteca estándar no trae cifrado y la clave viviría al lado); no guardarla nunca; guardarla solo si se pide.
- **Elegí:** guardarla solo si marcas "Recordarla en este equipo", en la tabla `ajustes` de tu base local. El campo es de tipo contraseña, la app no la vuelve a mostrar, "Olvidar la dirección" la borra y ningún error la incluye (hay tests). Solo se acepta `https://calendar.google.com/calendar/ical/...` y no se siguen redirecciones.
- **Ten en cuenta:** dentro de la base está **en texto plano**. La base y sus copias `.bak` están en `.gitignore`, pero si compartes ese archivo, compartes la dirección. La descarga real desde Google no se probó (no uso tu cuenta): los tests la simulan.

### D8. Qué se importa de un calendario
- **Contexto:** iCal admite mucho más de lo que el planificador modela.
- **Elegí:** repeticiones semanales y diarias (con fecha de fin o número de veces) pasan a eventos fijos; lo puntual, a evento de su día. Se redondea a medias horas y se recorta a 06:00-22:00, diciéndolo en la vista previa. Mensuales, cada dos semanas, de todo el día y cambios a una sola fecha no se importan y se listan con su motivo. Lo pasado solo se cuenta. Importar dos veces no duplica, y algo que choca con un evento que ya tienes no entra.
- **Por qué:** principios 1, 2 y 3.

### D9. Cómo funciona el reparto de la semana
- **Contexto:** CLAUDE.md fija los dos niveles, pero no de dónde salen las tareas de varios días, qué pasa con hoy, ni qué se toca de lo ya planificado.
- **Elegí:**
  - Hay una lista nueva, "tareas para repartir" (esquema 6): duración total, prioridad y, opcionales, fecha límite y dependencias. Todas se pueden partir en bloques de máximo 3 h.
  - El horizonte es de 28 días y **empieza mañana**: el plan de hoy no se toca. Detalle con horas para 7 días; más allá, solo el día.
  - Una tarea entra entera o queda fuera con su motivo. Una dependiente empieza en un día posterior al de su predecesora.
  - Lo ya repartido no se mueve al volver a repartir; solo se reparte lo que falta. Un bloque de un día pasado que no marcaste como hecho vuelve a contar como pendiente.
  - Si un día ya tiene plan guardado, se rehace con "Volver a planificar" (conserva fijadas y quitadas). Si meter un bloque dejaría fuera algo que antes cabía, ese bloque se va a otro día.
  - Primero se muestra la propuesta; nada se guarda hasta aprobarla.
- **Por qué:** principios 1, 2 y 3.

### D10. Partir en bloques reemplaza la opción A
- **Elegí:** si la duración aprendida pasa de 3 h, la tarea del día se planifica como "Nombre (1 de 2)" y "Nombre (2 de 2)", con la segunda después de la primera. Marcarla como hecha marca ambas. La opción A queda solo para cuando tampoco se puede partir (su ventana o su plazo duro no lo permiten).

### D11. Las preferencias sí ajustan pesos
- **Contexto:** la fase 9 original en CLAUDE.md decía "sin ajustar los pesos del objetivo". El encargo pide explícitamente aprender "con un promedio móvil exponencial sobre los pesos, con límites".
- **Elegí:** lo que dice el encargo, por ser posterior. Solo se ajustan tres pesos (energía, prioridad y descanso), con α = 0,15 y acotados a entre la mitad y el doble; la energía nunca pesa menos que la prioridad. Solo se aprende de cambios que llegaste a guardar, solo afecta a "Mi día" y a la semana, se ve en pantalla, se puede apagar y se puede olvidar.
- **Qué enseña cada edición:** mover a una hora de más o menos energía mueve el peso de la energía; moverla antes o después, el de la prioridad; quitar algo que formaba parte de 2 h o más seguidas sube el del descanso. Fijar es parte de mover.
- **Para revisar:** esta correspondencia es una heurística razonable, no algo medido con datos tuyos.

### D12. Qué es un hábito y qué hace la propuesta
- **Elegí:** algo es un hábito de los martes si lo marcaste como hecho en 3 o más de los últimos 6 martes, con el mismo nombre (sin contar mayúsculas ni tildes). La propuesta cubre los 7 días desde mañana y junta hábitos y bloques de las tareas para repartir. Lo aprobado se comprueba de uno en uno con el planificador diario: lo que no cabe o dejaría algo fuera no se guarda, y se dice por qué. Un rechazo vale para ese elemento en esa fecha; "No sugerir" silencia el hábito entero. Dos correcciones seguidas de la duración o del día al mismo valor cambian la siguiente propuesta.
- **Alternativas:** marcar todo como aprobado por defecto (menos clics, pero contradice "el sistema propone y yo apruebo"); usar un modelo estadístico más fino (menos explicable).
