# addrbench results

Geocoder benchmark results made with [addrbench](https://github.com/andyfowler/addrbench), rendered with GitHub Pages. See addrbench to understand what this is all about.

## Submit a result

1. Run the [standard benchmark](https://github.com/andyfowler/addrbench#quick-start-the-standard-benchmark) against your geocoder, then `addrbench report`. Any other batch is welcome too. The site's Configuration column shows which is which.
2. Fork this repository and add a folder to `results/`. Name it after the geocoder and the date, such as `results/nominatim-2026-12-18/`.
3. Copy in `report.html` and `report.json` as addrbench wrote them, and add a `result.toml`.
4. Open a pull request. Your result is on the site once it's merged.

To check your folder first, run `python3 build.py`. To preview the site with your result in it, run `python3 -m http.server -d _site` and open http://localhost:8000.

Before you submit:

- Give the geocoder's version and the date of its data when you run the benchmark, with a [disclosure file](https://github.com/andyfowler/addrbench/blob/main/docs/disclosure.toml).
- `report.json` lists the commands you ran. Check it for private URLs and file paths.
- If the geocoder isn't yours, check that its terms let you publish results.

## `result.toml`

This is the only file you write yourself. Everything else on the site comes from the report.

```toml
note = "Full planet in the mediagis Docker image, with upstream defaults."
by = "your-github-username"
link = "https://example.com/how-we-built-it"
```

| Field | Contents |
| --- | --- |
| `note` | One sentence on what you tested, up to 140 characters |
| `by` | Your GitHub username |
| `link` | Optional: a write-up, your setup, or the saved answers |

## `index.json`

`build.py` writes this file for the site, and you can [use it](https://andyfowler.github.io/addrbench-results/index.json) for your own charts. It isn't kept in the repository, so submissions don't conflict. Each entry in `results` has:

| Field | Contents |
| --- | --- |
| `id`, `date` | The folder's name, and the report's date |
| `by`, `note`, `link` | From `result.toml` |
| `addrbench` | The version that made the report |
| `standard` | Whether this is the full standard benchmark: 50,000 addresses from each of the seven sources, with seed 1 and no filters |
| `addresses`, `countries` | Addresses scored, and their countries if there are five or fewer |
| `sources[]` | Each source's name, release, size and seed |
| `geocoders[]` | Each geocoder's name, adapter, version and scores |

`atp` and `uls` publish new data every week, so two standard runs may not have exactly the same addresses. Compare their `release` in `sources` to check.

## Text versions

The pages need JavaScript, so `build.py` also writes the main figures as Markdown, for AI agents and other tools that don't run a browser: [`index.md`](https://andyfowler.github.io/addrbench-results/index.md) for the list, and `report.md` beside each `report.html`. The same text is in each page's HTML, so fetching the page works too. It's made from `report.json`, so there's nothing extra to submit.

## Looking after the site

Pages are published by the workflow in `.github/workflows/site.yml`.

`build.py` only accepts a `report.html` that a released addrbench wrote, so that a submission can't add its own scripts to the site. When a release changes the report page, add it to `PAGES` in `build.py`. 


## License

[MIT](LICENSE) covers the code. The [data sources](https://github.com/andyfowler/addrbench/blob/main/docs/sources.md) behind the reports have their own terms, and the [icons](icons/README.md) belong to their projects.
