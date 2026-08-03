"""
Validadores centralizados para input sanitization
Previene: SQL injection (defense in depth), type confusion, boundary violations
"""
import re
from typing import Any, Dict, List, Optional, Union
from django.core.exceptions import ValidationError
import logging

logger = logging.getLogger(__name__)


class InputValidator:
    """Validador centralizado para sanitizar y validar inputs"""

    # Límites de seguridad
    MAX_STRING_LENGTH = 500
    MAX_TEXT_LENGTH = 50000
    MAX_SEARCH_LENGTH = 200
    MAX_ARRAY_LENGTH = 1000
    MAX_INTEGER = 2147483647
    MIN_INTEGER = -2147483648

    # Patrones peligrosos regex
    DANGEROUS_PATTERNS = [
        r"(?i)(union|select|insert|update|delete|drop|truncate|exec|execute|script|alert|onclick)",
        r"(<script|javascript:|onerror=|onload=)",
        r"(\$\{.*\}|%\{.*\})",  # Template injection
    ]

    @staticmethod
    def _is_dangerous_string(value: str) -> bool:
        """Detecta patrones peligrosos en strings"""
        if not isinstance(value, str):
            return False

        for pattern in InputValidator.DANGEROUS_PATTERNS:
            if re.search(pattern, value):
                logger.warning(f"Dangerous pattern detected: {pattern[:30]}...")
                return True

        return False

    @staticmethod
    def validate_string(
        value: Any,
        field_name: str = "field",
        max_length: int = None,
        allow_empty: bool = False,
        pattern: str = None
    ) -> str:
        """
        Valida un string
        - Verifica tipo
        - Verifica longitud
        - Verifica patrones peligrosos
        - Verifica regex custom
        """
        # Tipo
        if not isinstance(value, str):
            raise ValidationError(f"{field_name} debe ser texto")

        # Vacío
        if not value and not allow_empty:
            raise ValidationError(f"{field_name} no puede estar vacío")

        # Longitud
        max_len = max_length or InputValidator.MAX_STRING_LENGTH
        if len(value) > max_len:
            raise ValidationError(f"{field_name} no puede exceder {max_len} caracteres")

        # Patrones peligrosos
        if InputValidator._is_dangerous_string(value):
            raise ValidationError(f"{field_name} contiene caracteres no permitidos")

        # Regex custom
        if pattern and not re.match(pattern, value):
            raise ValidationError(f"{field_name} tiene un formato inválido")

        return value.strip()

    @staticmethod
    def validate_integer(
        value: Any,
        field_name: str = "field",
        min_value: int = None,
        max_value: int = None
    ) -> int:
        """
        Valida un integer
        - Verifica tipo
        - Verifica rango
        """
        # Tipo
        if isinstance(value, bool):  # bool es subclass de int en Python
            raise ValidationError(f"{field_name} debe ser un número entero")

        if not isinstance(value, int):
            try:
                value = int(value)
            except (ValueError, TypeError):
                raise ValidationError(f"{field_name} debe ser un número entero válido")

        # Rango global
        if value > InputValidator.MAX_INTEGER or value < InputValidator.MIN_INTEGER:
            raise ValidationError(f"{field_name} fuera de rango permitido")

        # Rango custom
        if min_value is not None and value < min_value:
            raise ValidationError(f"{field_name} debe ser >= {min_value}")
        if max_value is not None and value > max_value:
            raise ValidationError(f"{field_name} debe ser <= {max_value}")

        return value

    @staticmethod
    def validate_float(
        value: Any,
        field_name: str = "field",
        min_value: float = None,
        max_value: float = None
    ) -> float:
        """Valida un float con rango"""
        if isinstance(value, bool):
            raise ValidationError(f"{field_name} debe ser un número decimal")

        try:
            value = float(value)
        except (ValueError, TypeError):
            raise ValidationError(f"{field_name} debe ser un número decimal válido")

        if min_value is not None and value < min_value:
            raise ValidationError(f"{field_name} debe ser >= {min_value}")
        if max_value is not None and value > max_value:
            raise ValidationError(f"{field_name} debe ser <= {max_value}")

        return value

    @staticmethod
    def validate_date(
        value: Any,
        field_name: str = "field"
    ) -> str:
        """Valida formato de fecha (YYYY-MM-DD)"""
        if not isinstance(value, str):
            raise ValidationError(f"{field_name} debe ser texto")

        date_pattern = r'^\d{4}-\d{2}-\d{2}$'
        if not re.match(date_pattern, value):
            raise ValidationError(f"{field_name} debe ser formato YYYY-MM-DD")

        try:
            from datetime import datetime
            datetime.strptime(value, '%Y-%m-%d')
        except ValueError:
            raise ValidationError(f"{field_name} es una fecha inválida")

        return value

    @staticmethod
    def validate_email(
        value: Any,
        field_name: str = "email"
    ) -> str:
        """Valida formato de email"""
        value = InputValidator.validate_string(value, field_name, max_length=254)

        email_pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
        if not re.match(email_pattern, value):
            raise ValidationError(f"{field_name} es inválido")

        return value.lower()

    @staticmethod
    def validate_choice(
        value: Any,
        field_name: str,
        choices: List[str]
    ) -> str:
        """Valida que value esté en una lista de opciones permitidas"""
        if not isinstance(value, str):
            raise ValidationError(f"{field_name} debe ser texto")

        if value not in choices:
            raise ValidationError(
                f"{field_name} debe ser uno de: {', '.join(choices)}"
            )

        return value

    @staticmethod
    def validate_list(
        value: Any,
        field_name: str = "field",
        max_length: int = None,
        item_type: type = None
    ) -> list:
        """Valida una lista"""
        if not isinstance(value, list):
            raise ValidationError(f"{field_name} debe ser una lista")

        # Longitud
        max_len = max_length or InputValidator.MAX_ARRAY_LENGTH
        if len(value) > max_len:
            raise ValidationError(f"{field_name} no puede tener más de {max_len} elementos")

        # Tipo de items
        if item_type:
            for i, item in enumerate(value):
                if not isinstance(item, item_type):
                    raise ValidationError(
                        f"{field_name}[{i}] debe ser de tipo {item_type.__name__}"
                    )

        return value

    @staticmethod
    def validate_dict(
        value: Any,
        field_name: str = "field",
        required_keys: List[str] = None,
        allowed_keys: List[str] = None
    ) -> dict:
        """Valida un diccionario"""
        if not isinstance(value, dict):
            raise ValidationError(f"{field_name} debe ser un objeto")

        # Keys requeridas
        if required_keys:
            missing = set(required_keys) - set(value.keys())
            if missing:
                raise ValidationError(
                    f"{field_name} requiere keys: {', '.join(missing)}"
                )

        # Keys permitidas
        if allowed_keys:
            invalid = set(value.keys()) - set(allowed_keys)
            if invalid:
                raise ValidationError(
                    f"{field_name} contiene keys no permitidas: {', '.join(invalid)}"
                )

        return value

    @staticmethod
    def validate_search_query(
        value: Any,
        field_name: str = "search"
    ) -> str:
        """Valida query de búsqueda (muy restrictivo)"""
        value = InputValidator.validate_string(
            value,
            field_name,
            max_length=InputValidator.MAX_SEARCH_LENGTH,
            allow_empty=True
        )

        # Bloquear operadores especiales de búsqueda
        dangerous_search_chars = ['*', '%', '_', '|', '&', '(', ')', '[', ']']
        for char in dangerous_search_chars:
            if char in value:
                raise ValidationError(
                    f"{field_name} contiene caracteres no permitidos"
                )

        return value

    @staticmethod
    def validate_whitelist(
        value: Any,
        field_name: str,
        whitelist: List[str]
    ) -> str:
        """Valida contra whitelist explícita"""
        if not isinstance(value, str):
            raise ValidationError(f"{field_name} debe ser texto")

        if value not in whitelist:
            logger.warning(f"Whitelist violation: {field_name}={value}")
            raise ValidationError(f"{field_name} no está en la lista permitida")

        return value


