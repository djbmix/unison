# Unison

Encuentra y limpia música duplicada en tu backup. Arrastras la carpeta (o el disco entero),
Unison escanea todo, te muestra los grupos de duplicados y tú eliges cuál conservar.

## Compilar en tu Mac (Intel)

1. Instala **Python 3.10 o superior** desde https://www.python.org/downloads/macos/
   (el Python 3.9 de las herramientas de Xcode puede dar problemas con PySide6).
2. Descomprime el zip, abre **Terminal** y entra a la carpeta:
   ```
   cd ruta/a/Unison
   ./build_mac.sh
   ```
   Si dice "permission denied": `chmod +x build_mac.sh run.sh` y vuelve a intentarlo.
3. Al terminar tendrás **`dist/Unison.app`**. Arrástrala a *Aplicaciones*.

Para probarlo sin compilar: `./run.sh`

Si macOS dice que la app "no se puede abrir": clic derecho sobre Unison.app → **Abrir** → Abrir.
Si tu backup está en un disco externo o en Documentos/Escritorio, acepta el permiso de acceso
que pida macOS (o actívalo en Ajustes → Privacidad y seguridad → Acceso total al disco).

## Modos de búsqueda

| Modo | Qué detecta |
|---|---|
| **Exacto** | Mismo nombre + misma duración + mismo tamaño. Con "Confirmar con hash" (activado por defecto) se verifica además el contenido byte a byte, así que no hay falsos positivos. |
| **Idéntico (hash)** | Mismo contenido aunque el nombre sea distinto (SHA-256). El más fiable. |
| **Similar** | Misma canción (artista + título por etiquetas o por nombre de archivo) con duración parecida: detecta MP3 vs FLAC, nombres distintos, etc. Ajustable con "Diferencia de duración". Revisa cada grupo antes de eliminar. |

## Cómo se usa

- **Arrastra** carpetas a la ventana (se pueden soltar varias; se acumulan) y el escaneo empieza solo.
- Al terminar el escaneo, en cada grupo una copia queda **✔ CONSERVAR** (la de mejor calidad) y las demás **✖ ELIMINAR**.
  - Doble clic o barra espaciadora sobre una copia: alternar conservar / eliminar.
  - **Conservar solo esta**: deja esa y marca las demás del grupo para eliminar.
  - **Enviar solo esta a la papelera**: manda únicamente la copia seleccionada, sin tocar las otras marcadas.
  - **Enviar marcadas a la papelera (N)**: manda de una vez todas las que están en rojo ✖ ELIMINAR.
  - Siempre queda al menos una copia por grupo.
  - Selector **Selección automática**: cambia la regla para todos los grupos (mejor calidad, más antigua, más nueva, ruta más corta, mayor tamaño) o desmarca todo.
- **Columnas**: arrastra el borde de un encabezado para cambiar su ancho. Botón **Columnas ▾** (o clic derecho en los encabezados) para mostrar u ocultar columnas. Unison recuerda tu configuración.
- **▶ Reproducir** para comparar copias antes de decidir.
- **Modo simulación**: muestra qué se eliminaría sin tocar nada.
- **Exportar CSV**: reporte completo, se abre en Excel/Numbers.
- Nada se borra definitivamente: todo va a la **papelera**.
- Botón arriba a la derecha: modo oscuro (Midnight Pro) / claro.

## Estructura

```
main.py            arranque
unison/scanner.py  motor (escaneo, metadatos, hash, agrupación)
unison/ui.py       interfaz
unison/theme.py    paletas y estilos
tests/             prueba del motor: python3 tests/test_scanner.py
```

Se ignoran archivos ocultos y los "._archivo" que macOS crea en discos externos.
