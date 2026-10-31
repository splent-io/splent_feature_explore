"""The hub's search index, on the product's Elasticsearch (splent_feature_elasticsearch).

One index for datasets and their files, with uvlhub's analyzers and
mapping, filled from the database and searched by /explore, the header
search box and /api/v1/search. The generic feature owns the connection and
the per-product index prefix; this one owns what goes in and how it is
queried. elasticsearch is optional: a product without it, or with
ELASTICSEARCH_ENABLED = false, has no index, nothing is indexed, and the
search asks the database instead (database_search.py), with the same
answer. What a dataset or a file is narrowed by besides (the number of UVL
models, of features, the votes) comes from the features that know it,
through the facet registry (facets.py), so the index holds what the
product's features know and explore names none of them.

A dataset is one document per lineage (D15): its versions collapse into
the newest one anyone may read, whose metadata and files the index holds,
and the document lists every public version. The document of a lineage is
``dataset-<id of its first version>``, so a dataset that never had a second
version keeps the document it always had; its files are those of the
version shown, so a search never lands on a file a newer version replaced.

A dataset's description is indexed as its words, what the search matches,
and as the markup the explore page draws: dataset renders it, its Markdown
or the HTML inherited from uvlhub 2.12, and cleans it (D21, ``description``
and its formats in dataset's descriptions.py).

A document holds what does not change with the address the hub is read at:
its identifier (``doi`` for a DOI and nothing else, ``pid`` and
``pid_scheme`` for any, and what the pages call it, ``identifier_label``)
and its landing's path. The absolute addresses (``url``, and the landing a
file's ``dataset_doi`` names) are built as the search answers, from the
host it is asked at (_format_hit).
"""

import logging
from datetime import datetime

from flask import current_app
from markupsafe import Markup
from splent_framework.rich_text import sanitize_html
from splent_framework.services.service_locator import get_service_class

from splent_io.splent_feature_dataset.access import DatasetAccessPolicy
from splent_io.splent_feature_dataset.models import public_authors
from splent_io.splent_feature_dataset.urls import landing_path, site_root
from splent_io.splent_feature_explore import facets
from splent_io.splent_feature_explore.database_search import SORTS, DatabaseSearch
from splent_io.splent_feature_explore.schema import (
    SearchRequest,
    encode_cursor,
)

logger = logging.getLogger(__name__)

# Logical name; the elasticsearch feature prefixes it with the product's.
INDEX = "search_index"

#: The version of what a result holds. A key that goes or changes meaning
#: raises it; a key added does not.
RESULT_SCHEMA_VERSION = 1

INDEX_BODY = {
    "settings": {
        "analysis": {
            "analyzer": {
                "custom_text_analyzer": {
                    "type": "custom",
                    "tokenizer": "standard",
                    "filter": ["lowercase", "asciifolding"],
                },
                "custom_filename_analyzer": {
                    "type": "custom",
                    "tokenizer": "custom_filename_tokenizer",
                    "filter": ["lowercase", "asciifolding"],
                },
            },
            "tokenizer": {
                "custom_filename_tokenizer": {
                    "type": "pattern",
                    "pattern": "[_\\W]+",
                }
            },
        },
        "index": {"number_of_shards": 1, "number_of_replicas": 0},
    },
    "mappings": {
        "properties": {
            # The document's own id, the last of every sort, so equal
            # results come in one order and search_after can follow it.
            "doc_key": {"type": "keyword"},
            "type": {"type": "keyword"},
            "title": {"type": "text", "analyzer": "custom_text_analyzer"},
            "filename": {"type": "text", "analyzer": "custom_filename_analyzer"},
            "created_at": {"type": "date"},
            "published_at": {"type": "date"},
            "doi": {"type": "keyword"},
            "pid": {"type": "keyword"},
            "pid_scheme": {"type": "keyword"},
            "lineage_id": {"type": "integer"},
            "version": {"type": "integer"},
            "versions_count": {"type": "integer"},
            # Every public version of the lineage, carried, never searched.
            "versions": {"type": "object", "enabled": False},
            "authors": {
                "type": "nested",
                "properties": {
                    "name": {"type": "text", "analyzer": "custom_text_analyzer"},
                    "affiliation": {"type": "text", "analyzer": "custom_text_analyzer"},
                    "orcid": {"type": "keyword"},
                },
            },
            "content": {"type": "text", "analyzer": "custom_text_analyzer"},
            "dataset_id": {"type": "integer"},
            "dataset_title": {"type": "text", "analyzer": "custom_text_analyzer"},
            "total_size_in_bytes": {"type": "long"},
            "size_bytes": {"type": "long"},
            "files_count": {"type": "integer"},
            "authors_is_anonymous": {"type": "boolean"},
        }
    },
}

