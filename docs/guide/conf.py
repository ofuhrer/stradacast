"""Documentation uses the installed package as its interface reference."""

import json
from pathlib import Path

from stradacast.config import Config

project = "StradaCast"
extensions = ["myst_parser", "sphinx.ext.autodoc"]
myst_heading_anchors = 3
root_doc = "index"
html_theme = "alabaster"
autodoc_typehints = "description"
exclude_patterns = ["_build"]


def write_schema(app, exception):
    if exception is None:
        path = Path(app.outdir) / "config.schema.json"
        path.write_text(json.dumps(Config.model_json_schema(), indent=2) + "\n")


def setup(app):
    app.connect("build-finished", write_schema)
