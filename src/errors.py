"""Las formas de decir que no, sin HTTP: el servicio lanza estas excepciones y main.py las traduce."""


class NotFoundError(Exception):
    """El ensayo o la lectura no existen: 404."""


class BusinessRuleError(Exception):
    """Los datos son válidos, pero una regla del radar los rechaza: 409."""


class ForbiddenError(Exception):
    """La persona está identificada, pero no puede hacer esto: 403."""
