#!/usr/bin/env python3
# Copyright (c) 2026 Ysard
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <http://www.gnu.org/licenses/>.
"""Generate an interactive HTML map of 16-bit configuration registers

Install external dependency: `pip install pandas`
"""

# Standard imports
import argparse
import csv
import html
import json
import re
import sys
import io
from collections import Counter
from pathlib import Path
import textwrap
from typing import Any

# Custom imports
import pandas as pd

# Local imports
from lib import DGTO

# Pretty print categories in the HTML
CATEGORY_LABELS = {
    "central_heating": "Central heating",
    "domestic_hot_water": "Domestic hot water",
    # "system": "System / general",
    "heatpump": "Circuit heatpump",
    "boiler": "Circuit boiler",
    "control": "Circuit control",
    "other": "Other / unclassified",
}


def parse_hex_address(value: Any) -> int | None:
    """Parse four-digit hexadecimal address

    .. note:: "_ffff" syntax is accepted.
    """
    if value is None:
        return None
    text = str(value).strip().replace("_", "")
    # Exactly 4 values: reject anything else
    if not re.fullmatch(r"[0-9a-fA-F]{4}", text):
        return None
    number = int(text, 16)
    return number if number <= 0xFFFF else None


def load_json_registers(path: Path) -> dict[int, int | None]:
    """Load the address-to-byte-count JSON mapping

    This file is generated with the scanning script: `ebus_register_value_scan.py`
    """
    formatted_data = json.loads(Path(path).read_text(encoding="utf-8"))
    return {int(addr, 16): v for addr, v in formatted_data.items()}


def classify_register(circuit: str, names: set) -> list[str]:
    """Classify a CSV entry using its circuit, entity name, and comment."""
    # print(names)
    text = " ".join((circuit, *names)).lower()
    categories = []

    # DHW is deliberately checked first and independently: it may be a boiler
    # entity whose name or comment identifies a domestic-hot-water parameter.
    if "dhw" in text or "domestic hot water" in text or "sanitary hot water" in text:
        categories.append("domestic_hot_water")

    heating_terms = (
        "heating", "heat_", "_heat", "thermoreg", "radiator",
        "flow temp", "water temp", "target_temp", "heat request",
    )
    if any(term in text for term in heating_terms):
        categories.append("central_heating")

    circuit = circuit.strip().lower()
    if circuit in {"boiler",}:
        categories.append("boiler")
    elif circuit in {"heatpump", "heat_pump"}:
        categories.append("heatpump")
    elif circuit in {"easy_control_bus", "sensys", "energymgr"}:
        categories.append("control")
    else:
        categories.append("other")

    return categories


