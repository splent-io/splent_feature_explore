"""The hub's datasets, as a source of the framework's search registry (DC-1).

The catalog's search feature (splent_feature_search) searches whatever the
features declare searchable, keeps its own index, and asks the owner of each
hit, at request time, whether the reader may see it. This is that
declaration for the datasets: one document per lineage, its newest public
version (D15), resolved against the database every time, so a dataset
withdrawn after the last reindex never shows. A product that installs
search gets the hub's datasets in its box; one that does not loses nothing,
and explore's own index, page and API are unchanged.

``find`` answers without an index, from the database: the titles and the
tags that hold the words.
"""

from __future__ import annotations

import re

from flask_babel import lazy_gettext as _l

from splent_framework.search.search_registry import register_search_source

KEY = "datasets"
SNIPPET = 200
FIND_LIMIT = 20


def _plain(meta) -> str:
    """A description's words, without its markup or its Markdown (D21)."""
    from splent_io.splent_feature_explore.services import description_of

    return description_of(meta)[1]


def _literal(word: str) -> str:
    """``word`` for a LIKE pattern, its wildcards taken as characters."""
    return word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _shown(root_id):
    from splent_framework.db import db
    from splent_io.splent_feature_dataset.models import DataSet
    from splent_io.splent_feature_explore.services import shown_version

    root = db.session.get(DataSet, int(root_id))
    if root is None or root.dataset_origin_id is not None:
        return None
    return shown_version(root)


def _result(dataset) -> dict:
    meta = dataset.ds_meta_data
    snippet = _plain(meta)
    return {
        "title": meta.title,
        "url": dataset.get_uvlhub_doi_path(),
        "snippet": snippet[:SNIPPET] + ("…" if len(snippet) > SNIPPET else ""),
    }


def fetch():
    """Every lineage with a public version, for the search's index."""
    from splent_io.splent_feature_dataset.models import DataSet, public_authors
    from splent_io.splent_feature_explore.services import shown_version

    for root in DataSet.query.filter(DataSet.dataset_origin_id.is_(None)):
        shown = shown_version(root)
        if shown is None:
            continue
        meta = shown.ds_meta_data
        authors = " ".join(author.name for author in public_authors(shown))
        yield {
            "id": str(root.id),
            "title": meta.title,
            "body": f"{_plain(meta)} {meta.tags or ''} {authors}",
            "url": shown.get_uvlhub_doi_path(),
        }


def resolve(doc_id, user):
    """The lineage ``doc_id`` names as anyone may read it, or None: the
    index only proposes, and a lineage with no public version left is
    dropped."""
    shown = _shown(doc_id) if str(doc_id).isdigit() else None
    return _result(shown) if shown is not None else None


def find(term, user, scope=None):
    """The lineages whose shown version has the words in its title or its
    tags, without an index."""
    from sqlalchemy import and_, or_

    from splent_io.splent_feature_dataset.access import DatasetAccessPolicy
    from splent_io.splent_feature_dataset.models import DataSet, DSMetaData

    words = [_literal(word) for word in re.split(r"\s+", term or "") if word]
    if not words:
        return []
    matching = and_(
        *(
            or_(
                DSMetaData.title.ilike(f"%{word}%", escape="\\"),
                DSMetaData.tags.ilike(f"%{word}%", escape="\\"),
            )
            for word in words
        )
    )
    found, seen = [], set()
    candidates = (
        DataSet.query.join(DSMetaData, DataSet.ds_meta_data_id == DSMetaData.id)
        .filter(DatasetAccessPolicy.public_clause(), matching)
        .order_by(DataSet.created_at.desc())
        .limit(FIND_LIMIT * 4)
    )
    for dataset in candidates:
        root_id = dataset.version_root().id
        if root_id in seen:
            continue
        seen.add(root_id)
        shown = _shown(root_id)
        if shown is not None:
            found.append(_result(shown))
        if len(found) == FIND_LIMIT:
            break
    return found


def register() -> None:
    register_search_source(KEY, _l("Datasets"), fetch, resolve, find=find, order=10)
