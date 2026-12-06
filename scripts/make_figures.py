"""Draw the report figures from the experiment CSV and the live schema."""
import csv
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402,F401

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
BLUE, ORANGE, INK, MUTED, GRID = "#257de0", "#f47230", "#191919", "#666666", "#e6e6e6"


def decode_chart():
    rows = list(csv.DictReader((ROOT / "evidence" / "qr_decode_experiment.csv").open()))
    conds = ["clean", "blur", "blur+noise"]
    titles = {"clean": "Downscaled only", "blur": "+ Gaussian blur (3x3)", "blur+noise": "+ blur + noise (σ=12)"}
    fig, axes = plt.subplots(1, 3, figsize=(10.5, 3.4), sharey=True)
    for ax, c in zip(axes, conds):
        rs = [r for r in rows if r["condition"] == c]
        x = [float(r["px_per_module"]) for r in rs]
        for key, color, name in (("zbar_rate", BLUE, "ZBar"), ("opencv_rate", ORANGE, "OpenCV")):
            y = [float(r[key]) for r in rs]
            ax.plot(x, y, color=color, lw=2, marker="o", ms=6, mec="white", mew=1.5, label=name)
        ax.set_title(titles[c], fontsize=10, color=INK, loc="left")
        ax.set_xscale("log"); ax.set_xticks([1.8, 2.5, 3.5, 5, 10]); ax.set_xticklabels(["1.8", "2.5", "3.5", "5", "10"])
        ax.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter()); ax.xaxis.set_minor_locator(matplotlib.ticker.NullLocator())
        ax.invert_xaxis()
        ax.set_ylim(-5, 108); ax.grid(axis="y", color=GRID, lw=0.8); ax.set_axisbelow(True)
        for s in ("top", "right"): ax.spines[s].set_visible(False)
        for s in ("left", "bottom"): ax.spines[s].set_color("#bbbbbb")
        ax.tick_params(colors=MUTED, labelsize=9)
        ax.axvline(3.5, color="#999999", lw=1, ls="--")
        ax.set_xlabel("pixels per QR module (smaller = farther / lower resolution)", fontsize=8.5, color=MUTED)
    axes[0].set_ylabel("labels decoded correctly (%)", fontsize=9, color=MUTED)
    axes[0].text(3.4, 8, "recommended\nminimum 3.5 px", fontsize=7.5, color=MUTED)
    axes[2].legend(frameon=False, fontsize=9, loc="lower left")
    fig.suptitle("Experiment E1 – decode rate of 200 generated asset labels per point (n = 3,000 decodes per decoder)",
                 fontsize=10.5, color=INK, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(DOCS / "fig_decode_experiment.png", dpi=200)


def dot(src, name):
    subprocess.run(["dot", "-Tpng", "-Gdpi=200", "-o", str(DOCS / name)], input=src.encode(), check=True)
    (DOCS / name.replace(".png", ".dot")).write_text(src)


def architecture():
    dot(r'''
digraph G {
  rankdir=TB; graph [fontname="Helvetica", fontsize=11, nodesep=0.3, ranksep=0.45, pad=0.2, newrank=true];
  node [shape=box, style="rounded,filled", fillcolor="#ffffff", color="#8a94a6", fontname="Helvetica", fontsize=10];
  edge [color="#555555", fontname="Helvetica", fontsize=8.5];

  subgraph cluster_client { label="Presentation tier (browser)"; style="rounded,filled"; fillcolor="#eef4fc"; color="#257de0";
    phone [label="Phone browser\n(Safari / Chrome)"];
    laptop [label="Lab PC browser"];
    ui [label="Jinja2 pages\nlogin · dashboard · assets\nlabels · audit · my loans"];
    scanner [label="scan.js + html5-qrcode 2.3.8\ncamera stream → decoded text"];
    phone -> scanner; laptop -> ui; laptop -> scanner;
  }

  subgraph cluster_app { label="Application tier (Flask 3.1, Python 3)"; style="rounded,filled"; fillcolor="#fff4ec"; color="#f47230";
    mw [label="before_request\nload_user → check_csrf"];
    auth [label="auth.py\nsession login · password hash\n@login_required · @role_required"];
    views [label="views.py\n/api/assets · /api/scan\n/checkout · /checkin · /history"];
    qrmod [label="qr.py\nrandom 128-bit token\n/a/<token> payload · PNG"];
    dbmod [label="db.py\nFK=ON · WAL · busy_timeout\nBEGIN IMMEDIATE · audit()"];
    mw -> auth -> views; views -> qrmod; views -> dbmod; {rank=same; qrmod; dbmod}
  }

  subgraph cluster_data { label="Data tier"; style="rounded,filled"; fillcolor="#eafaf5"; color="#00b894";
    sqlite [label="SQLite inventory.db\nusers · assets · assignments · audit_log", shape=cylinder];
  }

  scanner -> mw [label="GET /api/scan?data=…\nPOST checkout/checkin\n(X-CSRF-Token)"];
  ui -> mw [label="HTTPS (run.py --lan)\nsession cookie"];
  dbmod -> sqlite [label="SQL"];
  label = "\n"; 
}''', "fig_architecture.png")


def erd_and_dictionary():
    tmp = Path(tempfile.mkdtemp()) / "s.db"
    conn = sqlite3.connect(tmp)
    conn.executescript((ROOT / "app" / "schema.sql").read_text())
    tables = ["users", "assets", "assignments", "audit_log"]
    fks, nodes, dictionary = [], [], []
    colors = {"users": "#eef4fc", "assets": "#fff4ec", "assignments": "#eafaf5", "audit_log": "#f3f0fd"}
    for t in tables:
        cols = conn.execute(f"PRAGMA table_info({t})").fetchall()
        fk = conn.execute(f"PRAGMA foreign_key_list({t})").fetchall()
        fkcols = {r[3]: (r[2], r[4], r[6]) for r in fk}
        uniq = set()
        for idx in conn.execute(f"PRAGMA index_list({t})").fetchall():
            if idx[2] and idx[3] != "pk":
                cn = [c[2] for c in conn.execute(f"PRAGMA index_info({idx[1]})")]
                if len(cn) == 1 and idx[4] == 0:
                    uniq.update(cn)
        rows = [f'<tr><td bgcolor="#1f3a68" colspan="3"><font color="white"><b>{t}</b></font></td></tr>']
        for cid, name, typ, notnull, default, pk in cols:
            key = "PK" if pk else ("FK" if name in fkcols else ("UQ" if name in uniq else ""))
            rows.append(f'<tr><td align="left" port="{name}_w">{name}</td><td align="left"><font color="#666666">{typ}</font></td>' +
                        (f'<td port="{name}_e"><b>{key}</b></td></tr>' if key else f'<td port="{name}_e"> </td></tr>'))
            cons = []
            if pk: cons.append("PRIMARY KEY")
            if name in fkcols: cons.append(f"FK → {fkcols[name][0]}.{fkcols[name][1]} ON DELETE {fkcols[name][2]}")
            if name in uniq: cons.append("UNIQUE")
            if notnull and not pk: cons.append("NOT NULL")
            if default is not None: cons.append(f"DEFAULT {default}")
            dictionary.append((t, name, typ, ", ".join(cons)))
        nodes.append(f'{t} [label=<<table border="0" cellborder="1" cellspacing="0" cellpadding="4" bgcolor="{colors[t]}">{"".join(rows)}</table>>];')
        for col, (rt, rc, _) in fkcols.items():
            if rt == "assets":
                fks.append(f'{t}:{col}_e:e -> {rt}:{rc}_w:w [arrowhead=tee, arrowtail=crow, dir=both, label="{col}"];')
            else:
                fks.append(f'{rt}:{rc}_e:e -> {t}:{col}_w:w [arrowhead=crow, arrowtail=tee, dir=both, label="{col}"];')
    src = ('digraph ERD { rankdir=LR; graph [fontname="Helvetica", nodesep=0.5, ranksep=1.0, pad=0.2]; '
           'node [shape=plaintext, fontname="Helvetica", fontsize=10]; edge [color="#555555", fontname="Helvetica", fontsize=8, fontcolor="#666666"];\n'
           + "\n".join(nodes) + "\n{rank=same; assignments; audit_log}" + "\n" + "\n".join(fks) + "\n}")
    dot(src, "fig_erd.png")
    with (DOCS / "data_dictionary.csv").open("w", newline="") as f:
        w = csv.writer(f); w.writerow(["table", "column", "type", "constraints"]); w.writerows(dictionary)
    conn.close()


def checkout_flow():
    dot(r'''
digraph F {
  rankdir=TB; graph [fontname="Helvetica", nodesep=0.3, ranksep=0.3, pad=0.15];
  node [fontname="Helvetica", fontsize=9.5, shape=box, style="rounded,filled", fillcolor="white", color="#8a94a6"];
  edge [fontname="Helvetica", fontsize=8.5, color="#555555"];
  a [label="Camera frame decoded by html5-qrcode"];
  b [label="GET /api/scan?data=<decoded text>"];
  c [label="Logged in?", shape=diamond, fillcolor="#f7f7f7"];
  d [label="Matches …/a/<22-char token>?", shape=diamond, fillcolor="#f7f7f7"];
  e [label="Token in assets table?", shape=diamond, fillcolor="#f7f7f7"];
  f [label="Show asset, status, holder\n(actions only for admin)", fillcolor="#eafaf5"];
  g [label="POST /api/assets/<code>/checkout\n+ X-CSRF-Token, school_no, days"];
  h [label="role = admin and CSRF valid?", shape=diamond, fillcolor="#f7f7f7"];
  i [label="BEGIN IMMEDIATE\nUPDATE assets SET status='loaned'\nWHERE id=? AND status='available'"];
  j [label="1 row changed?", shape=diamond, fillcolor="#f7f7f7"];
  k [label="INSERT assignments (asset, borrower, issued_by, due)\naudit CHECKOUT · COMMIT → 201", fillcolor="#eafaf5"];
  x1 [label="401", fillcolor="#fdecec"]; x2 [label="400 + SCAN_INVALID", fillcolor="#fdecec"];
  x3 [label="404 + SCAN_INVALID", fillcolor="#fdecec"]; x4 [label="403 + ACCESS_DENIED", fillcolor="#fdecec"];
  x5 [label="ROLLBACK → 409\n+ CHECKOUT_REJECTED", fillcolor="#fdecec"];
  a->b->c; c->d [label="yes"]; c->x1 [label="no"]; d->e [label="yes"]; d->x2 [label="no"];
  e->f [label="yes"]; e->x3 [label="no"]; f->g->h; h->i [label="yes"]; h->x4 [label="no"];
  i->j; j->k [label="yes"]; j->x5 [label="no (already loaned)"];
  {rank=same; c; x1} {rank=same; d; x2} {rank=same; e; x3} {rank=same; h; x4} {rank=same; j; x5}
}''', "fig_scan_checkout_flow.png")


if __name__ == "__main__":
    decode_chart(); architecture(); erd_and_dictionary(); checkout_flow()
    print("figures written to", DOCS)