def load_ebusd_csv(path: Path, delimiter: str = ",", reactivate_comments=True) -> dict[int, dict[str, Any]]:
    """Build a structure defining each register identified in the config file

    .. warning:: For multiple field entities, keep in mind that the fields
        `ID, field2, field4, field6` are likely to contain hex addresses.
        If not, the entities will not be read! `_ffff` syntax is accepted.

    :param path: CSV file path
    :key delimiter: Specific delimiter (default: ',')
    :key reactivate_comments: Reactivate commented lines (starting with #r, #w, etc.).
        Used to reach extra registers.
    """
    # Quick fix to reactivate commented lines
    csv_content = path.read_text(encoding="utf-8")
    if reactivate_comments:
        for r in ("r", "w", "b", "g"):
            csv_content = csv_content.replace(f"#{r}", r)
    # mem buffer
    csv_buffer = io.StringIO(csv_content)

    cols = [
        'type', 'circuit', 'name', 'comment', 'QQ', 'ZZ', 'PBSB', 'ID',
        'field1', 'field1_part', 'field1_type', 'field1_divider', 'field1_unit', 'field1_comment',
        'field2', 'field2_part', 'field2_type', 'field2_divider', 'field2_unit', 'field2_comment',
        'field3', 'field3_part', 'field3_type', 'field3_divider', 'field3_unit', 'field3_comment',
        'field4', 'field4_part', 'field4_type', 'field4_divider', 'field4_unit', 'field4_comment',
        'field5', 'field5_part', 'field5_type', 'field5_divider', 'field5_unit', 'field5_comment',
        'field6', 'field6_part', 'field6_type', 'field6_divider', 'field6_unit', 'field6_comment',
        'field7', 'field7_part', 'field7_type', 'field7_divider', 'field7_unit', 'field7_comment',
    ]
    # Clean a little for debugging
    cols_filter = ("type", "QQ", "ZZ", "part", "divider",)
    def cols_filter_callback(text):
        """Return True if the column name is not in `cols_filter`"""
        return not any(term in text for term in cols_filter)

    df = (
        pd.read_csv(
            csv_buffer,
            names=cols,
            usecols=cols_filter_callback,
            comment="#",
            header=None,
            delimiter=delimiter,
        )
        .dropna(how="all")  # Delete lines where ALL columns are NaN
        .reset_index(drop=True)
        # .astype("string")
    )

    # Prune commands that do not use registers (error, time related, etc.)
    df = df.loc[df["PBSB"].isin(("2000", "2001", "2010", "200f", "2020"))]

    # Debug only
    # pd.set_option('display.max_rows', 200)
    # print(df.head(100))

    # Build registers structure
    registers: dict[int, dict[str, Any]] = {}

    def add_entry(register_def):
        """Build an register entry from the given register fields

        Fields expected to define a register:
            "circuit", "name", "comment", "ID", "field1", "field1_comment", "field1_unit"
        """
        circuit, name, comment, address, field, field_comment, unit = register_def
        if circuit == "broadcast":
            return

        # Use minimal fields for the description
        description = " - ".join({item.lower() for item in (name, field) if not pd.isna(item)})
        if not description:
            description = circuit or "CSV entry"

        entry = registers.setdefault(
            address,
            {
                "descriptions": set(),
                "categories": set(),
                "circuits": set(),
                "names": set(),
                "units": set(),
                "dgto": DGTO.from_id(address),
            },
        )
        entry["descriptions"].add(description)
        if circuit:
            entry["circuits"].add(circuit)

        names = {
            item
            for item in (name, comment, field, field_comment)
            if not pd.isna(item)
        }
        entry["names"].update(names)

        if not pd.isna(unit):
            entry["units"].add(unit)

        for category in classify_register(circuit, names):
            entry["categories"].add(category)


    # Agregated queries:
    # The ID field has multiple registers that are queried once (1 per field defined after)
    id_length = df["ID"].str.len()
    df_filtered = df[((id_length > 4) & (id_length % 4 == 0))]
    # print(df_filtered.head(100))
    cols = [
        # NOTE: no more than 4 queried register at a time...
        ["circuit", "name", "comment", "field2", "field2_comment", "field2_unit",],
        ["circuit", "name", "comment", "field3", "field3_comment", "field3_unit",],
        ["circuit", "name", "comment", "field4", "field4_comment", "field4_unit",],
        ["circuit", "name", "comment", "field5", "field5_comment", "field5_unit",],
    ]

    for _, row in df_filtered.iterrows():
        # print(row)
        for addr, tpl in zip(textwrap.wrap(row["ID"], width=4), cols):
            register_def = list(row[tpl])

            # Insert the parsed hex address from the ID field in the 3rd position
            # as a legit broadcast query
            register_def.insert(3, parse_hex_address(addr))
            add_entry(register_def)
        # input("pause")


    # Extract the entities and all fields that can define them
    # ID, field2, field4, field6 are likely to contain hex addresses
    # It's a sliding window over a multiple fields definition.
    cols = [
        ["circuit", "name", "comment", "ID", "field1", "field1_comment", "field1_unit",],
        # This one is for 2000 1 register read queries: the field1 has the type IGN:1;
        # The register is fully defined in the field2 as the unit we search...
        ["circuit", "name", "comment", "ID", "field1", "field1_comment", "field2_unit",],
        ["circuit", "name", "comment", "field2", "field3", "field3_comment", "field3_unit",],
        ["circuit", "name", "comment", "field4", "field5", "field5_comment", "field5_unit",],
        ["circuit", "name", "comment", "field6", "field7", "field7_comment", "field7_unit",],
    ]

    for field in ("ID", "field2", "field4", "field6"):
        # Cast hex values into int, + handle nan values to avoid auto cast into float64
        # Int64 type allows pd.NA value for nan value. It will be tested with pd.isna()
        df[field] = df[field].apply(parse_hex_address).astype("Int64")


    for _, row in df.iterrows():
        # print(row)
        for tpl in cols:
            register_def = tuple(row[tpl])
            if pd.isna(register_def[3]):
                # Skip unknown ID / not correctly parsed
                continue

            add_entry(register_def)

    return registers


