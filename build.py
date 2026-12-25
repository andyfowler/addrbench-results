#!/usr/bin/env python3
"""Check every folder in results/ and write the site to _site/.

    python3 build.py

Needs Python 3.11 or later and nothing else. README.md describes the files.
"""

import hashlib
import html
import json
import re
import shutil
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SITE = ROOT / "_site"
URL = "https://andyfowler.github.io/addrbench-results/"

# report.html is the same page for every result, apart from the data in it. These are the sha256
# of that page without its data, for each addrbench release. Any other HTML is refused, so a
# result can't bring its own scripts to this site. Add a line when a release changes the page.
PAGES = {
    "05d1de9b1a0a606a": "0.1.0, not released yet",
}
SCHEMA = 4  # of report.json
HOUSE_NUMBERS = "From addrbench 0.1.2 on, an answer with a different house number doesn't count. "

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

# Both pages are drawn by JavaScript, so a reader without a browser, such as an AI agent, would get
# an empty page. This puts the figures in as plain text, which the script then takes out. It isn't
# <noscript>, because many tools that turn a page into text drop that.
TEXT = '<pre id="text">{}</pre>\n<script>document.getElementById("text").remove()</script>\n'
# addrbench's own, in a report from 0.1.2 on. It's replaced, as nobody looking at the page would see
# that a submission had changed it.
OWN_TEXT = re.compile(re.escape(TEXT).replace(re.escape("{}"), "[^<]*"))
MARKDOWN = '<link rel="alternate" type="text/markdown" href="{}">\n</head>'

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


def count(c, field):
    """A figure of country_counts. Until 0.1.2, addrbench had no house_match, and its reports show
    house_level as the house match, which includes answers with another house number."""
    return c["house_level"] if field == "house_match" and c.get(field) is None else c[field]


def page_counts(report):
    """country_counts as report.html holds them: batches and systems by their place in the report."""
    batch = {b["id"]: i for i, b in enumerate(report["batches"])}
    system = {s["name"]: i for i, s in enumerate(report["systems"])}
    fields = ("country", "counted", "answered", "house_match", "with_reference", "answered_with_reference",
              "within_100m", "within_1km", "within_10km", "wrong_country")
    return [[batch[c["batch"]], system[c["system"]], *(count(c, f) for f in fields)] for c in report["country_counts"]]


def read_page(path, report):
    """report.html, checked against report.json, without links to files that aren't here."""
    page = OWN_TEXT.sub("", path.read_text("utf-8"), count=1)
    need(len(DATA.findall(page)) == 1, "report.html was not written by addrbench")
    shell = hashlib.sha256(DATA.sub(r"\1\3", page).encode()).hexdigest()[:16]
    need(shell in PAGES, f"report.html was not written by a released version of addrbench, or was edited (page {shell})")
    data = json.loads(DATA.search(page)[2])
    need(all(data[k] == report[k] for k in ("run", "systems", "accuracy"))
         and [plain(b) for b in data["batches"]] == [plain(b) for b in report["batches"]]
         and data["counts"] == page_counts(report),
         "report.html and report.json don't have the same figures")
    for f in data["miss_files"]:
        f["file"] = None
    block = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return DATA.sub(lambda m: m[1] + block + m[3], page)


NAMES = {"atp": "alltheplaces", "fsq": "foursquare", "lei": "gleif", "uls": "fcc"}  # as in report.html
MIN = 20  # fewer addresses than this aren't scored, as in report.html


def cell(text):
    """Text from a submission, on one line and safe in a Markdown table."""
    return " ".join(str(text or "").split()).replace("|", "/")


def table(columns, rows):
    line = lambda cells: "| " + " | ".join(cells) + " |"
    return "\n".join([line(columns), line(["---"] * len(columns)), *map(line, rows)])


def share(part, whole):
    return f"{part / whole:.1%}" if whole >= MIN else "–"


