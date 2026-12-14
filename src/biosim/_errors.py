"""Exception types shared by modules that cannot import each other."""

from __future__ import annotations

from typing import Any, Optional


class PackageError(ValueError):
    """Raised when a package is invalid or cannot be handled."""


PackageError.__module__ = "biosim.pack"


class _SignalSpecErrorContext:
    """Where a signal or port declaration went wrong, plus why.

    ``module``, ``direction`` and ``port`` locate the declaration, ``field``
    names the offending ``SignalSpec`` field and ``signal`` names a runtime
    signal. Any of them may be unknown. ``reason`` is the bare message.
    """

    reason: str
    module: Optional[str]
    direction: Optional[str]
    port: Optional[str]
    field: Optional[str]
    signal: Optional[str]

    def __init__(
        self,
        reason: object = "",
        *,
        module: Optional[str] = None,
        direction: Optional[str] = None,
        port: Optional[str] = None,
        field: Optional[str] = None,
        signal: Optional[str] = None,
    ) -> None:
        self.reason = str(reason)
        self.module = module
        self.direction = direction
        self.port = port
        self.field = field
        self.signal = signal
        super().__init__(self.reason)

    def location(self) -> str:
        """Describe where the error is, e.g. ``Module 'm' input port 'p'``."""

        parts: list[str] = []
        if self.module:
            parts.append(f"Module '{self.module}'")
        if self.port:
            parts.append(f"{self.direction} port '{self.port}'" if self.direction else f"port '{self.port}'")
        elif self.direction:
            parts.append(f"{self.direction} ports")
        if self.signal and self.signal != self.port:
            parts.append(f"signal '{self.signal}'")
        text = " ".join(parts)
        return text[:1].upper() + text[1:]

    def __str__(self) -> str:
        message = self.reason
        location = self.location()
        if location:
            message = f"{location}: {message}"
        if self.field:
            message = f"{message} (field: {self.field})"
        return message


class SignalSpecError(_SignalSpecErrorContext, ValueError):
    """A signal spec, port declaration or signal value is invalid.

    Subclasses ``ValueError``, so existing ``except ValueError`` handlers keep
    working.
    """


class SignalSpecTypeError(_SignalSpecErrorContext, TypeError):
    """A signal spec, port declaration or signal value has the wrong type.

    Subclasses ``TypeError``, so existing ``except TypeError`` handlers keep
    working.
    """


# Public home is ``biosim.signals`` (also exported as ``biosim.SignalSpecError``).
SignalSpecError.__module__ = "biosim.signals"
SignalSpecTypeError.__module__ = "biosim.signals"


def with_port_context(
    exc: BaseException,
    *,
    module: Optional[str] = None,
    direction: Optional[str] = None,
    port: Optional[str] = None,
    field: Optional[str] = None,
) -> BaseException:
    """Return ``exc`` with module, direction and port context added.

    Raise the result without ``from``: the cause is already set.

    - ``SignalSpecError``/``SignalSpecTypeError``: fill in only the context
      that is still missing and return the same exception.
    - A plain ``ValueError``/``TypeError``: return a new ``SignalSpecError``/
      ``SignalSpecTypeError`` caused by the original.
    - Anything else, including subclasses such as ``PackageError`` and errors
      whose message already starts with ``Module '``: return ``exc`` unchanged.
    """

    if isinstance(exc, _SignalSpecErrorContext):
        context = {"module": module, "direction": direction, "port": port, "field": field}
        for name, value in context.items():
            if value is not None and getattr(exc, name) is None:
                setattr(exc, name, value)
        return exc
    if type(exc) is ValueError:
        error_cls: type[_SignalSpecErrorContext] = SignalSpecError
    elif type(exc) is TypeError:
        error_cls = SignalSpecTypeError
    else:
        return exc
    reason = str(exc)
    if reason.startswith("Module '"):
        return exc
    wrapped = error_cls(reason, module=module, direction=direction, port=port, field=field)
    wrapped.__cause__ = exc
    return wrapped  # type: ignore[return-value]



def read_declared_ports(module: Any, direction: str, *, module_name: Optional[str] = None) -> Any:
    """Call ``module.inputs()`` or ``module.outputs()``, naming the module on failure.

    A ``ValueError``/``TypeError`` raised while the module builds its
    ``SignalSpec`` declarations comes back as ``SignalSpecError``/
    ``SignalSpecTypeError`` with the module name and direction.
    """

    try:
        return module.inputs() if direction == "input" else module.outputs()
    except (TypeError, ValueError) as exc:
        raise with_port_context(exc, module=module_name, direction=direction)
