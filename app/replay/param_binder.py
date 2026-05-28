from __future__ import annotations

from typing import Any

from app.agents.schemas import CanonicalIntent, WorkflowTemplate


class ParameterBindingError(ValueError):
    pass


class ParameterBinder:
    def bind(self, template: WorkflowTemplate, intent: CanonicalIntent) -> dict[str, Any]:
        bound = dict(intent.parameters)
        missing = [name for name in template.required_params if not bound.get(name)]
        if missing:
            raise ParameterBindingError(f"Missing required parameters: {', '.join(missing)}")
        return bound


def resolve_params(raw_params: dict[str, Any], bound_params: dict[str, Any], step_outputs: dict[str, Any]) -> dict[str, Any]:
    def resolve(value: Any) -> Any:
        if isinstance(value, str) and value.startswith("$"):
            ref = value[1:]
            if "." in ref:
                step_name, attr = ref.split(".", 1)
                current = step_outputs.get(step_name)
                for part in attr.split("."):
                    if part == "output":
                        continue
                    if isinstance(current, dict):
                        current = current.get(part)
                return current
            return bound_params.get(ref)
        if isinstance(value, dict):
            return {k: resolve(v) for k, v in value.items()}
        if isinstance(value, list):
            return [resolve(item) for item in value]
        return value

    return {key: resolve(value) for key, value in raw_params.items()}
