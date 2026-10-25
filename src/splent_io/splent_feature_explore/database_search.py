"""The search without an index: the answer of /api/v1/search, asked of the
database.

A product without splent_feature_elasticsearch, or with
ELASTICSEARCH_ENABLED = false, has no index, so the explore page, /search
(the header search box) and /api/v1/search answer from here. A light hub
need not run a search node, some 700 MB, for the datasets it holds.

It finds what the index would hold: one result per lineage, at the newest
version anyone may read (D15), and the files of that version, each as
SearchService builds its document, so a result has the keys and the values
an indexed one has. A dataset is found by the words of its title, its
description, its tags and its authors (their names and affiliations, none
of an anonymous dataset's), each word in one of them; a file by its name.

The filters are the index's: the publication type, the tags, the dates, the
year and only_with_authors narrow the datasets and leave the files out, as
the index does, whose documents of files have none of those fields. The
orders are explore's own (SORTS): the newest first, the oldest first, and
the best match, here the datasets whose title holds every word first, then
the newest. The datasets come before the files, which have no date of their
own, as in the index.

The facets' ranges and the orders the features register narrow and sort by
values of the documents, which no column holds: a request that asks for
them is refused with what it asked (InvalidSearch), and the explore page
offers none of them. ``next`` is where the following page starts, an offset
here, which a ``next`` of the index is not.
"""

from datetime import datetime, time

from sqlalchemy import and_, case, exists, extract, func, or_, select

from splent_io.splent_feature_dataset.access import DatasetAccessPolicy
from splent_io.splent_feature_dataset.models import (
    Author,
    DataSet,
    DatasetVisibility,
    DSMetaData,
    PublicationType,
)
from splent_io.splent_feature_explore import facets
from splent_io.splent_feature_explore.schema import InvalidSearch, encode_cursor
from splent_io.splent_feature_explore.search_source import _literal

#: The orders the database gives: explore's own.
SORTS = (facets.RELEVANCE, facets.NEWEST, "oldest")

#: The first item of a ``next`` this search gives, before its offset.
OFFSET = "offset"

NO_INDEX = "This hub searches without an index, which cannot narrow by it."


def _patterns(query: str) -> list[str]:
    """A LIKE pattern for each word of ``query``."""
    return [f"%{_literal(word)}%" for word in query.split()]


def _holds(column, pattern):
    return column.ilike(pattern, escape="\\")


def _shown():
    """The versions their lineages show: public, with no public version of
    the lineage after them (by version, then by id, as all_versions orders
    them)."""
    public = (
        select(DataSet.id, DataSet.lineage_root_id, DataSet.dataset_version)
        .where(DatasetAccessPolicy.public_clause())
        .subquery()
    )
    newer = exists().where(
        public.c.lineage_root_id == DataSet.lineage_root_id,
        or_(
            public.c.dataset_version > DataSet.dataset_version,
            and_(
                public.c.dataset_version == DataSet.dataset_version,
                public.c.id > DataSet.id,
            ),
        ),
    )
    return and_(DatasetAccessPolicy.public_clause(), ~newer)


def _named_by_its_authors(pattern):
    """An author the dataset names publicly holds the word: none of an
    anonymous dataset's (public_authors)."""
    return and_(
        DataSet.visibility != DatasetVisibility.ANONYMOUS.value,
        DSMetaData.dataset_anonymous.is_not(True),
        exists().where(
            Author.ds_meta_data_id == DSMetaData.id,
            or_(_holds(Author.name, pattern), _holds(Author.affiliation, pattern)),
        ),
    )


def _tagged(tag: str):
    """``tag`` is one of the comma separated tags, a space or none around
    the commas, as the document's tags strip them."""
    listed = func.replace(
        func.replace(func.concat(",", DSMetaData.tags, ","), ", ", ","), " ,", ","
    )
    return listed.like(f"%,{_literal(tag)},%", escape="\\")


def _by_date(request):
    """The newest first, or the oldest."""
    if request.sorting == "oldest":
        return DataSet.created_at.asc()
    return DataSet.created_at.desc()


