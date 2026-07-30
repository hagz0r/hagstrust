from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Severity = Literal["error", "warning"]


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    path: str
    message: str
    severity: Severity = "error"


@dataclass(slots=True)
class ValidationResult:
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def errors(self) -> list[ValidationIssue]:
        return [issue for issue in self.issues if issue.severity == "error"]

    @property
    def warnings(self) -> list[ValidationIssue]:
        return [issue for issue in self.issues if issue.severity == "warning"]

    def add_error(self, path: str, message: str) -> None:
        self.issues.append(ValidationIssue(path=path, message=message))

    def add_warning(self, path: str, message: str) -> None:
        self.issues.append(
            ValidationIssue(path=path, message=message, severity="warning")
        )

    def merge(self, other: "ValidationResult") -> None:
        self.issues.extend(other.issues)