#: The indices whose mapping this process brought up to date, by name.
_mapped: set[str] = set()


def search_engine():
    """The product's Elasticsearch, splent_feature_elasticsearch's service,
    or None when the product has no such feature or switches it off
    (ELASTICSEARCH_ENABLED = false). It is asked for by name, so explore
    imports without it."""
    try:
        engine = get_service_class(current_app, "ElasticsearchService")()
    except (KeyError, RuntimeError):  # not installed, or no app to ask
        return None
    return engine if engine.enabled else None


def index_body() -> dict:
    """INDEX_BODY with the fields of the registered facets."""
    properties = {**INDEX_BODY["mappings"]["properties"], **facets.mapping()}
    return {**INDEX_BODY, "mappings": {"properties": properties}}


def shown_version(dataset):
    """The version a lineage shows: its newest one anyone may read, or None
    when no version of it is public."""
    public = [v for v in dataset.all_versions() if DatasetAccessPolicy.is_public(v)]
    return public[-1] if public else None


def public_versions(dataset) -> list:
    return [v for v in dataset.all_versions() if DatasetAccessPolicy.is_public(v)]


def lineage_key(dataset) -> str:
    """The id of a lineage's document: its first version's."""
    return f"dataset-{dataset.version_root().id}"


def _iso(moment):
    return moment.isoformat() if moment else None


def _published(dataset):
    return getattr(dataset, "published_at", None) or dataset.created_at


def _landing_path(dataset) -> str | None:
    try:
        return landing_path(dataset)
    except Exception:
        return None


def description_of(meta) -> tuple[str, str]:
    """(markup, words) of a dataset's description: dataset 0.13.0 renders it
    from its format (D21); an older one stores HTML, whose words are its
    text."""
    if hasattr(meta, "description_text"):
        return str(meta.description_html), meta.description_text
    html = meta.description or ""
    return html, " ".join(Markup(html).striptags().split())


def _identity(dataset) -> dict:
    """The identifier of a published ``dataset``: its DOI under ``doi``
    when it has one, and under ``pid`` whatever its scheme, with what the
    pages call it (DOI, or ID for one of the hub's own)."""
    return {
        "doi": dataset.ds_meta_data.dataset_doi,
        "pid": dataset.get_pid(),
        "pid_scheme": "doi" if dataset.has_doi() else dataset.pid_scheme,
        "identifier_label": dataset.identifier_label(),
    }


