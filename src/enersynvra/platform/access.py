"""Role-based access: one role per user, with optional per-module overrides.

Every user has one role. The role gives a default access level for each of the
eight modules; an administrator can raise or lower a single module for a single
user. The server checks the effective level on every request, so hiding a menu
item is only a convenience, never the protection.

Levels, lowest to highest:
  none    the module is hidden and every request is refused
  view    see records and add comments
  edit    create and change records (capture leads, move deals, post journals)
  manage  edit, plus remove other people's files and other module-wide actions

Settings (users, company, sales setup) is not a module: only the Admin role has it.
"""

from __future__ import annotations

from typing import Mapping

LEVELS = ("none", "view", "edit", "manage")
LEVEL_RANK = {lvl: i for i, lvl in enumerate(LEVELS)}
LEVEL_LABELS = {"none": "No access", "view": "View", "edit": "Edit", "manage": "Manage"}
LEVEL_HELP = {
    "none": "The module is hidden.",
    "view": "Can see records and add comments.",
    "edit": "Can also create and change records.",
    "manage": "Can also remove other people's files and change anything in the module.",
}

# Key, menu label. The order is the order of the business lifecycle and of the menu.
MODULES: tuple[tuple[str, str], ...] = (
    ("acquisition", "Customer acquisition"),
    ("engineering", "Survey & engineering"),
    ("commercial", "Commercial"),
    ("supply", "Procurement & supply"),
    ("projects", "Project execution"),
    ("energy", "Energy intelligence"),
    ("assets", "Asset lifecycle"),
    ("finance", "Business intelligence and finance"),
)
MODULE_LABELS = dict(MODULES)

ROLES: tuple[tuple[str, str, str], ...] = (
    ("admin", "Admin", "Full access to every module, plus Settings: users, company and sales setup."),
    ("sales", "Sales", "Captures and works leads and opportunities, prepares quotations."),
    ("projects", "Projects", "Runs surveys, design, procurement and installation."),
    ("service", "Service", "Monitors plants and handles maintenance and service visits."),
    ("finance", "Finance", "Books, ledger, billing and reports; sees sales and projects."),
    ("viewer", "Viewer", "Can see the business but change nothing, for owners and auditors."),
)
ROLE_LABELS = {k: label for k, label, _ in ROLES}

_ALL = {m: "manage" for m, _ in MODULES}
ROLE_DEFAULTS: dict[str, dict[str, str]] = {
    "admin": dict(_ALL),
    "sales": {"acquisition": "edit", "engineering": "view", "commercial": "edit", "supply": "none",
              "projects": "view", "energy": "none", "assets": "view", "finance": "none"},
    "projects": {"acquisition": "view", "engineering": "edit", "commercial": "view", "supply": "edit",
                 "projects": "edit", "energy": "view", "assets": "view", "finance": "none"},
    "service": {"acquisition": "view", "engineering": "view", "commercial": "none", "supply": "view",
                "projects": "view", "energy": "edit", "assets": "edit", "finance": "none"},
    "finance": {"acquisition": "view", "engineering": "none", "commercial": "view", "supply": "view",
                "projects": "view", "energy": "none", "assets": "view", "finance": "manage"},
    "viewer": {m: "view" for m, _ in MODULES},
}


def effective(role: str, overrides: Mapping[str, str] | None = None) -> dict[str, str]:
    """The level of each module for a user: the role's default unless overridden.
    Administrators always have every module; their access cannot be lowered."""
    levels = dict(ROLE_DEFAULTS[role])
    if role != "admin":
        for module, level in (overrides or {}).items():
            if module in levels and level in LEVEL_RANK:
                levels[module] = level
    return levels


def allows(levels: Mapping[str, str], module: str, minimum: str) -> bool:
    return LEVEL_RANK[levels.get(module, "none")] >= LEVEL_RANK[minimum]
