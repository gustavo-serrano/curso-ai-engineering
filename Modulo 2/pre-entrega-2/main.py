"""Demostración asíncrona. Por defecto no consume servicios externos."""

import asyncio
import logging

from chain import TEXTO_EJEMPLO, ErrorExtraccion, cargar_configuracion, process_text


async def main():
    config = cargar_configuracion()
    logging.basicConfig(
        level=config.log_level,
        format="%(levelname)s %(name)s: %(message)s",
    )
    print("=== PRE-ENTREGA 2: PIPELINE VALIDADO ===", flush=True)
    print(f"Modo simulado: {config.modo_simulado}", flush=True)
    texto = TEXTO_EJEMPLO
    resultado = await process_text(texto)
    print(resultado.model_dump_json(indent=2))
    print(f"Tipo de dato: {type(resultado).__name__}", flush=True)

    # Estas dos demostraciones son fixtures locales; jamás se ejecutan en modo real.
    if config.modo_simulado:
        print("\nRecuperación simulada: primer intento inválido, segundo válido.", flush=True)
        recuperado = await process_text(texto, escenario="invalido_luego_valido")
        print(f"Recuperado: {type(recuperado).__name__}", flush=True)

        print("\nEjemplo ambiguo: sin tecnologías identificables.", flush=True)
        try:
            await process_text(
                "Algo no funciona y no hay más detalles.", escenario="sin_tecnologias"
            )
        except ErrorExtraccion as error:
            print(f"Error esperado: {error}")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as error:
        # No mostrar detalles de errores externos potencialmente sensibles.
        print(f"No se pudo completar el programa: {type(error).__name__}")
        raise SystemExit(1) from None
