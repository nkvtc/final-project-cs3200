"""runs every query in sql/6_queries.sql and saves them with their output as a pdf

    python scripts/queries_pdf.py submission/groupXX_queries_and_output.pdf

needs the database running, edge or chrome, playwright and pygments
"""
import html
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import MySqlLexer

from db import ROOT, connect

TEAM = "Jack Dushey, Nikita Kudrin, Akin Nayyar, Noah Torres"


def read_queries():
    """splits the file up by question"""
    text = (ROOT / "sql" / "6_queries.sql").read_text(encoding="utf-8")
    out = []
    for block in re.split(r"(?m)^(?=-- q\d+\.)", text)[1:]:
        out.append((re.match(r"-- (q\d+)\.", block).group(1).upper(), block.strip()))
    return out


def run(cur, block):
    """runs one query, the stored procedure gives back more than one table"""
    sql = "\n".join(l for l in block.splitlines() if not l.startswith("--")).strip().rstrip(";")
    if sql.upper().startswith("CALL"):
        name, args = re.match(r"CALL (\w+)\((.*)\)", sql).groups()
        cur.callproc(name, [int(args)])
        return [(r.column_names, r.fetchall()) for r in cur.stored_results()]
    cur.execute(sql)
    return [(cur.column_names, cur.fetchall())]


def table(cols, rows):
    num = [all(v is None or not isinstance(v, str) and not hasattr(v, "year") for v in c) for c in zip(*rows)]
    cell = lambda v, n: f'<td class="{"n" if n else ""}">{"NULL" if v is None else html.escape(str(v))}</td>'
    head = "".join(f'<th class="{"n" if n else ""}">{html.escape(c)}</th>' for c, n in zip(cols, num))
    body = "".join("<tr>" + "".join(cell(v, n) for v, n in zip(r, num)) + "</tr>" for r in rows)
    return f'<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table><p class="rows">{len(rows)} rows</p>'


def main(out):
    conn = connect()
    cur = conn.cursor()
    fmt = HtmlFormatter(style="default", nowrap=True)
    parts = []
    for q, block in read_queries():
        results = run(cur, block)
        print(q, [len(r) for _, r in results], "rows")
        code = highlight(block, MySqlLexer(), fmt)
        parts.append(f'<section><h2>{q}</h2><pre>{code}</pre><div class="out"><h3>Output</h3>'
                     + "".join(table(c, r) for c, r in results) + "</div></section>")
    css = """@page{size:Letter;margin:.75in}body{font:10pt Arial,sans-serif;color:#111;margin:0}
      h1{font-size:17pt;margin:0 0 4pt}h2{font-size:13pt;margin:0 0 4pt;break-after:avoid}h3{font-size:10pt;margin:0 0 4pt}
      section{margin-top:20pt}pre{font:7.6pt/1.35 Consolas,monospace;background:#f6f6f4;border:1px solid #ddd;padding:7pt;
      white-space:pre-wrap;margin:0 0 8pt;break-inside:avoid;break-after:avoid}.out{break-inside:avoid}
      table{border-collapse:collapse;font-size:8pt}th,td{border:1px solid #bbb;padding:2.5pt 6pt;text-align:left}
      th{background:#e8e8e4}.n{text-align:right}.rows{color:#666;font-size:8pt;margin:3pt 0 8pt}""" + fmt.get_style_defs("pre")
    page = f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{css}</style></head><body>
      <h1>Storm Damage and Disaster Aid in U.S. Counties: Queries and Output</h1>
      <p>CS3200 final project. {TEAM}</p>
      <p>We ran these on our full <b>disaster_aid</b> database in MySQL. The comment above each query is the question it
      answers, and the table below it is the output. All dollar amounts are in 2024 dollars. Damage means property damage
      from NOAA, and aid means FEMA Public Assistance plus aid to households.</p>{"".join(parts)}</body></html>"""
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(channel="msedge")
        except Exception:
            b = p.chromium.launch(channel="chrome")
        pg = b.new_page()
        pg.set_content(page)
        pg.pdf(path=out, prefer_css_page_size=True, print_background=True, display_header_footer=True,
               header_template="<span></span>",
               footer_template='<div style="font-size:8px;width:100%;text-align:center;color:#666"><span class="pageNumber"></span></div>')
        b.close()
    print("Wrote", out)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else str(Path(ROOT) / "submission" / "groupXX_queries_and_output.pdf"))
