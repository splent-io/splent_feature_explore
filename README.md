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

## What it adds to other pages

- The "Explore" link at the top of the sidebar (`layout.sidebar.top`).
- The header search box and its script (`layout.header.menu`,
  `layout.scripts`).
- The "Explore more datasets" link under the top datasets of the home page,
  in the `dataset.home.actions` slot that dataset's home section opens. The
  section names no explore page itself, so it shows no link in a product
  without this feature. The link's text has a Spanish translation in this
  feature's own catalog.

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
