# splent_feature_explore

The `explore` feature of a [SPLENT](https://splent.io) product line.

A SPLENT feature is a Python package that a product composes with others:
its models, routes, services, templates and hooks are registered when the
product starts. What this feature provides and requires is listed in the
`[tool.splent.contract]` section of `pyproject.toml`, which
`splent feature:contract --write` keeps in sync with the source.

## Use it in a product

```bash
splent feature:add splent_feature_explore
```

## Menus

explore registers one entry in the framework's menu registry.

| Key | Section | Order | Icon | Opens | Shown to |
|-----|---------|-------|------|-------|----------|
| `explore` | `site` | 10 | `search` | `/explore` | Everyone |

A product hides or reorders it by key in its `[tool.splent.layout.menu]`.
The shell draws it; explore adds no sidebar hook of its own.

## What it adds to other pages

- Its stylesheet, for the header search and the explore page
  (`layout.head.css`).
- The header search box and its script (`layout.header.menu`,
  `layout.scripts`). The box is a Bootstrap dropdown: it lists the
  datasets and files `/search` finds as the reader types, and the arrow
  keys go from the box to the results and back. Its icons are feather's,
  which the application shell brings.
- The "Explore more datasets" link under the top datasets of the home page,
  in the `dataset.home.actions` slot that dataset's home section opens. The
  section names no explore page itself, so it shows no link in a product
  without this feature. The link's text has a Spanish translation in this
  feature's own catalog.

The explore page extends `shell('app')`, so a product that points the
application shell at another layout (`SPLENT_SHELL_APP`) moves it with it.
The ORCID iD icon of its results ships with the feature, in
`assets/vendor/orcid`.

## What the index holds

The search answers anyone, so it holds what anyone may read: the datasets
dataset's access policy calls public, and their files. A draft is not
indexed, and a withdrawn dataset leaves the index with its files when
dataset sends `dataset-withdrawn`. The authors of a document are the ones
`DataSet.public_authors()` names, none for an anonymous dataset.

## What the page narrows by

Besides the publication type, the tags, the dates and the authors, the
explore page and `/api/v1/search` narrow by facets: whole numbers the index
keeps on the documents, which the features that know the files register
(`facets.py`), so explore names none of them. In uvlhub uvl registers the
number of UVL models of a dataset (`models`) and the feature model of each
file, and factlabel the number of features (`features`); a hub of another
kind registers its own, or none, and its page shows no such range.

```python
from splent_io.splent_feature_explore.facets import register_facet

register_facet(
    "models", "Number of models", field="number_of_models",
    dataset_value=lambda dataset: ..., order=20,
)
```

A facet with a label is a range of the page, and the API takes its
`<key>_min` and `<key>_max` (`features_min`, `models_max` in uvlhub, as its
clients send them). One without a label only adds its value to the hits.
The index gets the field of each facet when it is created (`index_body`),
and a hit on a file names its type as hubfile's registry does
(`type_label`, "UVL model" in uvlhub). A feature that registers a facet
asks for this release or a later one; an older explore read factlabel's
metrics itself.

## Develop

```bash
splent feature:test splent_feature_explore
splent feature:contract splent_feature_explore
```

## Release

```bash
splent feature:release splent_feature_explore --dry-run --bump patch
splent feature:release splent_feature_explore
```

The first command rehearses the release and changes nothing. The second
publishes it to the git forge and to PyPI, and a PyPI version is permanent.
