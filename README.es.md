![Coach PoE2: copiá un objeto en Path of Exile 2 y mirá al instante si le sirve a tu personaje](assets/banner.es.png)

# Coach PoE2

[English](README.md) · **Español**

[![Última versión](https://img.shields.io/github/v/release/g2vl-labs/coach-poe2?label=versi%C3%B3n)](https://github.com/g2vl-labs/coach-poe2/releases/latest)
[![Pruebas](https://github.com/g2vl-labs/coach-poe2/actions/workflows/ci.yml/badge.svg)](https://github.com/g2vl-labs/coach-poe2/actions/workflows/ci.yml)

Coach PoE2 es una ventana que aparece sobre Path of Exile 2. Copiás un objeto con **Ctrl+C** y te dice si conviene ponértelo, comparándolo con tu personaje. Los cálculos los hace Path of Building 2 en tu PC.

**[Descargar para Windows](https://github.com/g2vl-labs/coach-poe2/releases/latest)** · [Cambios de cada versión](CHANGELOG.md) · [Informar un problema](https://github.com/g2vl-labs/coach-poe2/issues)

![Comparación de un anillo y aviso al subir de nivel](docs/coach.es.png)

## Qué hace

| Cuando | El coach te muestra |
|---|---|
| Copiás un objeto con Ctrl+C | **Ponételo**, **Depende** o **No te lo pongas**, y cuánto cambian daño, aguante, vida y resistencias |
| Subís de nivel | La mejor pasiva cercana de daño y la mejor de defensa |
| Tocás **Precio** | El mercado oficial en tu navegador, filtrado por objetos parecidos |
| Hacés una pregunta | Una respuesta del asistente, que ve tu equipo, gemas, pasivas y notas |
| Morís dos veces en la misma zona | Un consejo del asistente sobre qué ajustar |

Si usás Exiled Exchange 2, también funciona con su tecla de precios: ves los precios en su panel y el consejo del coach al lado.

## Instalación

Necesitás Windows 10 u 11, [Path of Building 2](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2/releases) instalado y el juego en inglés, en pantalla completa en ventana.

1. Descargá `CoachPoE2-Setup-<versión>.exe` de la [última versión](https://github.com/g2vl-labs/coach-poe2/releases/latest).
2. Abrilo y seguí los pasos. No pide permisos de administrador.
3. Abrí **Coach PoE2** desde el menú Inicio.

El instalador no tiene firma digital, así que Windows puede avisar que el editor es desconocido. Cada versión trae un archivo `.sha256` para comprobar la descarga con `Get-FileHash`, y se compila en GitHub a partir de este código.

Para actualizar, instalá la versión nueva encima: se conservan tu personaje y tus ajustes.

## Primeros pasos

**Elegí el idioma.** El programa arranca en inglés. Tocá **ES** abajo a la derecha de la ventana para pasarlo a español; queda guardado.

**Cargá tu personaje.** Exportá el código desde Path of Building 2, o importá el personaje en [solvedexile](https://app.solvedexile.com/poe2) y tocá **Builds → Copy build code**. Después tocá **Actualizar** en el coach.

Repetilo cuando cambies pasivas o gemas. Si solo cambiaste una pieza de equipo, alcanza con copiarla y tocar **Me lo puse**.

**Movelo a donde te quede cómodo.** Mantené **Alt** y arrastralo desde cualquier parte. La **✕** lo guarda junto al reloj; para cerrarlo, clic derecho en el ícono y **Salir**. Se esconde solo cuando salís del juego.

**Contale cómo jugás.** En `notes.md` podés escribir tu estilo y lo que no querés que te recomiende. El asistente lo lee en cada consulta.

## El asistente

Es opcional. Si tenés instalado uno de estos programas con tu sesión iniciada, el coach lo detecta y lo usa con tu propia suscripción:

| Asistente | Programa |
|---|---|
| Claude | [Claude Code](https://code.claude.com/docs) |
| Codex (experimental) | [Codex CLI](https://developers.openai.com/codex/cli) |

La conexión con Codex todavía no se probó con una cuenta activa. Si la usás, [contanos cómo te fue](https://github.com/g2vl-labs/coach-poe2/issues).

Si tenés los dos, elegís cuál usar en los ajustes. No usa claves de API ni te pide contraseñas, y cada consulta cuenta para el límite de tu plan. Sin asistente siguen funcionando la comparación de objetos, las pasivas y el mercado.

## Ajustes y privacidad

Todo se guarda en `%APPDATA%\CoachPoE2`:

| Archivo | Contenido |
|---|---|
| `settings.json` | Idioma (`en` o `es`), asistente (`auto`, `claude`, `codex` u `off`), liga, personaje y rutas |
| `notes.md` | Tus notas sobre cómo jugás |
| `build/actual.xml` | Tu personaje |
| `coach.log` | Registro para revisar si algo falla |

El coach no tiene servidor ni recopila datos. Cuando interviene el asistente, tu personaje, tus notas y el objeto copiado se envían a su proveedor (Anthropic u OpenAI). Con `"assistant": "off"` no se envía nada.

## Reglas de Path of Exile 2

El coach sigue la [política de GGG para herramientas de terceros](https://www.pathofexile.com/developer/docs), pero GGG no lo revisó ni lo aprobó. Usalo bajo tu criterio.

- Lee el registro `Client.txt` y lo que copiás dentro del juego, una vez por cada copia.
- No accede a la memoria ni modifica archivos del juego.
- No aprieta teclas ni automatiza acciones.
- No consulta la API interna del mercado. **Precio** solo abre la página oficial.

Por eso no puede leer tu personaje automáticamente: hay que actualizarlo a mano.

## Límites

- Los resultados son estimaciones de Path of Building. En armaduras con runas el cálculo es aproximado.
- No avisa si un objeto te deja sin atributos para usar una gema; sí muestra cuántos perdés.
- Se probó sobre todo con un Monk / Martial Artist. Si algo no cierra con tu clase, [abrí un issue](https://github.com/g2vl-labs/coach-poe2/issues).

## Si algo falla

- **No aparece:** el juego tiene que estar en pantalla completa en ventana. Probá con un clic en el ícono junto al reloj.
- **No avisa niveles ni muertes:** revisá `character` y `game_log` en `settings.json`. Las barras de las rutas van dobles: `"D:\\Juegos\\..."`.
- **Sigue el nivel o las muertes de otro:** pudo detectar a alguien de tu grupo; poné tu personaje en `character` y volvé a abrirlo.
- **El asistente no responde:** abrí su programa en una terminal y comprobá que tu sesión siga activa.

Si sigue fallando, abrí un issue y pegá las últimas líneas de `coach.log`. Antes de publicarlas, sacá los datos personales que veas.

## Desarrollo

Hace falta Python 3.11 o posterior.

```powershell
git clone https://github.com/g2vl-labs/coach-poe2.git
cd coach-poe2
py -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m coach_poe2     # abrir
.venv\Scripts\python -m pytest         # pruebas
.\packaging\build.ps1                  # generar el instalador (usa Inno Setup 6)
```

## Colaborar

Cualquiera puede usar, modificar y ampliar este proyecto. Las ideas, correcciones y funciones nuevas son bienvenidas: mirá [cómo colaborar](CONTRIBUTING.md) (en inglés; podés escribir en español).

## Créditos

- [Path of Building 2](https://github.com/PathOfBuildingCommunity/PathOfBuilding-PoE2), que hace todos los cálculos.
- [Path of Assistant](https://github.com/ariftahab/path-of-assistant) (MIT), de donde sale la conexión con Path of Building. Su licencia está incluida en el código.

## Licencia

[MIT](LICENSE). Podés usar, modificar y compartir el código, incluso con fines comerciales, si conservás el aviso de autoría. Las partes tomadas de Path of Assistant mantienen su propio aviso MIT.

This product isn't affiliated with or endorsed by Grinding Gear Games in any way.
