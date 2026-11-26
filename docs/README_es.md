# ami-field-tools — notas técnicas en español

**Qué resuelve:** configurar en masa objetos DLMS/COSEM de los medidores (por ejemplo, la lista de valores
del display o la retroiluminación) mediante tareas que ejecuta el sistema central a través de los
concentradores.

**Por qué es idempotente:** cada orden consume ancho de banda de la red PLC o RF, que es escaso. En lugar
de enviar la orden Set a todos los medidores, primero se lee el valor actual (Get), se compara con el
objetivo y solo se genera la orden Set para los medidores cuyo valor difiere. Si se vuelve a ejecutar
después de una campaña correcta, no se genera ninguna tarea.

**Estados:**
- `COMPLIANT`: el medidor ya tiene el valor objetivo.
- `NEEDS_CONFIG`: el valor es distinto; entra en la tarea Set.
- `ERROR` y `NO_RESPONSE`: hay que repetir la lectura; no se configura a ciegas.
- `INVALID_SERIAL`: la serie no cumple el patrón; nunca entra en una tarea.

**Por qué todo es configurable:** el formato del exporte de resultados, el patrón de serie y la plantilla
XML de las tareas cambian según el fabricante y el sistema central. Por eso no están fijados en el código.
Los objetos y valores del ejemplo son ilustrativos.

**Limitaciones:** solo se ha probado con datos sintéticos; la comparación es de texto normalizado, no de
tipos DLMS decodificados; la herramienta prepara los archivos de tarea pero no se comunica con los
medidores. La topología de la red PLC queda como trabajo futuro, cuando haya exportes para validarla.

---

**Autor:** Brayam Martinez · **Licencia:** [MIT](../LICENSE) · Desarrollado con asistencia de IA (Claude).
