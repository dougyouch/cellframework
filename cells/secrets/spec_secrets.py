import re
from typing import Any

from cells.model.resource_spec import ResourceSpec
from cells.secrets.secret_resolver import SecretResolver

_TOKEN = re.compile(r"\$\{secret:([^}]+)\}")


class SpecSecrets:
    """Fills the `${secret:REFERENCE}` tokens of a spec's url and options."""

    def __init__(self, resolver: SecretResolver):
        self._resolver = resolver

    async def resolved(self, spec: ResourceSpec) -> ResourceSpec:
        return spec.model_copy(
            update={
                "url": await self._fill(spec.url),
                "options": await self._fill(spec.options),
            }
        )

    async def _fill(self, value: Any) -> Any:
        if isinstance(value, str):
            return await self._fill_text(value)
        if isinstance(value, dict):
            return {key: await self._fill(item) for key, item in value.items()}
        if isinstance(value, list):
            return [await self._fill(item) for item in value]
        return value

    async def _fill_text(self, text: str) -> str:
        filled = text
        for reference in _TOKEN.findall(text):
            filled = filled.replace(
                f"${{secret:{reference}}}", await self._resolver.resolve(reference)
            )
        return filled
