MANAGE_GROUPS = frozenset({"admin", "teacher"})
READ_ALL_GROUPS = frozenset({"admin", "director"})
MANAGE_SUBJECTS = frozenset({"admin"})
MANAGE_CURRICULUM = frozenset({"admin"})


def can_manage_groups(roles: tuple[str, ...]) -> bool:
    return not MANAGE_GROUPS.isdisjoint(roles)


def can_read_all_groups(roles: tuple[str, ...]) -> bool:
    return not READ_ALL_GROUPS.isdisjoint(roles)


def can_manage_subjects(roles: tuple[str, ...]) -> bool:
    return not MANAGE_SUBJECTS.isdisjoint(roles)


def can_manage_curriculum(roles: tuple[str, ...]) -> bool:
    return not MANAGE_CURRICULUM.isdisjoint(roles)
