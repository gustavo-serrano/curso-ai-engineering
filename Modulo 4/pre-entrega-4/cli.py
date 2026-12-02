"""Frontera CLI sin cuerpos HTTP, trazas o secretos en consola."""
import logging
import os
from dotenv import dotenv_values
from pydantic import ValidationError
from config import BASE_DIR, setup_logging


def safe_message(message):
    values = {**dotenv_values(BASE_DIR / '.env', interpolate=False), **os.environ}
    for name in ('PINECONE_API_KEY', 'OPENAI_API_KEY', 'ANTHROPIC_API_KEY'):
        value = values.get(name)
        if value:
            message = message.replace(value, '[REDACTED]')
    return message


def run(main):
    setup_logging()
    try:
        main()
    except ValidationError as exc:
        fields = ', '.join('.'.join(map(str, e['loc'])) or 'configuración' for e in exc.errors())
        logging.error('Configuración o datos inválidos en: %s. Revisá los valores; no se imprimen entradas.', fields)
        raise SystemExit(1) from None
    except (ValueError, TimeoutError) as exc:
        # Solo mensajes de validación propios; los SDK no deben exponer cuerpos HTTP.
        logging.error('%s', safe_message(str(exc)))
        raise SystemExit(1) from None
    except Exception as exc:
        logging.error('Fallo %s. Revisá conectividad, credenciales y cuotas; no se imprime el cuerpo del error.', type(exc).__name__)
        raise SystemExit(1) from None
