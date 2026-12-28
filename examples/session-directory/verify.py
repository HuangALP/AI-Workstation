"""Check the local Atlas resolver without opening a thread or returning its ID."""


def verify_entry(directory, *, alias, role, expected_id, confirmed, authorized=False):
    """confirmed() must independently return the current accepted (alias, role, id).

    Supply the reviewed desktop atlas_directory module. No automatic discovery,
    registration, permission checks on behalf of the caller, or native clicks.
    """
    if authorized is not True:
        return "pending"
    expected = (alias, role, expected_id)
    try:
        if not all(isinstance(v, str) and v.strip() for v in expected):
            return "pending"
        if not directory.UUID.fullmatch(expected_id) or confirmed() != expected:
            return "pending"

        # Start at the directory row, not the reverse lookup by expected ID.
        view = directory.response([])
        key = directory.folded(alias)
        matches = [(i, row) for i, row in enumerate(view["rows"])
                   if directory.folded(row["alias"]) == key]
        if len(matches) != 1 or not key:
            return "pending"
        index, row = matches[0]
        if (row["device"] != directory.LOCAL_DEVICE or row["offline"] is not False
                or row["alias"] != alias or row["role"] != role):
            return "pending"
        ticket = view["actions"].get(index)
        if not ticket:
            return "pending"

        # The desktop handler re-reads both sources when redeeming this ticket.
        if directory.response([ticket]) != {"id": expected_id.lower()}:
            return "pending"
        if confirmed() != expected:
            return "pending"
        return "resolved"
    except Exception:
        # Local adapters can fail with private paths or identifiers in the error.
        return "pending"