class SearchService:
    """Owns no relational entity: the index is derived from the database.

    ``engine`` is the product's Elasticsearch (search_engine), or None for
    a product without one: then what indexes does nothing, and the search
    asks the database.
    """

    def __init__(self, engine=None):
        self.engine = engine if engine is not None else search_engine()

    def create_index_if_not_exists(self) -> bool:
        """Create the index with uvlhub's analyzers and mapping. Idempotent.

        The elasticsearch feature's ensure_index takes mappings only, and the
        analyzers need settings, so the index is created with its client,
        inside its error translation. An index that is there already gets
        the fields it lacks, once per process: those of a release that added
        some, and of a facet a feature the product installed later
        registered. A field it holds with another type stays as it is, and
        the log says so: `splent feature:explore reset` builds it again.
        """
        if self.engine is None:
            return False
        client = self.engine._client()
        name = self.engine.index_name(INDEX)
        with self.engine._translated_errors():
            if not client.indices.exists(index=name):
                client.indices.create(index=name, **index_body())
                _mapped.add(name)
                logger.info("Index '%s' created.", name)
                return True
            if name not in _mapped:
                try:
                    client.indices.put_mapping(
                        index=name, properties=index_body()["mappings"]["properties"]
                    )
                except Exception as exc:
                    logger.warning(
                        "Index '%s' keeps its mapping (%s); reset it to take "
                        "the new one.",
                        name,
                        exc,
                    )
                _mapped.add(name)
            return False

    def reset_index(self) -> None:
        if self.engine is None:
            return
        self.engine.delete_index(INDEX)
        _mapped.discard(self.engine.index_name(INDEX))
        self.create_index_if_not_exists()

    def delete_document(self, doc_id: str) -> None:
        if self.engine is None:
            return
        self.engine.delete_document(INDEX, doc_id)

    def delete_by_dataset_id(self, dataset_id: int) -> None:
        """Drop what the index holds of a dataset that is gone: its files,
        and the lineage it shows or starts."""
        if self.engine is None:
            return
        self.engine.delete_by_query(
            INDEX,
            {
                "bool": {
                    "should": [
                        {"term": {"dataset_id": dataset_id}},
                        {"term": {"lineage_id": dataset_id}},
                    ]
                }
            },
        )

    def _forget_lineage(self, dataset) -> None:
        """Drop every document of a lineage: one per version, as the index
        held them before it held lineages, and the files of every version."""
        versions = [version.id for version in dataset.all_versions()]
        self.engine.delete_by_query(
            INDEX,
            {
                "bool": {
                    "should": [
                        {"terms": {"dataset_id": versions}},
                        {"term": {"lineage_id": dataset.version_root().id}},
                    ]
                }
            },
        )

    # ── Documents ────────────────────────────────────────────────────────

    def dataset_document(self, dataset) -> dict | None:
        """The document of ``dataset``'s lineage, or None when no version of
        it may be read by anyone (dataset's access policy, DS-2: no drafts,
        nothing withdrawn)."""
        versions = public_versions(dataset)
        if not versions:
            return None
        shown = versions[-1]
        meta = shown.ds_meta_data

        # The authors every public output names: none for an anonymous one.
        authors = public_authors(shown)
        authors_text = " ".join(a.name for a in authors)
        description_html, description_text = description_of(meta)
        content = (
            f"{meta.title} {description_text} {meta.publication_doi} {authors_text} "
        )
        key = lineage_key(shown)

        return {
            "doc_key": key,
            "type": "dataset",
            "id": shown.id,
            "dataset_id": shown.id,
            "lineage_id": shown.version_root().id,
            "version": shown.dataset_version or 1,
            "versions_count": len(versions),
            "versions": [
                {
                    "id": version.id,
                    "version": version.dataset_version or 1,
                    "doi": version.ds_meta_data.dataset_doi,
                    "pid": version.get_pid(),
                    "published_at": _iso(_published(version)),
                }
                for version in versions
            ],
            "title": meta.title,
            "description": description_html,
            "publication_doi": meta.publication_doi,
            "dataset_doi": meta.dataset_doi,
            **_identity(shown),
            "concept_doi": shown.get_concept_doi(),
            "landing_path": _landing_path(shown),
            "authors": [
                {
                    "name": a.name,
                    "affiliation": getattr(a, "affiliation", None),
                    "orcid": getattr(a, "orcid", None),
                }
                for a in authors
            ],
            "authors_is_anonymous": shown.is_anonymous(),
            "tags": ([t.strip() for t in meta.tags.split(",")] if meta.tags else []),
            "publication_type": (
                meta.publication_type.value if meta.publication_type else None
            ),
            "publication_type_label": shown.get_cleaned_publication_type(),
            "content": content,
            "created_at": shown.created_at.isoformat(),
            "published_at": _iso(_published(shown)),
            "total_size_in_bytes": shown.get_file_total_size(),
            "size_bytes": shown.get_file_total_size(),
            "files_count": shown.get_files_count(),
            # What the features that know the files, and the votes, add
            # (facets.py).
            **facets.values("dataset", shown),
        }

    def hubfile_document(self, hubfile) -> dict | None:
        """The document of a file of the version its lineage shows, or None
        for any other: a file of a draft, of a dataset withdrawn, or of a
        version a newer one replaced."""
        from splent_io.splent_feature_hubfile import artifacts

        # uvlhub went through hubfile.feature_model; the file knows its dataset.
        dataset = hubfile.dataset
        shown = shown_version(dataset) if dataset is not None else None
        if shown is None or shown.id != dataset.id:
            return None

        # What kind of file it is, as the hub's registry of file types names
        # it: the badge of its hit.
        kind = artifacts.get_type(artifacts.type_of(hubfile))
        label = kind.label if kind else "file"
        key = f"hubfile-{hubfile.id}"

        return {
            "doc_key": key,
            "type": "hubfile",
            "id": hubfile.id,
            "filename": hubfile.name,
            "content": hubfile.name,
            "type_label": label[:1].upper() + label[1:],
            "dataset_id": dataset.id,
            "lineage_id": dataset.version_root().id,
            **_identity(dataset),
            "dataset_title": dataset.ds_meta_data.title,
            "checksum": hubfile.checksum,
            "url": hubfile.get_url(),
            "landing_path": _landing_path(dataset),
            "published_at": _iso(_published(dataset)),
            "size_in_bytes": hubfile.size,
            "size_bytes": hubfile.size,
            "size_in_human_format": hubfile.get_formatted_size(),
            # What the features that know the file add (facets.py).
            **facets.values("hubfile", hubfile),
        }

    def index_dataset(self, dataset):
        """Index the lineage of ``dataset``, whichever of its versions it is."""
        if self.engine is None:
            return
        doc = self.dataset_document(dataset)
        if doc is None:
            logger.info(
                "[SKIP] Dataset %s has no public version. Skipping indexing.",
                dataset.id,
            )
            return
        self.engine.index_document(INDEX, doc["doc_key"], doc)
        logger.info(
            "[SEARCH] Lineage %s indexed at version %s", doc["doc_key"], doc["id"]
        )

    def index_hubfile(self, hubfile):
        if self.engine is None:
            return
        doc = self.hubfile_document(hubfile)
        if doc is None:
            logger.info(
                "[SKIP] Hubfile %s skipped (not a file of a version shown).",
                hubfile.id,
            )
            return
        self.engine.index_document(INDEX, doc["doc_key"], doc)
        logger.info(
            "[SEARCH] Hubfile %s indexed in dataset: %s", hubfile.id, doc["dataset_id"]
        )

    def index_lineage(self, dataset) -> None:
        """Bring the lineage of ``dataset`` up to date: what the index held
        of any of its versions goes, and the version it shows now comes in,
        with its files. A version published, edited or withdrawn goes
        through here, since each can change which version the lineage
        shows."""
        if self.engine is None:
            return
        self.create_index_if_not_exists()
        self._forget_lineage(dataset)
        shown = shown_version(dataset)
        if shown is None:
            return
        self.index_dataset(shown)
        for hubfile in shown.files():
            self.index_hubfile(hubfile)

    # The name the signals and the seeder used before lineages.
    index_dataset_and_hubfiles = index_lineage

    def documents(self):
        """Every document the index should hold: each lineage with a public
        version, and the files of the version it shows."""
        from splent_io.splent_feature_dataset.models import DataSet

        for root in DataSet.query.filter(DataSet.dataset_origin_id.is_(None)):
            shown = shown_version(root)
            if shown is None:
                continue
            doc = self.dataset_document(shown)
            yield {"id": doc["doc_key"], "body": doc}
            for hubfile in shown.files():
                file_doc = self.hubfile_document(hubfile)
                if file_doc is not None:
                    yield {"id": file_doc["doc_key"], "body": file_doc}

    def reindex_all(self) -> tuple[int, int]:
        """Index every lineage and its files, in bulk. Answers how many
        lineages and how many files went in: none without an index."""
        if self.engine is None:
            return 0, 0
        self.create_index_if_not_exists()
        counted = {"dataset": 0, "hubfile": 0}

        def counting():
            for document in self.documents():
                counted[document["body"]["type"]] += 1
                yield document

        logger.info("[REINDEX] Reindexing the lineages and their files...")
        report = self.engine.bulk_index(INDEX, counting())
        if report.get("failed"):
            logger.warning(
                "[REINDEX] %s documents refused: %s",
                report["failed"],
                report.get("errors"),
            )
        self.engine.refresh_index(INDEX)
        logger.info("[REINDEX] Reindexing completed.")
        return counted["dataset"], counted["hubfile"]

    # ── Search ───────────────────────────────────────────────────────────

    def search(self, request: SearchRequest):
        """The results of ``request`` (schema.py's SearchRequest) and their
        total."""
        answer = self.answer(request)
        return answer["results"], answer["total"]

    def answer(self, request: SearchRequest) -> dict:
        """What /api/v1/search answers for ``request``: the results, their
        total, the counts of each type of document, and where the next page
        starts. Without an index the database answers, and refuses what it
        cannot do (InvalidSearch)."""
        if self.engine is None:
            return DatabaseSearch(self).answer(request)
        body = self.query_body(request)
        response = self._run(body)
        hits = response["hits"]
        logger.debug(
            "Search completed (page %s, results %s, total %s).",
            request.page,
            len(hits),
            response["total"],
        )
        nxt = None
        if len(hits) == request.size and hits and hits[-1].get("sort"):
            nxt = encode_cursor(hits[-1]["sort"])
        types = {"dataset": 0, "hubfile": 0}
        for bucket in (
            (response.get("aggregations") or {}).get("types", {}).get("buckets", [])
        ):
            types[bucket["key"]] = bucket["doc_count"]
        return {
            "schema_version": RESULT_SCHEMA_VERSION,
            "results": [self._format_hit(hit) for hit in hits],
            "total": response["total"],
            "page": request.page,
            "size": request.size,
            "facets": {"type": types},
            "next": nxt,
        }

    def index_counts(self) -> dict:
        """How many documents of each type the index holds: {"dataset": n,
        "hubfile": m}, from the counts of a search for everything."""
        from splent_io.splent_feature_explore.schema import parse_search

        return dict(self.answer(parse_search({"size": "1"}))["facets"]["type"])

    @staticmethod
    def public_dataset_count() -> int:
        """How many datasets anyone may read, which the index should hold."""
        from splent_framework.db import db
        from splent_io.splent_feature_dataset.access import DatasetAccessPolicy
        from splent_io.splent_feature_dataset.models import DataSet

        return (
            db.session.query(DataSet.id)
            .filter(DatasetAccessPolicy.public_clause())
            .count()
        )

    def ranges(self) -> list:
        """The facets the explore page narrows by: none without an index,
        whose documents are where their values are."""
        return facets.ranges() if self.engine is not None else []

    def sorts(self) -> list:
        """The orders the explore page offers: without an index, those the
        database gives (explore's own)."""
        if self.engine is not None:
            return facets.sorts()
        return [sort for sort in facets.sorts() if sort.key in SORTS]

    def query_body(self, request: SearchRequest) -> dict:
        must_clauses = []
        filter_clauses = []

        if request.query:
            must_clauses.append(
                {
                    "multi_match": {
                        "query": request.query,
                        "fields": [
                            "title^3",
                            "authors.name",
                            "authors.affiliation",
                            "filename^2",
                            "content",
                            "tags",
                        ],
                        "fuzziness": "AUTO",
                    }
                }
            )

        if request.publication_type:
            filter_clauses.append(
                {"term": {"publication_type.keyword": request.publication_type}}
            )

        if request.tags:
            filter_clauses.append({"terms": {"tags.keyword": request.tags}})

        if request.date_from or request.date_to:
            filter_clauses.extend(
                self._date_range_filter(
                    request.date_from and request.date_from.isoformat(),
                    request.date_to and request.date_to.isoformat(),
                )
            )

        # The facets asked for, by key: (lowest, highest), either None.
        for key, (low, high) in (request.ranges or {}).items():
            facet = facets.get_facet(key)
            bounds = {
                name: value
                for name, value in (("gte", low), ("lte", high))
                if value is not None
            }
            if facet is not None and bounds:
                filter_clauses.append({"range": {facet.field: bounds}})

        if request.year is not None:
            filter_clauses.append(
                {
                    "range": {
                        "created_at": {
                            "gte": f"{request.year}-01-01T00:00:00Z",
                            "lte": f"{request.year}-12-31T23:59:59Z",
                        }
                    }
                }
            )

        if request.only_with_authors:
            filter_clauses.append({"term": {"authors_is_anonymous": False}})

        body = {
            "query": {
                "bool": {
                    "must": must_clauses if must_clauses else [{"match_all": {}}],
                    "filter": filter_clauses,
                }
            },
            "sort": self._sort_clauses(request.sorting),
            "size": request.size,
            # How many of each type the other filters leave: the type a
            # reader picks narrows the results after it (post_filter), not
            # the counts.
            "aggs": {"types": {"terms": {"field": "type"}}},
        }
        if request.type:
            body["post_filter"] = {"term": {"type": request.type}}
        if request.search_after:
            body["search_after"] = request.search_after
        else:
            body["from"] = (request.page - 1) * request.size
        return body

    @staticmethod
    def _sort_clauses(sorting: str) -> list:
        """The registered order, then the newest first and the document's
        key, so equal results come in one order."""
        sort = facets.get_sort(sorting) or facets.get_sort(facets.NEWEST)
        clauses = list(sort.clauses)
        if not any(isinstance(c, dict) and "created_at" in c for c in clauses):
            clauses.append({"created_at": {"order": "desc"}})
        clauses.append({"doc_key": {"order": "asc", "unmapped_type": "keyword"}})
        return clauses

    def _run(self, body: dict) -> dict:
        """Ask the index, aggregations included, which the elasticsearch
        feature's search() leaves out of its answer. An index nothing has
        created yet answers no result, not a 404 (ignore_unavailable)."""
        client = self.engine._client()
        with self.engine._translated_errors():
            response = client.search(
                index=self.engine.index_name(INDEX),
                body=body,
                ignore_unavailable=True,
            )
        total = response["hits"]["total"]
        if isinstance(total, dict):  # ES >= 7 shape: {"value": n, "relation": "eq"}
            total = total.get("value", 0)
        return {
            "hits": list(response["hits"]["hits"]),
            "total": total,
            "aggregations": response.get("aggregations") or {},
        }

    @staticmethod
    def _date_range_filter(date_from, date_to):
        try:
            created_at = {}
            if date_from:
                created_at["gte"] = datetime.strptime(date_from, "%Y-%m-%d").strftime(
                    "%Y-%m-%dT00:00:00Z"
                )
            if date_to:
                created_at["lte"] = datetime.strptime(date_to, "%Y-%m-%d").strftime(
                    "%Y-%m-%dT23:59:59Z"
                )
            return [{"range": {"created_at": created_at}}] if created_at else []
        except ValueError as e:
            logger.warning(
                "Invalid date format received: from=%s, to=%s. Error: %s",
                date_from,
                date_to,
                e,
            )
            return []

    @staticmethod
    def _format_hit(hit):
        """Formats an Elasticsearch hit with its addresses, and human-readable
        dates and sizes.

        A dataset's ``url`` is its landing, and a file's ``dataset_doi`` the
        landing of its dataset when it has a DOI (none otherwise), both
        absolute, at the host the search is asked at: built here from the
        landing's path, never stored, so the index holds no host. A file's
        ``url`` is its page's path, as hubfile names it.

        A dataset's description is stored HTML, and the explore page draws
        it as markup, so it leaves here cleaned by the framework's
        sanitize_html, the rich_text filter's allowlist. It is cleaned as it
        is served rather than as it is indexed, so an index built before the
        description was cleaned on saving answers with clean bodies too.

        created_at keeps the human form uvlhub's clients read; published_at
        is the ISO date, and size_bytes the size in bytes (DC-3).
        """
        source = hit["_source"]
        source.pop("doc_key", None)

        landing = source.get("landing_path")
        address = f"{site_root()}{landing}" if landing else None
        if source.get("type") == "dataset":
            source["url"] = address or source.get("url")
        elif source.get("type") == "hubfile":
            source["dataset_doi"] = address if source.get("doi") else None
        # What the pages call its identifier. A document indexed before it was
        # stored names a DOI under dataset_doi (splent feature:explore reindex
        # brings it up to date).
        if source.get("type") in ("dataset", "hubfile"):
            source.setdefault(
                "identifier_label", "DOI" if source.get("dataset_doi") else "ID"
            )
        # What a dataset's identifier pill shows and copies, as dataset's
        # own pill does: a DOI as itself, copied as https://doi.org/<doi>
        # (DataCite's display guidelines); an identifier of the hub's own as
        # its landing.
        if source.get("type") == "dataset":
            doi = source.get("dataset_doi")
            source["identifier_text"] = doi or landing or source.get("url")
            source["identifier_copy"] = (
                f"https://doi.org/{doi}" if doi else source.get("url")
            )

        if source.get("description"):
            source["description"] = str(sanitize_html(source["description"]))

        if "created_at" in source:
            # In the reader's language, as the pages write dates (W13).
            from splent_framework.dates import format_datetime

            try:
                source["created_at"] = format_datetime(
                    datetime.fromisoformat(source["created_at"])
                )
            except Exception:
                pass

        if "total_size_in_bytes" in source:
            source["total_size_in_human_format"] = SearchService._human_readable_size(
                source["total_size_in_bytes"]
            )

        return source

    @staticmethod
    def _human_readable_size(size_bytes):
        """The framework's format_size, the way every page says a size."""
        from splent_framework.sizes import format_size

        return format_size(size_bytes)


#: The name of explore 0.5 and before, under which uvl's seeder asks the
#: service locator for it: it goes in the next minor.
UvlhubSearchService = SearchService