class DatabaseSearch:
    """SearchService's answer without an index. ``service`` builds the
    documents of what it finds."""

    def __init__(self, service):
        self.service = service

    def answer(self, request) -> dict:
        from splent_io.splent_feature_explore.services import RESULT_SCHEMA_VERSION

        start = self._start(request)
        datasets, files = self._datasets(request), self._files(request)
        types = {
            "dataset": datasets.count(),
            "hubfile": files.count() if files is not None else 0,
        }
        # The datasets first, then the files, of the type asked for.
        sections = [
            (kind, query, types[kind])
            for kind, query in (("dataset", datasets), ("hubfile", files))
            if query is not None and request.type in (None, kind)
        ]
        total = sum(count for _, _, count in sections)

        found, skip = [], start
        for kind, query, count in sections:
            if len(found) == request.size:
                break
            if skip >= count:
                skip -= count
                continue
            items = query.offset(skip).limit(request.size - len(found)).all()
            found.extend((kind, item) for item in items)
            skip = 0

        end = start + len(found)
        return {
            "schema_version": RESULT_SCHEMA_VERSION,
            "results": [self._result(kind, item) for kind, item in found],
            "total": total,
            "page": request.page,
            "size": request.size,
            "facets": {"type": types},
            "next": encode_cursor([OFFSET, end]) if end < total else None,
        }

    # ── What it is asked ─────────────────────────────────────────────────

    @staticmethod
    def _start(request) -> int:
        """Where the page starts, or InvalidSearch for what the database
        cannot do: a facet's range, an order a feature registered, or a
        ``next`` of the index's."""
        refused = {}
        for key, bounds in (request.ranges or {}).items():
            for end, value in zip(("min", "max"), bounds):
                if value is not None:
                    refused[f"{key}_{end}"] = NO_INDEX
        if request.sorting not in SORTS:
            refused["sorting"] = (
                "One of: " + ", ".join(SORTS) + ", on a hub without a search index."
            )
        start = (request.page - 1) * request.size
        cursor = request.search_after
        if cursor is not None:
            if (
                len(cursor) == 2
                and cursor[0] == OFFSET
                and isinstance(cursor[1], int)
                and cursor[1] >= 0
            ):
                start = cursor[1]
            else:
                refused["search_after"] = "Not a next this search gave."
        if refused:
            raise InvalidSearch(refused)
        return start

    @staticmethod
    def _leaves_the_files_out(request) -> bool:
        """Whether a filter asks for a field the documents of files lack."""
        return bool(
            request.publication_type
            or request.tags
            or request.date_from
            or request.date_to
            or request.year is not None
            or request.only_with_authors
        )

    # ── The queries ──────────────────────────────────────────────────────

    def _datasets(self, request):
        query = DataSet.query.join(
            DSMetaData, DataSet.ds_meta_data_id == DSMetaData.id
        ).filter(_shown())
        patterns = _patterns(request.query)
        for pattern in patterns:
            query = query.filter(
                or_(
                    _holds(DSMetaData.title, pattern),
                    _holds(DSMetaData.description, pattern),
                    _holds(DSMetaData.tags, pattern),
                    _named_by_its_authors(pattern),
                )
            )
        if request.publication_type:
            query = query.filter(
                DSMetaData.publication_type == PublicationType(request.publication_type)
            )
        if request.tags:
            query = query.filter(or_(*(_tagged(tag) for tag in request.tags)))
        if request.date_from:
            query = query.filter(
                DataSet.created_at >= datetime.combine(request.date_from, time.min)
            )
        if request.date_to:
            query = query.filter(
                DataSet.created_at <= datetime.combine(request.date_to, time.max)
            )
        if request.year is not None:
            query = query.filter(extract("year", DataSet.created_at) == request.year)
        if request.only_with_authors:
            query = query.filter(
                DataSet.visibility != DatasetVisibility.ANONYMOUS.value
            )

        order = [_by_date(request), DataSet.id.asc()]
        if request.sorting == facets.RELEVANCE and patterns:
            titled = and_(*(_holds(DSMetaData.title, p) for p in patterns))
            order.insert(0, case((titled, 0), else_=1))
        return query.order_by(*order)

    def _files(self, request):
        """The files of the versions shown, by their names; None when a
        filter leaves them out."""
        if self._leaves_the_files_out(request):
            return None
        from splent_io.splent_feature_hubfile.models import Hubfile

        query = Hubfile.query.join(DataSet, Hubfile.dataset_id == DataSet.id).filter(
            _shown(), *(_holds(Hubfile.name, p) for p in _patterns(request.query))
        )
        return query.order_by(_by_date(request), Hubfile.id.asc())

    def _result(self, kind, item) -> dict:
        """``item`` as the index would answer it: its document, as a hit."""
        if kind == "dataset":
            document = self.service.dataset_document(item)
        else:
            document = self.service.hubfile_document(item)
        return self.service._format_hit({"_source": document})