class PolinizacionValidator:
    """Validadores específicos para Polinizacion"""

    VALID_STATES = ['INICIAL', 'EN_PROCESO_TEMPRANO', 'EN_PROCESO_AVANZADO', 'FINALIZADO']
    VALID_TYPES = ['SELF', 'SIBBLING', 'HYBRID']

    @staticmethod
    def validate_update_data(data: Dict[str, Any]) -> Dict[str, Any]:
        """Valida data para UPDATE de polinización"""
        validated = {}

        # Estado (si se proporciona)
        if 'estado' in data:
            validated['estado'] = InputValidator.validate_choice(
                data['estado'],
                'estado',
                PolinizacionValidator.VALID_STATES
            )

        # Fechas
        if 'fechapol' in data:
            validated['fechapol'] = InputValidator.validate_date(data['fechapol'], 'fechapol')
        if 'fechamad' in data:
            validated['fechamad'] = InputValidator.validate_date(data['fechamad'], 'fechamad')

        # Strings cortos
        for field in ['codigo', 'tipo_polinizacion', 'observaciones']:
            if field in data:
                max_len = 5000 if field == 'observaciones' else 100
                validated[field] = InputValidator.validate_string(
                    data[field],
                    field,
                    max_length=max_len,
                    allow_empty=field == 'observaciones'
                )

        # Números
        for field in ['cantidad_capsulas', 'cantidad_solicitada', 'cantidad_disponible']:
            if field in data:
                validated[field] = InputValidator.validate_integer(
                    data[field],
                    field,
                    min_value=0,
                    max_value=1000000
                )

        return validated


class GerminacionValidator:
    """Validadores específicos para Germinacion"""

    VALID_STATES = ['INICIAL', 'EN_PROCESO', 'FINALIZADO']

    @staticmethod
    def validate_update_data(data: Dict[str, Any]) -> Dict[str, Any]:
        """Valida data para UPDATE de germinación"""
        validated = {}

        # Estado
        if 'estado' in data:
            validated['estado'] = InputValidator.validate_choice(
                data['estado'],
                'estado',
                GerminacionValidator.VALID_STATES
            )

        # Fechas
        if 'fecha_siembra' in data:
            validated['fecha_siembra'] = InputValidator.validate_date(
                data['fecha_siembra'],
                'fecha_siembra'
            )

        # Strings
        for field in ['codigo', 'especie_variedad', 'observaciones']:
            if field in data:
                max_len = 5000 if field == 'observaciones' else 100
                validated[field] = InputValidator.validate_string(
                    data[field],
                    field,
                    max_length=max_len,
                    allow_empty=field == 'observaciones'
                )

        # Números
        for field in ['cantidad_semillas', 'cantidad_germinadas']:
            if field in data:
                validated[field] = InputValidator.validate_integer(
                    data[field],
                    field,
                    min_value=0,
                    max_value=1000000
                )

        return validated
