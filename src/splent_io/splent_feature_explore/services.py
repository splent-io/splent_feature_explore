"""uvlhub's search index, on the product's Elasticsearch (splent_feature_elasticsearch).

One index for datasets and their UVL files, with uvlhub's analyzers and
mapping, filled from the database and searched by /explore, the header
search box and /api/v1/search. The generic feature owns the connection and
the per-product index prefix; this one owns what goes in and how it is
queried.
"""

import logging
from datetime import datetime

from splent_framework.rich_text import sanitize_html

from splent_io.splent_feature_dataset.access import DatasetAccessPolicy
from splent_io.splent_feature_dataset.models import public_authors
from splent_io.splent_feature_elasticsearch.services import ElasticsearchService

logger = logging.getLogger(__name__)

# Logical name; the elasticsearch feature prefixes it with the product's.
INDEX = "search_index"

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
            "type": {"type": "keyword"},
            "title": {"type": "text", "analyzer": "custom_text_analyzer"},
            "filename": {"type": "text", "analyzer": "custom_filename_analyzer"},
            "created_at": {"type": "date"},
            "doi": {"type": "keyword"},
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
            "feature_model_id": {"type": "integer"},
            "dataset_title": {"type": "text", "analyzer": "custom_text_analyzer"},
            "number_of_features": {"type": "integer"},
            "number_of_models": {"type": "integer"},
            "total_size_in_bytes": {"type": "long"},
            "files_count": {"type": "integer"},
            "authors_is_anonymous": {"type": "boolean"},
            "likes": {"type": "integer"},
            "dislikes": {"type": "integer"},
            "net_likes": {"type": "integer"},
        }
    },
}


