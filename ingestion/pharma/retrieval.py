"""Parameterized research queries against the permission-filtered evidence view."""

from collections import defaultdict

from psycopg import sql
from psycopg.rows import dict_row

from .normalization import date_value, key, strength_key

NEGATIVE = ("withdrawn", "suspended", "non_renewed")


def search(conn, *, dci=None, brand=None, registration=None, form=None, strength=None,
           after_id=0, limit=100):
    """Return evidence rows with exact normalized filters and stable cursor pagination."""
    normalized = (key(dci), key(brand), key(registration), key(form),
                  strength_key(strength.strip()) if strength else None)
    if not any(normalized):
        raise ValueError("Supply a DCI, brand, registration, form or strength filter")
    if type(limit) is not int or not 1 <= limit <= 500 or type(after_id) is not int or after_id < 0:
        raise ValueError("Invalid evidence page bounds")
    filters = (
        "dci_key = %s", "(brand_key = %s OR brand_alias_keys @> ARRAY[%s]::text[])",
        "registration_key = %s", "form_key = %s", "strength_key = %s",
    )
    conditions = [sql.SQL("id > %s")]
    params = [after_id]
    for index, (value, condition) in enumerate(zip(normalized, filters)):
        if value:
            conditions.append(sql.SQL(condition))
            params.extend([value, value] if index == 1 else [value])
    with conn.cursor(row_factory=dict_row) as cursor:
        return cursor.execute(
            sql.SQL("SELECT * FROM pharma.research_evidence WHERE {} ORDER BY id LIMIT %s")
            .format(sql.SQL(" AND ").join(conditions)), (*params, limit)
        ).fetchall()


def registration_evidence(conn, registration, *, adverse_only=False):
    if not key(registration):
        raise ValueError("Supply a registration number")
    with conn.cursor(row_factory=dict_row) as cursor:
        return cursor.execute("""
            SELECT * FROM pharma.research_evidence
            WHERE registration_key = %s AND registration_status IS NOT NULL
              AND (NOT %s OR registration_status = ANY(%s)
                   OR role IN ('withdrawal', 'temporary_suspension', 'non_renewal'))
            ORDER BY observation_date NULLS LAST, id
            """, (key(registration), adverse_only, list(NEGATIVE))).fetchall()


def registration_as_of(conn, registration, as_of):
    """Report the latest usable evidence within each series, per presentation candidate."""
    cutoff = date_value(as_of)
    if cutoff is None:
        raise ValueError("Supply a valid as-of date")
    groups = defaultdict(list)
    for row in registration_evidence(conn, registration):
        groups[row["issuer_id"], row["candidate_key"]].append(row)
    presentations = []
    for (issuer_id, candidate), rows in groups.items():
        by_series = defaultdict(list)
        undated = []
        for row in rows:
            observed = row["observation_date"]
            if ((observed and observed > cutoff) or (row["event_on"] and row["event_on"] > cutoff)):
                continue
            if observed is None:
                undated.append(row)
            elif row["role"] != "registration_activity":
                by_series[row["document_id"]].append(row)
        latest = []
        for series in by_series.values():
            newest = max(row["observation_date"] for row in series)
            latest.extend(row for row in series if row["observation_date"] == newest)
        evidence = [row for row in rows if (row["observation_date"] is None or row["observation_date"] <= cutoff)
                    and (row["event_on"] is None or row["event_on"] <= cutoff)]
        statuses = {row["registration_status"] for row in latest} - {"unknown"}
        if not evidence:
            continue
        if len(statuses) > 1 or any("sheet_status_conflict" in row["issues"] for row in latest):
            status = "conflicting"
        elif (candidate is None or undated or not statuses or
              any(row["registration_status"] == "unknown" for row in latest)):
            status = "unknown"
        else:
            status = next(iter(statuses))
        presentations.append({"issuer_id": issuer_id, "candidate_key": candidate,
                              "status": status, "latest_evidence": latest,
                              "undated_evidence": undated, "evidence": evidence})
    statuses = {item["status"] for item in presentations}
    overall = ("conflicting" if "conflicting" in statuses else
               next(iter(statuses)) if len(statuses) == 1 else "unknown")
    return {"registration": registration, "as_of": cutoff, "status": overall, "presentations": presentations}


def compare_editions(conn, registration, version_ids):
    """Group literal evidence by MedQuery version ID. Empty editions are explicit."""
    ids = list(version_ids)
    if not ids or len(set(ids)) != len(ids) or any(type(item) is not int or item <= 0 for item in ids):
        raise ValueError("Supply distinct positive version IDs")
    editions = {version: [] for version in ids}
    for row in registration_evidence(conn, registration):
        if row["version_id"] in editions:
            editions[row["version_id"]].append(row)
    return editions
