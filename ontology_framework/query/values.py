"""Type-check a filter value against a property type before it is bound as a SQL parameter."""
import pandas as pd

MAX_IN_VALUES = 100


def prepare_value(prop_type: str, operator: str, value):
    """Return (sql_placeholder, bound_value). Raises ValueError for values that do not fit the type.

    For operator "in" the placeholder is "?, ?, ..." and the bound value is a list.
    """
    if operator == "in":
        if not isinstance(value, list) or not value:
            raise ValueError("Operator 'in' needs a non-empty list of values.")
        if len(value) > MAX_IN_VALUES:
            raise ValueError(f"Operator 'in' accepts at most {MAX_IN_VALUES} values.")
        parts = [prepare_value(prop_type, "=", v) for v in value]
        return ", ".join(p for p, _ in parts), [b for _, b in parts]
    if value is None:
        raise ValueError("A filter needs a value (null/missing values are not supported).")
    if isinstance(value, (list, dict)):
        raise ValueError(f"Operator '{operator}' needs a single value; use operator 'in' for a list.")
    if operator == "contains":
        return "?", f"%{value}%"
    if prop_type in {"integer", "number"}:
        if isinstance(value, bool):
            raise ValueError("Filter value must be a number, not a boolean.")
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(f"Filter value {value!r} is not a number.") from None
        return "?", int(number) if prop_type == "integer" and number.is_integer() else number
    if prop_type in {"date", "datetime"}:
        try:
            parsed = pd.to_datetime(value)
        except (TypeError, ValueError):
            raise ValueError(f"Filter value {value!r} is not a valid {prop_type}.") from None
        if prop_type == "date":
            return "CAST(? AS DATE)", parsed.date().isoformat()
        return "CAST(? AS TIMESTAMP)", parsed.isoformat()
    if prop_type == "boolean":
        text = str(value).strip().lower()
        if text not in {"true", "false", "1", "0"}:
            raise ValueError(f"Filter value {value!r} is not a boolean.")
        return "?", text in {"true", "1"}
    return "?", str(value)  # string properties: always compare as text