class UvlhubSearchService:
    """Owns no relational entity: the index is derived from the database."""

    def __init__(self, engine: ElasticsearchService | None = None):
        self.engine = engine or ElasticsearchService()

    def create_index_if_not_exists(self) -> bool:
        """Create the index with uvlhub's analyzers and mapping. Idempotent.

        The elasticsearch feature's ensure_index takes mappings only, and the
        analyzers need settings, so the index is created with its client,
        inside its error translation.
        """
        client = self.engine._client()
        name = self.engine.index_name(INDEX)
        with self.engine._translated_errors():
            if client.indices.exists(index=name):
                return False
            client.indices.create(index=name, **INDEX_BODY)
            logger.info("Index '%s' created.", name)
            return True

    def reset_index(self) -> None:
        self.engine.delete_index(INDEX)
        self.create_index_if_not_exists()

    def delete_document(self, doc_id: str) -> None:
        self.engine.delete_document(INDEX, doc_id)

    def delete_by_dataset_id(self, dataset_id: int) -> None:
        client = self.engine._client()
        with self.engine._translated_errors():
            client.delete_by_query(
                index=self.engine.index_name(INDEX),
                body={"query": {"term": {"dataset_id": dataset_id}}},
                conflicts="proceed",
                refresh=True,
            )

    def index_dataset(self, dataset):
        from splent_io.splent_feature_factlabel.models import HubfileMetrics

        # The index answers anyone, so it holds what anyone may read
        # (dataset's access policy, DS-2): no drafts, nothing withdrawn.
        if not DatasetAccessPolicy.is_public(dataset):
            logger.info(
                "[SKIP] Dataset %s is not public. Skipping indexing.", dataset.id
            )
            return

        # The authors every public output names: none for an anonymous one.
        authors = public_authors(dataset)
        authors_text = " ".join(a.name for a in authors)
        content = (
            f"{dataset.ds_meta_data.title} "
            f"{dataset.ds_meta_data.description} "
            f"{dataset.ds_meta_data.publication_doi} "
            f"{authors_text} "
        )

        # Calcular total de features: suma de features de todos los hubfiles del dataset
        from splent_io.splent_feature_hubfile.models import Hubfile

        total_features = 0
        hubfiles = Hubfile.query.filter_by(dataset_id=dataset.id).all()
        for hubfile in hubfiles:
            hubfile_metrics = HubfileMetrics.query.filter_by(
                hubfile_id=hubfile.id
            ).first()
            if hubfile_metrics and hubfile_metrics.features:
                total_features += hubfile_metrics.features

        # like/dislike counts, aggregated over the whole version lineage.
        from splent_io.splent_feature_rating.repositories import DatasetRatingRepository

        rating_counts = DatasetRatingRepository().counts_for(dataset.version_root().id)

        doc = {
            "type": "dataset",
            "id": dataset.id,
            "dataset_id": dataset.id,
            "title": dataset.ds_meta_data.title,
            "description": dataset.ds_meta_data.description,
            "publication_doi": dataset.ds_meta_data.publication_doi,
            "dataset_doi": dataset.ds_meta_data.dataset_doi,
            "url": dataset.get_uvlhub_doi(),
            "authors": [
                {
                    "name": a.name,
                    "affiliation": getattr(a, "affiliation", None),
                    "orcid": getattr(a, "orcid", None),
                }
                for a in authors
            ],
            "authors_is_anonymous": dataset.is_anonymous(),
            "tags": (
                [t.strip() for t in dataset.ds_meta_data.tags.split(",")]
                if dataset.ds_meta_data.tags
                else []
            ),
            "publication_type": (
                dataset.ds_meta_data.publication_type.value
                if dataset.ds_meta_data.publication_type
                else None
            ),
            "publication_type_label": dataset.get_cleaned_publication_type(),
            "content": content,
            "created_at": dataset.created_at.isoformat(),
            "total_size_in_bytes": dataset.get_file_total_size(),
            "files_count": dataset.get_files_count(),
            "number_of_features": total_features,  # Suma de features de todos los hubfiles
            "number_of_models": len(hubfiles),  # Cantidad de hubfiles/modelos
            "likes": rating_counts["likes"],
            "dislikes": rating_counts["dislikes"],
            "net_likes": rating_counts["likes"] - rating_counts["dislikes"],
        }

        self.engine.index_document(INDEX, f"dataset-{dataset.id}", doc)

        logger.info(
            f"[SEARCH] Dataset {dataset.id} indexed with DOI: {dataset.ds_meta_data.dataset_doi}"
        )

    def index_hubfile(self, hubfile):
        from splent_io.splent_feature_factlabel.models import HubfileMetrics

        # uvlhub went through hubfile.feature_model; the file knows its dataset.
        dataset = hubfile.dataset

        if not DatasetAccessPolicy.is_public(dataset):
            logger.info(
                "[SKIP] Hubfile %s skipped (its dataset is not public).",
                hubfile.id,
            )
            return

        # Obtener número de features del hubfile desde HubfileMetrics
        hubfile_metrics = HubfileMetrics.query.filter_by(hubfile_id=hubfile.id).first()
        number_of_features = hubfile_metrics.features if hubfile_metrics else 0

        doc = {
            "type": "hubfile",
            "id": hubfile.id,
            "filename": hubfile.name,
            "content": hubfile.name,
            "feature_model_id": getattr(hubfile, "feature_model_id", None),
            "dataset_id": dataset.id,
            "dataset_doi": dataset.get_uvlhub_doi(),
            "dataset_title": dataset.ds_meta_data.title,
            "checksum": hubfile.checksum,
            "url": hubfile.get_url(),
            "size_in_bytes": hubfile.size,
            "size_in_human_format": hubfile.get_formatted_size(),
            "number_of_features": number_of_features,
        }

        self.engine.index_document(INDEX, f"hubfile-{hubfile.id}", doc)

        logger.info(f"[SEARCH] Hubfile {hubfile.id} indexed in dataset: {dataset.id}")

    def index_dataset_and_hubfiles(self, dataset) -> None:
        """uvlhub's IndexingService: the dataset, then each of its files."""
        self.create_index_if_not_exists()
        self.index_dataset(dataset)
        for hubfile in dataset.files():
            self.index_hubfile(hubfile)

    def reindex_all(self) -> tuple[int, int]:
        from splent_io.splent_feature_dataset.models import DataSet
        from splent_io.splent_feature_hubfile.models import Hubfile

        self.create_index_if_not_exists()
        datasets = DataSet.query.all()
        hubfiles = Hubfile.query.all()
        logger.info(
            "[REINDEX] Reindexing %s datasets and %s hubfiles...",
            len(datasets),
            len(hubfiles),
        )
        for dataset in datasets:
            self.index_dataset(dataset)
        for hubfile in hubfiles:
            self.index_hubfile(hubfile)
        self.engine.refresh_index(INDEX)
        logger.info("[REINDEX] Reindexing completed.")
        return len(datasets), len(hubfiles)

    def search(
        self,
        query: str,
        publication_type=None,
        sorting="newest",
        tags=None,
        date_from=None,
        date_to=None,
        features_min=None,
        features_max=None,
        models_min=None,
        models_max=None,
        year=None,
        only_with_authors=False,
        page=1,
        size=10,
    ):
        try:
            must_clauses = []
            filter_clauses = []

            if query:
                must_clauses.append(
                    {
                        "multi_match": {
                            "query": query,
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

            if publication_type:
                filter_clauses.append(
                    {"term": {"publication_type.keyword": publication_type}}
                )

            if tags:
                filter_clauses.append({"terms": {"tags.keyword": tags}})

            if date_from or date_to:
                filter_clauses.extend(self._date_range_filter(date_from, date_to))

            if features_min is not None or features_max is not None:
                range_filter = {}
                if features_min is not None:
                    range_filter["gte"] = features_min
                if features_max is not None:
                    range_filter["lte"] = features_max
                if range_filter:
                    filter_clauses.append(
                        {"range": {"number_of_features": range_filter}}
                    )

            if models_min is not None or models_max is not None:
                range_filter = {}
                if models_min is not None:
                    range_filter["gte"] = models_min
                if models_max is not None:
                    range_filter["lte"] = models_max
                if range_filter:
                    filter_clauses.append({"range": {"number_of_models": range_filter}})

            if year is not None:
                filter_clauses.append(
                    {
                        "range": {
                            "created_at": {
                                "gte": f"{year}-01-01T00:00:00Z",
                                "lte": f"{year}-12-31T23:59:59Z",
                            }
                        }
                    }
                )

            if only_with_authors:
                filter_clauses.append({"term": {"authors_is_anonymous": False}})

            if sorting == "most_liked":
                sort_clause = [
                    {"net_likes": {"order": "desc", "missing": "_last"}},
                    {"created_at": {"order": "desc"}},
                ]
            elif sorting == "oldest":
                sort_clause = [{"created_at": {"order": "asc"}}]
            else:  # "newest" (default)
                sort_clause = [{"created_at": {"order": "desc"}}]

            body = {
                "query": {
                    "bool": {
                        "must": must_clauses if must_clauses else [{"match_all": {}}],
                        "filter": filter_clauses,
                    }
                },
                "sort": sort_clause,
            }

            body["from"] = (page - 1) * size
            body["size"] = size
            result = self.engine.search(INDEX, body)
            hits = result["hits"]
            total = result["total"]

            logger.debug(
                "Search completed (page %s, results %s, total %s).",
                page,
                len(hits),
                total,
            )
            return [self._format_hit(hit) for hit in hits], total

        except Exception as e:
            logger.error("Search failed: %s", e)
            raise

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
        """Formats an Elasticsearch hit with human-readable dates and sizes.

        A dataset's description is stored HTML, and the explore page draws
        it as markup, so it leaves here cleaned by the framework's
        sanitize_html, the rich_text filter's allowlist. It is cleaned as it
        is served rather than as it is indexed, so an index built before the
        description was cleaned on saving answers with clean bodies too.
        """
        source = hit["_source"]

        if source.get("description"):
            source["description"] = str(sanitize_html(source["description"]))

        if "created_at" in source:
            try:
                source["created_at"] = datetime.fromisoformat(
                    source["created_at"]
                ).strftime("%d %b %Y, %H:%M")
            except Exception:
                pass

        if "total_size_in_bytes" in source:
            source["total_size_in_human_format"] = (
                UvlhubSearchService._human_readable_size(source["total_size_in_bytes"])
            )

        return source

    @staticmethod
    def _human_readable_size(size_bytes):
        if size_bytes is None:
            return ""
        if size_bytes == 0:
            return "0 B"
        size_name = ("B", "KB", "MB", "GB", "TB")
        i = int(min(len(size_name) - 1, max(0, (size_bytes.bit_length() - 1) // 10)))
        p = 1 << (i * 10)
        s = round(size_bytes / p, 2)
        return f"{s} {size_name[i]}"