def report_text(report, entry):
    """report.md: the main figures of report.html, with the same definitions."""
    counts = {}
    for c in report["country_counts"]:
        counts.setdefault((c["system"], c["batch"]), []).append(c)

    def total(field, system, batches, country=None):
        return sum(count(c, field) for b in batches for c in counts.get((system, b), []) if country in (None, c["country"]))

    names = [g["name"] for g in entry["geocoders"]]
    batches = [b for b in report["batches"] if any((n, b["id"]) in counts for n in names)]
    source = {b["id"]: NAMES.get(b["corpus"], b["corpus"]) for b in batches}
    if len(set(source.values())) < len(source):
        source = {b["id"]: b["id"] for b in batches}
    located = [b["id"] for b in batches if b["reference"] != "none"]
    shared = [b["id"] for b in batches if all((n, b["id"]) in counts for n in names)]  # like with like
    listed = lambda ids: ", ".join(source[i] for i in ids)
    names.sort(key=lambda n: -total("within_100m", n, located) if located else -total("house_match", n, shared))

    def by_country(title, about, field, of, ids):
        codes = {c["country"] for c in report["country_counts"] if c["country"]}
        size = {cc: max(total(of, n, ids, cc) for n in names) for cc in codes}
        codes = sorted((cc for cc in codes if size[cc] >= MIN), key=lambda cc: (-size[cc], cc))
        rows = [[cc, f"{size[cc]:,}", *(share(total(field, n, ids, cc), total(of, n, ids, cc)) for n in names)] for cc in codes]
        return [f"## {title}", about, table(["Country", "Addresses", *names], rows)] if len(rows) > 1 else []

    out = [
        f"# addrbench report: {', '.join(names)}",
        f"{report['run']}, addrbench {report['tool']}. Submitted by {entry['by']}: {cell(entry['note'])}" + (f" {entry['link']}" if entry["link"] else ""),
        f"This is the text version of {URL}results/{entry['id']}/report.html. Every figure, with examples of failed addresses "
        f"and the commands that were run, is in {URL}results/{entry['id']}/report.json (large). Its fields are described at "
        "https://github.com/andyfowler/addrbench/blob/main/docs/report-schema.md. All results: " + URL + "index.md",
        "## Geocoders tested",
        "\n".join(f"- **{s['name']}**: {cell(s['version']) or 'version not given'}" for n in names for s in report["systems"] if s["name"] == n),
        "## Address sources",
        table(["Source", "Contents", "Release", "Seed", "Addresses", "Has locations"],
              [[source[b["id"]], cell(b["title"]), cell(b["snapshot"]), str(b["seed"]), f"{b['rows']:,}", "yes" if b["id"] in located else "no"] for b in batches]),
    ]
    if located:
        rows = []
        for n in names:
            t = lambda field: total(field, n, located)
            known, found = t("with_reference"), t("answered_with_reference")
            rows.append([n, *(share(x, known) for x in (t("within_100m"), t("within_1km"), found - t("within_10km"), known - found)),
                         share(t("wrong_country"), t("counted"))])
        out += ["## Checked against the source's location",
                f"Shares of all addresses that have a location, answered or not. Sources: {listed(located)}.",
                table(["Geocoder", "Within 100 m", "Within 1 km", "Over 10 km off", "No answer", "Wrong country"], rows)]
        if len(located) > 1:
            out += ["Within 100 m, by source:", table(["Geocoder", *(source[i] for i in located)],
                    [[n, *(share(total("within_100m", n, [i]), total("with_reference", n, [i])) for i in located)] for n in names])]
    if shared:
        rows = []
        for n in names:
            size, found, house = (total(f, n, shared) for f in ("counted", "answered", "house_match"))
            rows.append([n, share(house, size), share(found - house, size), share(size - found, size)])
        out += ["## Match the geocoder reports",
                "Shares of all addresses. House match is the geocoder's own claim to have found the house. " + HOUSE_NUMBERS +
                f"Sources: {listed(shared)}.",
                table(["Geocoder", "House match", "Broader match", "No answer"], rows)]
    if len(batches) > 1:
        out += ["House match, by source:", table(["Geocoder", *source.values()],
                [[n, *(share(total("house_match", n, [i]), total("counted", n, [i])) for i in source)] for n in names])]
    times = {t["system"]: [t["p50_ms"], t["p90_ms"], t["p99_ms"]] for t in report["latency"]}
    for a in report["accuracy"] if len(batches) == 1 else []:
        times.setdefault(a["system"], [a["latency_p50_ms"], a["latency_p90_ms"], a["latency_p99_ms"]])
    if times:
        out += ["## Response times", "Timed during the accuracy run, not a controlled test.",
                table(["Geocoder", "p50", "p90", "p99"],
                      [[n, *("–" if t is None else f"{t:,.0f} ms" for t in times[n])] for n in names if n in times])]
    if located:
        out += by_country("Within 100 m, by country", f"Sources: {listed(located)}.", "within_100m", "with_reference", located)
    out += by_country("Any answer, by country", f"The share answered at all, right or wrong. Sources: {listed(shared)}.", "answered", "counted", shared)
    return "\n\n".join(out) + "\n"


