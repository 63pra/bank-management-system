"""One JSON shape for every response, so the frontend never has to guess."""

from __future__ import annotations

from flask import jsonify


def ok(data=None, status: int = 200, **extra):
    body = {"success": True}
    if data is not None:
        body["data"] = data
    body.update(extra)
    return jsonify(body), status


def created(data=None, **extra):
    return ok(data, status=201, **extra)


def paginated(rows: list, total: int, page: int, limit: int):
    return ok(rows, meta={
        "page": page,
        "limit": limit,
        "total": total,
        "pages": (total + limit - 1) // limit if limit else 0,
    })
