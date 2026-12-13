"""Chart of accounts and fiscal periods."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date

from .errors import InvalidAccount
from .models import Account


class ChartOfAccounts:
    """Company-specific chart of accounts. Account codes are never hard-coded in the engine."""

    def __init__(self, company: str, accounts: list[Account] | None = None) -> None:
        self.company = company
        self._accounts: dict[str, Account] = {}
        for acc in accounts or []:
            self.add(acc)

    def add(self, account: Account) -> None:
        if account.code in self._accounts:
            raise ValueError(f"duplicate account {account.code}")
        self._accounts[account.code] = account

    def deactivate(self, code: str) -> None:
        self._accounts[code] = replace(self.get(code), active=False)

    def get(self, code: str) -> Account:
        try:
            return self._accounts[code]
        except KeyError:
            raise InvalidAccount(f"account {code} does not exist in {self.company}") from None

    def require_postable(self, code: str) -> Account:
        acc = self.get(code)
        if not acc.active:
            raise InvalidAccount(f"account {code} ({acc.name}) is inactive")
        return acc

    def __iter__(self):  # type: ignore[no-untyped-def]
        return iter(sorted(self._accounts.values(), key=lambda a: a.code))


@dataclass
class PeriodCalendar:
    """Monthly fiscal periods. Periods are open unless closed; closed periods refuse postings."""

    closed: set[tuple[str, int, int]] = field(default_factory=set)
    audit: list[tuple[str, str, int, int, str]] = field(default_factory=list)

    def is_open(self, company: str, on: date) -> bool:
        return (company, on.year, on.month) not in self.closed

    def close(self, company: str, year: int, month: int, by: str) -> None:
        self.closed.add((company, year, month))
        self.audit.append(("close", company, year, month, by))

    def reopen(self, company: str, year: int, month: int, by: str) -> None:
        self.closed.discard((company, year, month))
        self.audit.append(("reopen", company, year, month, by))
