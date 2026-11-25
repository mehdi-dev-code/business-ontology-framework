"""Type-check a filter value against a property type before it is bound as a SQL parameter."""
import pandas as pd


def prepare_value(prop_type: str, operator: str, value):
    """Return (sql_placeholder, bound_value). Raises ValueError for values that do not fit the type."""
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
    return "?", value
