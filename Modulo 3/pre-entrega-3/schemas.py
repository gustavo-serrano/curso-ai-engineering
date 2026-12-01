"""Contrato de respuesta: referencias obligatorias o abstención explícita."""

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class RAGResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    respuesta: str = Field(description="Respuesta respaldada por el contexto, o exactamente No lo sé.")
    referencias: list[str] = Field(description="Identificadores de los chunks que respaldan la respuesta.")
    informacion_encontrada: bool = Field(description="Indica si el contexto contiene la respuesta.")

    @field_validator("respuesta")
    @classmethod
    def texto_no_vacio(cls, valor):
        valor = valor.strip()
        if not valor:
            raise ValueError("La respuesta no puede estar vacía.")
        return valor

    @field_validator("referencias")
    @classmethod
    def referencias_validas(cls, valores):
        valores = [valor.strip() for valor in valores]
        if any(not valor for valor in valores) or len(valores) != len(set(valores)):
            raise ValueError("Referencias vacías o duplicadas.")
        return valores

    @model_validator(mode="after")
    def validar_coherencia(self):
        if self.informacion_encontrada:
            if not self.referencias or self.respuesta == "No lo sé":
                raise ValueError("Una respuesta positiva requiere referencias y contenido.")
        elif self.respuesta != "No lo sé" or self.referencias:
            raise ValueError("La abstención exige No lo sé y referencias vacías.")
        return self
