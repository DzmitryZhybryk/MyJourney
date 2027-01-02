from app.shared.exceptions import InvariantViolationError


class FieldTypeError(InvariantViolationError):
    """Значение поля не того типа, что объявлен у поля: оно пришло в обход статической проверки типов."""

    message = "Значение поля не того типа"
