# Cambios

Todos los cambios importantes del proyecto se anotan acá.
El formato sigue [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y las versiones, [SemVer](https://semver.org/lang/es/).

## [1.0.0] - 2026-12-24

Primera versión con instalador.

### Agregado

- Instalador para Windows que no pide administrador, sin necesidad de Python ni Git.
- Elección del asistente (`assistant` en `settings.json`): `auto`, `claude`, `codex` u `off`.
  Las respuestas indican qué asistente las dio.
- Detección del registro del juego y del personaje en el primer arranque.
- Liga configurable (`league`).
- `--self-test <build.xml>` para revisar una instalación sin abrir ventanas.
- Pruebas automáticas y publicación del instalador desde GitHub Actions.

### Cambiado

- Los datos pasan a `%APPDATA%\CoachPoE2` (ajustes, personaje, notas y registro).
- El botón **Precio** arma la búsqueda con la lista de mods que trae Path of Building 2;
  ya no hace falta un catálogo aparte.
- El motor de cálculo de Path of Assistant viene incluido.
- Al copiar un objeto ya no hace falta que se haya encontrado el registro del juego.

### Corregido

- **Precio** ya funciona con los bastones (*Staves*).
- Un código de build cortado o dañado ya no reemplaza tu personaje.
- Las muertes se cuentan por zona también en la campaña.
- Si `settings.json` no se puede leer, el asistente queda apagado y el archivo no se toca.
- Al cerrar el coach, o si se cae, se cierran también los procesos que abrió.
