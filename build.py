#!/usr/bin/env python3
"""Check every folder in results/ and write the site to _site/.

    python3 build.py

Needs Python 3.11 or later and nothing else. README.md describes the files.
"""

import hashlib
import json
import re
import shutil
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SITE = ROOT / "_site"

# report.html is the same page for every result, apart from the data in it. These are the sha256
# of that page without its data, for each addrbench release. Any other HTML is refused, so a
# result can't bring its own scripts to this site. Add a line when a release changes the page.
PAGES = {
    "05d1de9b1a0a606a": "0.1.0, not released yet",
}
SCHEMA = 4  # of report.json

# `addrbench sample all`: this many addresses from each source, with seed 1 and no filters.
STANDARD = {"atp", "fsq", "lei", "openalex", "uspto", "uls", "ppp"}
STANDARD_SIZE = 50_000

# The way back from a report, added to each one as the site is built. It stays above the report's
# own header, which is moved down to make room, as is the place its section links scroll to.
BAR = """<style>
#back{{position:sticky;top:0;z-index:21;background:#161b22;border-bottom:1px solid #2b323c;font-size:13px;line-height:34px;color:#a5afbc}}
#back div{{display:flex;justify-content:space-between;gap:16px;height:34px;white-space:nowrap}}
#back a{{color:#eef1f5;text-decoration:none}}#back a:hover{{text-decoration:underline}}
.top{{top:35px!important}}html{{scroll-padding-top:103px!important}}
@media(max-width:760px){{html{{scroll-padding-top:95px!important}}}}
</style>
<div id="back"><div class="wrap"><a href="../../">← addrbench results</a><span>Submitted by <a href="https://github.com/{by}">{by}</a></span></div></div>
"""

DATA = re.compile(r'(<script type="application/json" id="report">)(.*?)(</script>)', re.S)


class Refused(Exception):
    """Why a result can't be published, for the person submitting it."""


def need(ok, why):
    if not ok:
        raise Refused(why)


def read_toml(path):
    about = tomllib.loads(path.read_text("utf-8"))
    need(about.keys() <= {"note", "by", "link"}, "result.toml: the fields are note, by and link")
    note, by, link = about.get("note"), about.get("by"), about.get("link")
    need(isinstance(note, str) and 0 < len(note.strip()) <= 140 and "\n" not in note.strip(),
         "result.toml: note must be one sentence, at most 140 characters")
    need(isinstance(by, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}", by),
         "result.toml: by must be a GitHub username")
    need(link is None or isinstance(link, str) and re.fullmatch(r"https://[^\s\"<>]+", link),
         "result.toml: link must start with https://")
    return {"by": by, "note": note.strip(), "link": link}


def plain(batch):
    """A batch without its example addresses, which the page leaves out for some sources."""
    return {k: v for k, v in batch.items() if k != "examples"}


def page_counts(report):
    """country_counts as report.html holds them: batches and systems by their place in the report."""
    batch = {b["id"]: i for i, b in enumerate(report["batches"])}
    system = {s["name"]: i for i, s in enumerate(report["systems"])}
    fields = ("country", "counted", "answered", "house_level", "with_reference", "answered_with_reference",
              "within_100m", "within_1km", "within_10km", "wrong_country")
    return [[batch[c["batch"]], system[c["system"]], *(c[f] for f in fields)] for c in report["country_counts"]]


def read_page(path, report):
    """report.html, checked against report.json, without links to files that aren't here."""
    html = path.read_text("utf-8")
    need(len(DATA.findall(html)) == 1, "report.html was not written by addrbench")
    shell = hashlib.sha256(DATA.sub(r"\1\3", html).encode()).hexdigest()[:16]
    need(shell in PAGES, f"report.html was not written by a released version of addrbench, or was edited (page {shell})")
    data = json.loads(DATA.search(html)[2])
    need(all(data[k] == report[k] for k in ("run", "systems", "accuracy"))
         and [plain(b) for b in data["batches"]] == [plain(b) for b in report["batches"]]
         and data["counts"] == page_counts(report),
         "report.html and report.json don't have the same figures")
    for f in data["miss_files"]:
        f["file"] = None
    block = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return DATA.sub(lambda m: m[1] + block + m[3], html)


