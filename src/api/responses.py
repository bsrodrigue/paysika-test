from src.domain.exceptions import DomainError


def success(data: dict, http_status: int = 200):
    return {"success": True, "data": data}, http_status


def error(code: str, message: str, http_status: int):
    return {
        "success": False,
        "error": {
            "code": code,
            "message": message,
            "http_status": http_status,
        }
    }, http_status


def from_domain_error(exc: DomainError):
    return error(code=exc.code, message=exc.message, http_status=exc.http_status)


def validation_error(message: str):
    return error(code="VALIDATION_ERROR", message=message, http_status=400)


def internal_error(message: str = "An unexpected error occurred"):
    return error(code="INTERNAL_ERROR", message=message, http_status=500)