def index_text(results):
    """index.md: the list on the front page."""
    out = ["# addrbench results",
           "Geocoder benchmark results made with addrbench (https://github.com/andyfowler/addrbench). Results are published as submitted. "
           "They may be on different addresses, so compare geocoders within one report. "
           f"The same list as data: {URL}index.json",
           "Within 100 m: answers within 100 m of the source's own location, as a share of all addresses that have one. "
           "House match: answers the geocoder says are for the house, as a share of all addresses. " + HOUSE_NUMBERS.strip()]
    for r in results:
        size = "standard benchmark, " if r["standard"] else ""
        out += [f"## {r['date']}: {', '.join(g['name'] for g in r['geocoders'])}",
                f"{cell(r['note'])} Submitted by {r['by']}; {size}{r['addresses']:,} addresses. Full report as text: {URL}results/{r['id']}/report.md",
                table(["Geocoder", "Within 100 m", "House match"],
                      [[g["name"], share(g["within_100m"], g["located"]), share(g["house"], g["scored"])]
                       for g in sorted(r["geocoders"], key=lambda g: (-g["within_100m"], -g["house"]))])]
    return "\n\n".join(out) + "\n"


def add_text(page, text, href):
    """The page with its text version in it, and a link to the same as a file."""
    page = page.replace("</head>", MARKDOWN.format(href), 1)
    return page.replace("<body>\n", "<body>\n" + TEXT.format(html.escape(text, quote=False)), 1)


def geocoder(report, system):
    """One geocoder's counts, over every source and country in the report."""
    rows = [c for c in report["country_counts"] if c["system"] == system["name"]]
    total = lambda field: sum(count(c, field) for c in rows)
    return {
        "name": system["name"],
        "adapter": system["adapter"],
        "version": system["version"],
        "scored": total("counted"),
        "answered": total("answered"),
        "house": total("house_match"),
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
    entry = {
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
    text = report_text(report, entry)
    return add_text(page, text, "report.md"), text, entry


def main():
    shutil.rmtree(SITE, ignore_errors=True)
    SITE.mkdir()
    results, refused = [], 0
    for folder in sorted(p for p in (ROOT / "results").iterdir() if p.is_dir()):
        try:
            page, text, entry = read_result(folder)
        except (Refused, ValueError, KeyError, TypeError) as e:
            why = e if isinstance(e, (Refused, ValueError)) else f"report.json is incomplete ({e!r})"
            print(f"{folder.name}: {why}", file=sys.stderr)
            refused += 1
            continue
        out = SITE / "results" / folder.name
        out.mkdir(parents=True)
        (out / "report.html").write_text(page, "utf-8")
        (out / "report.md").write_text(text, "utf-8")
        shutil.copy(folder / "report.json", out)
        results.append(entry)
    if refused:
        sys.exit(f"{refused} of {refused + len(results)} results can't be published")
    results.sort(key=lambda r: (r["date"], r["id"]), reverse=True)
    (SITE / "index.json").write_text(json.dumps({"schema": 1, "results": results}, ensure_ascii=False, indent=1) + "\n", "utf-8")
    text = index_text(results)
    (SITE / "index.md").write_text(text, "utf-8")
    (SITE / "index.html").write_text(add_text((ROOT / "index.html").read_text("utf-8"), text, "index.md"), "utf-8")
    shutil.copytree(ROOT / "icons", SITE / "icons")
    print(f"{len(results)} results written to {SITE}")


if __name__ == "__main__":
    main()