def geocoder(report, system):
    """One geocoder's counts, over every source and country in the report."""
    rows = [c for c in report["country_counts"] if c["system"] == system["name"]]
    total = lambda field: sum(c[field] for c in rows)
    return {
        "name": system["name"],
        "adapter": system["adapter"],
        "version": system["version"],
        "scored": total("counted"),
        "answered": total("answered"),
        "house": total("house_level"),
        "located": total("with_reference"),
        "located_answered": total("answered_with_reference"),
        "within_100m": total("within_100m"),
        "within_1km": total("within_1km"),
    }


def is_standard(report, geocoders):
    batches = report["batches"]
    return (
        sorted(b["corpus"] for b in batches) == sorted(STANDARD)
        and all(b["size"] == STANDARD_SIZE and b["seed"] == 1 and not b["countries"] for b in batches)
        # a part run, or a geocoder that covers a few countries, isn't comparable with the rest
        and all(g["scored"] >= 0.99 * sum(b["rows"] for b in batches) for g in geocoders)
    )


def read_result(folder):
    need(re.fullmatch(r"[a-z0-9][a-z0-9.-]*", folder.name), "name the folder with lower-case letters, digits, dots and hyphens")
    files = {f.name for f in folder.iterdir()}
    need(files == {"result.toml", "report.json", "report.html"},
         f"a result is result.toml, report.json and report.html; this has {', '.join(sorted(files)) or 'nothing'}")
    about = read_toml(folder / "result.toml")
    report = json.loads((folder / "report.json").read_text("utf-8"))
    need(report.get("schema") == SCHEMA, f"report.json is schema {report.get('schema')}, not {SCHEMA}: make the report again with the current addrbench")
    page = read_page(folder / "report.html", report).replace("<body>\n", "<body>\n" + BAR.format(by=about["by"]), 1)
    need(BAR.format(by=about["by"]) in page, "report.html has no <body> to add the way back to")

    geocoders = [g for g in (geocoder(report, s) for s in report["systems"]) if g["scored"]]
    need(geocoders, "report.json has no scores")
    countries = sorted({c["country"] for c in report["country_counts"] if c["counted"] and c["country"]})
    return page, {
        "id": folder.name,
        "date": report["run"],
        **about,
        "addrbench": report["tool"],
        "standard": is_standard(report, geocoders),
        "addresses": max(g["scored"] for g in geocoders),
        "countries": countries if len(countries) <= 5 else [],  # empty: more than five
        "sources": [{"source": b["corpus"], "release": b["snapshot"], "size": b["rows"], "seed": b["seed"]} for b in report["batches"]],
        "geocoders": geocoders,
    }


def main():
    shutil.rmtree(SITE, ignore_errors=True)
    SITE.mkdir()
    results, refused = [], 0
    for folder in sorted(p for p in (ROOT / "results").iterdir() if p.is_dir()):
        try:
            page, entry = read_result(folder)
        except (Refused, ValueError, KeyError, TypeError) as e:
            why = e if isinstance(e, (Refused, ValueError)) else f"report.json is incomplete ({e!r})"
            print(f"{folder.name}: {why}", file=sys.stderr)
            refused += 1
            continue
        out = SITE / "results" / folder.name
        out.mkdir(parents=True)
        (out / "report.html").write_text(page, "utf-8")
        shutil.copy(folder / "report.json", out)
        results.append(entry)
    if refused:
        sys.exit(f"{refused} of {refused + len(results)} results can't be published")
    results.sort(key=lambda r: (r["date"], r["id"]), reverse=True)
    (SITE / "index.json").write_text(json.dumps({"schema": 1, "results": results}, ensure_ascii=False, indent=1) + "\n", "utf-8")
    shutil.copy(ROOT / "index.html", SITE)
    shutil.copytree(ROOT / "icons", SITE / "icons")
    print(f"{len(results)} results written to {SITE}")


if __name__ == "__main__":
    main()