def build_html(
    json_path: Path,
    csv_path: Path,
    json_registers: dict[int, int | None],
    csv_registers: dict[int, dict[str, Any]],
) -> str:
    """Create a self-contained HTML page containing all 65,536 addresses."""
    cells = []
    counts = Counter()

    # Classify the registers & build their metadata
    for address in range(0x10000):
        byte_count = None
        if address not in json_registers:
            status = "not_scanned"
        elif address in csv_registers and json_registers[address] is None:
            status = "invalid_known"
        elif json_registers[address] is None:
            status = "invalid"
        elif address in csv_registers:
            status = "known"
            byte_count = json_registers[address]
        else:
            status = "unknown"
            byte_count = json_registers[address]

        counts[status] += 1
        csv_info = csv_registers.get(address, {})
        cells.append(
            {
                "a": f"{address:04X}",
                "s": status,
                "b": byte_count,
                "d": list(csv_info.get("descriptions", [])),
                "c": list(csv_info.get("categories", [])),
                "n": list(csv_info.get("names", [])),
                "r": list(csv_info.get("circuits", [])),
                "do": dgto.domain if (dgto := csv_info.get("dgto")) else None,
            }
        )

    data = json.dumps(
        cells, ensure_ascii=False, indent=1, separators=(",", ":")
    ).replace("</", "<\\/")
    page_title = f"Register map - {json_path.name}"

    return """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>""" + html.escape(page_title) + """</title>
<style>
  :root { font-family: system-ui, sans-serif; color: #20242a; background: #f4f6f8; }
  * { box-sizing: border-box; }
  body { margin: 0; padding: 1.2rem; }
  header, .toolbar, #map-wrap, footer { max-width: 1550px; margin-left: auto; margin-right: auto; }
  h1 { margin: 0 0 .25rem; font-size: 1.45rem; }
  .subtle { color: #5b6570; font-size: .88rem; }
  .legend { display: flex; flex-wrap: wrap; gap: .55rem 1.1rem; margin: .9rem 0; }
  .legend-item { display: inline-flex; align-items: center; gap: .4rem; font-size: .86rem; }
  .swatch { width: .9rem; height: .9rem; border: 1px solid #0002; border-radius: 2px; }
  .toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: .7rem 1rem; margin-top: 1rem; margin-bottom: .8rem; }
  input, select, button { font: inherit; padding: .48rem .6rem; border: 1px solid #bac2cb; border-radius: 6px; background: white; }
  button { cursor: pointer; }
  #selection { flex: 1 1 100%; height: 2.3rem; }
  #map-wrap { overflow: auto; padding: 8px; background: white; border: 1px solid #d9dee4; border-radius: 8px; }
  #map { display: grid; grid-template-columns: repeat(256, minmax(2px, 1fr)); gap: 1px; min-width: 650px; aspect-ratio: 1; }
  /*.cell { min-width: 0; min-height: 0; border-radius: 1px; cursor: crosshair; }*/
  .invalid { background: #df5555; }
  .unknown { background: #f2c94c; }
  .known { background: #55a96b; }
  .not_scanned { background: #d7dce2; }
  .invalid_known { background: #000000; }
  .dimmed { opacity: .13; }
  .category-match { outline: 1px solid #17212b; outline-offset: -1px; }
  .search-match { outline: 2px solid #245fca; outline-offset: -1px; z-index: 1; }
  footer { margin-top: .8rem; color: #59636e; font-size: .82rem; }
  @media (max-width: 700px) { body { padding: .65rem; } #map { min-width: 620px; } }
</style>
</head>
<body>
<header>
  <h1>16-bit register map</h1>
  <div class="subtle">""" + html.escape(json_path.name) + " · " + html.escape(csv_path.name) + """</div>
  <div class="legend">
    <span class="legend-item"><i class="swatch" style="background:#df5555"></i>Invalid (JSON null)</span>
    <span class="legend-item"><i class="swatch" style="background:#f2c94c"></i>Valid, absent from CSV</span>
    <span class="legend-item"><i class="swatch" style="background:#55a96b"></i>Referenced in CSV</span>
    <span class="legend-item"><i class="swatch" style="background:#d7dce2"></i>Missing from JSON</span>
    <span class="legend-item"><i class="swatch" style="background:#000000"></i>Invalid, but in CSV</span>
  </div>
  <div id="summary"></div>
</header>
<section class="toolbar">
  <label>Address:
    <input id="address-search" type="text" maxlength="6" placeholder="e.g. 1A2B">
  </label>
  <label>Highlight:
    <select id="category-filter"><option value="">All functions</option></select>
  </label>
  <label>DGTO domain:
    <select id="do-filter">
        <option value="">All values</option>
    </select>
  </label>
  <button id="clear" type="button">Clear filters</button>
  <div id="selection" class="subtle">Hover a square to inspect its register.</div>
</section>
<div id="map-wrap"><div id="map" aria-label="Grid of all 65,536 register addresses"></div></div>
<footer>Grid order: left to right, 0000–00FF on the first row; FF00–FFFF on the last row.
Gray means the address is absent from the JSON scan, not that it is invalid.</footer>
<script>
  const cells = """ + data + """;
  const map = document.getElementById("map");
  const selection = document.getElementById("selection");
  const categoryFilter = document.getElementById("category-filter");
  const doFilter = document.getElementById("do-filter");
  const addressSearch = document.getElementById("address-search");
  const labels = """ + str(CATEGORY_LABELS) + """;
  const totals = {invalid: 0, unknown: 0, known: 0, not_scanned: 0, invalid_known: 0};
  const categories = new Set();

  // Populate filtering menus
  for (const item of cells) {
    totals[item.s]++;
    (item.c || []).forEach(value => categories.add(value));
  }

  const doValues = new Set();
  for (const item of cells) {
    if (item.do !== null && item.do !== undefined) {
      doValues.add(item.do);
    }
  }

  // Summary text
  document.getElementById("summary").textContent =
    `${totals.known.toLocaleString()} referenced · ` +
    `${totals.unknown.toLocaleString()} unknown · ` +
    `${totals.invalid.toLocaleString()} invalid · ` +
    `${totals.not_scanned.toLocaleString()} not scanned` +
    `${totals.invalid_known.toLocaleString()} invalid but known · `;

  // Category menu
  [...categories].sort().forEach(category => {
    const option = document.createElement("option");
    option.value = category;
    option.textContent = labels[category] || category.replaceAll("_", " ");
    categoryFilter.appendChild(option);
  });

  // DGTO menu
  [...doValues].sort((a, b) => Number(a) - Number(b)).forEach(value => {
      const option = document.createElement("option");
      option.value = value;
      option.textContent = value;
      doFilter.appendChild(option);
  });

  const elements = [];
  const fragment = document.createDocumentFragment();
  const stripHtml = (html) => {
    const tmp = document.createElement("div");
    tmp.innerHTML = html;
    return tmp.textContent || "";
  };
  for (const item of cells) {
    const square = document.createElement("div");
    square.className = `cell ${item.s}`;
    const detail = [
      `<b>Address:</b> 0x${item.a}`,
      `<b>Status:</b> ${{invalid: "invalid", unknown: "valid but absent from CSV",
                  known: "referenced in CSV", not_scanned: "not present in JSON"}[item.s]}`,
      item.b === null ? (item.s === "invalid" ? "<b>Stored length:</b> invalid" : "") :
        (item.b === undefined ? "" : `<b>Stored length:</b> ${item.b} byte(s)`),
      item.d.length ? `<b>Meaning:</b> ${item.d.join("; ")}` : "<b>Meaning:</b> not known",
      item.r.length ? `<b>Circuit:</b> ${item.r.join(", ")}` : "",
      item.c.length ? `<b>Function:</b> ${item.c.map(c => labels[c] || c).join(", ")}` : ""
    ].filter(Boolean);
    square.title = stripHtml(detail.join("\\n"));
    square.addEventListener("mouseenter", () => { selection.innerHTML = detail.join(" · "); });
    fragment.appendChild(square);
    elements.push({square, item});
  }
  map.appendChild(fragment);

  function applyFilters() {
    const category = categoryFilter.value;
    const query = addressSearch.value.trim().replace(/^0x/i, "").toUpperCase();
    const doValue = doFilter.value;
    for (const {square, item} of elements) {
      const categoryMatch = !category || (item.c || []).includes(category);
      const searchMatch = !query || item.a.includes(query);
      const doMatch = !doValue || item.do == doValue;
      square.classList.toggle("dimmed", !categoryMatch || !searchMatch || !doMatch);
      square.classList.toggle("category-match", Boolean(category) && categoryMatch);
      square.classList.toggle("search-match", Boolean(query) && searchMatch);
    }
  }
  categoryFilter.addEventListener("change", applyFilters);
  addressSearch.addEventListener("input", applyFilters);
  doFilter.addEventListener("change", applyFilters);
  document.getElementById("clear").addEventListener("click", () => {
    categoryFilter.value = "";
    addressSearch.value = "";
    doFilter.value = "";
    applyFilters();
    selection.textContent = "Hover a square to inspect its register.";
  });

  // Clear filters on Escape key press
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
        document.getElementById("clear").click();
    }
  });
</script>
</body>
</html>"""


def main() -> int:
    """Entry point"""
    parser = argparse.ArgumentParser(
        description="Generate an interactive HTML map of 16-bit configuration registers."
    )
    parser.add_argument("json_file", type=Path, help="JSON address-to-byte-count mapping")
    parser.add_argument("csv_file", type=Path, help="ebusd CSV file")
    parser.add_argument("-o", "--output", type=Path, default=Path("register-map.html"))
    parser.add_argument("--csv-delimiter", default=",", help="CSV delimiter (default: ',')")
    args = parser.parse_args()

    try:
        json_registers = load_json_registers(args.json_file)
        csv_registers = load_ebusd_csv(args.csv_file, args.csv_delimiter)
        document = build_html(args.json_file, args.csv_file, json_registers, csv_registers)
        args.output.write_text(document, encoding="utf-8")
    except (OSError, csv.Error, json.JSONDecodeError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    print(f"HTML map written to: {args.output.resolve()}")
    print(f"JSON addresses: {len(json_registers):,} / 65,536")
    print(f"Active CSV register IDs: {len(csv_registers):,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
