class ValidationError(ValueError):
    pass


class AuthorizationError(PermissionError):
    pass


class ConflictError(RuntimeError):
    pass


class WorkflowError(RuntimeError):
    pass
