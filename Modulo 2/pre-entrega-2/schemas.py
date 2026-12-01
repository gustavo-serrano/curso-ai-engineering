"""Contrato de salida: reglas locales de contenido con Pydantic v2."""

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class NivelCriticidad(str, Enum):
    baja = "baja"
    media = "media"
    alta = "alta"


class EntidadesTecnicas(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    # Las restricciones de contenido se validan localmente. El JSON Schema
    # enviado al proveedor conserva tipos simples, campos requeridos y Enum.
    tecnologias: list[str] = Field(
        description="Lista no vacía de tecnologías mencionadas explícitamente, sin inventar nombres."
    )
    nivel_de_criticidad: NivelCriticidad = Field(
        description="baja: informativo; media: degradación parcial; alta: impacto severo."
    )
    resumen_tecnico: str = Field(
        description="Resumen técnico breve, preciso, no vacío y basado únicamente en el texto."
    )

    @field_validator("tecnologias")
    @classmethod
    def validar_tecnologias(cls, valores: list[str]) -> list[str]:
        if not valores:
            raise ValueError("Se requiere al menos una tecnología explícita.")
        normalizados = [" ".join(nombre.split()) for nombre in valores]
        if any(not nombre for nombre in normalizados):
            raise ValueError("Los nombres de tecnologías no pueden estar vacíos.")
        return normalizados

    @field_validator("resumen_tecnico")
    @classmethod
    def validar_resumen(cls, valor: str) -> str:
        valor = " ".join(valor.split())
        if not valor:
            raise ValueError("El resumen técnico no puede estar vacío.")
        return valor

    @field_validator("nivel_de_criticidad", mode="before")
    @classmethod
    def normalizar_criticidad(cls, valor):
        return valor.strip() if isinstance(valor, str) else valor
