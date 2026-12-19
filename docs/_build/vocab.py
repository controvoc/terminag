#!/usr/bin/env python3
"""Build `vocab.json` for the in-browser Carob term checker.

Reads `variables/` and `values/` from a assembled site root (same layout as
GitHub Pages) and writes structured JSON consumed by `docs/assets/checker.js`.

Usage:
    python3 docs/_build/vocab.py <site_root>
"""
from __future__ import annotations

import csv
import io
import json
import os
import sys
import urllib.request

META_GROUPS = frozenset({"metadata", "carob-metadata"})

# Which variables are "required" (and which may not contain NA) and the
# Carob-specific metadata columns are deliberately not part of the vocabulary;
# they live in carobiner. The in-browser checker must use the same source of
# truth as `carobiner::check_terms`, so we pull them in here.
REQUIRED_VARIABLES_URL = (
	"https://raw.githubusercontent.com/carob-data/carobiner/master/"
	"inst/terms/required_variables.csv"
)
CAROB_METADATA_URL = (
	"https://raw.githubusercontent.com/carob-data/carobiner/master/"
	"inst/terms/carob-metadata.csv"
)


def _read_csv(path: str) -> tuple[list[str], list[dict[str, str]]]:
	# utf-8-sig drops a leading BOM. A BOM left on the first header (Excel)
	# makes the crop "name" column invisible and every crop looks invalid.
	with open(path, newline="", encoding="utf-8-sig") as f:
		reader = csv.DictReader(f)
		if reader.fieldnames is None:
			return [], []
		header = list(reader.fieldnames)
		rows: list[dict[str, str]] = []
		for row in reader:
			rows.append({k: (v if v is not None else "") for k, v in row.items()})
		return header, rows


def _load_variables(site: str) -> list[dict]:
	out: list[dict] = []
	var_dir = os.path.join(site, "variables")
	if os.path.isdir(var_dir):
		for fn in sorted(os.listdir(var_dir)):
			if not fn.startswith("variables_") or not fn.endswith(".csv"):
				continue
			group = fn[len("variables_"):-4]
			_, rows = _read_csv(os.path.join(var_dir, fn))
			for row in rows:
				name = (row.get("name") or "").strip()
				if not name:
					continue
				out.append({
					"name": name,
					"group": group,
					"type": (row.get("type") or "").strip(),
					"required": (row.get("required") or "").strip(),
					"vocabulary": (row.get("vocabulary") or "").strip(),
					"multiple_allowed": (row.get("multiple_allowed") or "").strip(),
					"valid_min": (row.get("valid_min") or "").strip(),
					"valid_max": (row.get("valid_max") or "").strip(),
					"NAok": (row.get("NAok") or "").strip(),
					"description": (row.get("description") or "").strip(),
					"unit": (row.get("unit") or "").strip(),
				})
	for fn in sorted(os.listdir(site)):
		if fn.startswith("variables_") and fn.endswith(".csv"):
			group = fn[len("variables_"):-4]
			_, rows = _read_csv(os.path.join(site, fn))
			for row in rows:
				name = (row.get("name") or "").strip()
				if not name or any(v["name"] == name for v in out):
					continue
				out.append({
					"name": name,
					"group": group,
					"type": (row.get("type") or "").strip(),
					"required": (row.get("required") or "").strip(),
					"vocabulary": (row.get("vocabulary") or "").strip(),
					"multiple_allowed": (row.get("multiple_allowed") or "").strip(),
					"valid_min": (row.get("valid_min") or "").strip(),
					"valid_max": (row.get("valid_max") or "").strip(),
					"NAok": (row.get("NAok") or "").strip(),
					"description": (row.get("description") or "").strip(),
					"unit": (row.get("unit") or "").strip(),
				})
	return out


def _load_values(site: str) -> dict:
	out: dict = {}
	val_dir = os.path.join(site, "values")
	paths: list[str] = []
	if os.path.isdir(val_dir):
		for fn in sorted(os.listdir(val_dir)):
			if fn.startswith("values_") and fn.endswith(".csv"):
				paths.append(os.path.join(val_dir, fn))
	for fn in sorted(os.listdir(site)):
		if fn.startswith("values_") and fn.endswith(".csv"):
			paths.append(os.path.join(site, fn))
	seen_keys: set[str] = set()
	for path in paths:
		key = os.path.basename(path)[len("values_"):-4]
		if key in seen_keys:
			continue
		seen_keys.add(key)
		_, rows = _read_csv(path)
		if not rows:
			continue
		if key == "crop":
			crops = []
			for row in rows:
				name = (row.get("name") or "").strip()
				if not name:
					continue
				mx = (row.get("max_yield") or "").strip()
				entry: dict = {"name": name}
				if mx:
					try:
						entry["max_yield"] = float(mx)
					except ValueError:
						pass
				crops.append(entry)
			out[key] = crops
		else:
			col = "name" if "name" in rows[0] else "value"
			if col not in rows[0]:
				col = next(iter(rows[0]))
			vals = sorted({
				(row.get(col) or "").strip()
				for row in rows
				if (row.get(col) or "").strip()
			})
			out[key] = vals
	return out


def _read_required_rows(text: str) -> list[dict]:
	reader = csv.DictReader(io.StringIO(text))
	if reader.fieldnames is None:
		return []
	out: list[dict] = []
	for row in reader:
		row = {(k.lstrip("\ufeff") if k else k): (v or "") for k, v in row.items()}
		name = (row.get("name") or "").strip()
		if not name:
			continue
		out.append({
			"name": name,
			"file": (row.get("file") or "").strip(),
			"required": (row.get("required") or "").strip(),
			"NAok": (row.get("NAok") or "").strip(),
		})
	return out


def _carobiner_local_paths(site: str, filename: str, env_var: str) -> list[str]:
	rel = os.path.join("inst", "terms", filename)
	env = os.environ.get(env_var)
	roots = [
		os.getcwd(),
		os.path.join(os.getcwd(), ".."),
		site,
		os.path.join(site, ".."),
		os.path.join(site, "..", ".."),
	]
	paths: list[str] = []
	if env:
		paths.append(env)
	for root in roots:
		paths.append(os.path.join(root, "carobiner", rel))
		paths.append(os.path.join(root, "..", "carobiner", rel))
	# de-duplicate while preserving order
	seen: set[str] = set()
	uniq: list[str] = []
	for p in paths:
		ap = os.path.normpath(p)
		if ap not in seen:
			seen.add(ap)
			uniq.append(ap)
	return uniq


def _load_carobiner_csv_text(site: str, filename: str, env_var: str, url: str) -> tuple[str, str]:
	for path in _carobiner_local_paths(site, filename, env_var):
		if os.path.isfile(path):
			with open(path, encoding="utf-8-sig") as f:
				text = f.read()
			if text.strip():
				return text, path
	try:
		with urllib.request.urlopen(url, timeout=30) as resp:
			text = resp.read().decode("utf-8-sig")
		if text.strip():
			return text, url
	except Exception as exc:  # noqa: BLE001 - report and fail below
		raise SystemExit(
			f"vocab: could not read {filename} locally or from {url}: {exc}"
		)
	raise SystemExit(f"vocab: {filename} was empty")


def _load_required(site: str) -> list[dict]:
	"""Load carobiner's `required_variables.csv`.

	Prefer a local carobiner checkout (env var or sibling directory); otherwise
	fetch it from the carobiner repository over HTTP.
	"""
	text, src = _load_carobiner_csv_text(
		site, "required_variables.csv", "CAROBINER_REQUIRED_VARIABLES", REQUIRED_VARIABLES_URL
	)
	rows = _read_required_rows(text)
	if not rows:
		raise SystemExit("vocab: required_variables.csv was empty")
	print(f"vocab: loaded required variables from {src}")
	return rows


def _load_carob_metadata(site: str) -> list[dict]:
	"""Load carobiner's `carob-metadata.csv` as `carob-metadata` group variables."""
	text, src = _load_carobiner_csv_text(
		site, "carob-metadata.csv", "CAROBINER_CAROB_METADATA", CAROB_METADATA_URL
	)
	reader = csv.DictReader(io.StringIO(text))
	if reader.fieldnames is None:
		raise SystemExit("vocab: carob-metadata.csv had no header")
	out: list[dict] = []
	for row in reader:
		row = {(k.lstrip("\ufeff") if k else k): (v or "") for k, v in row.items()}
		name = (row.get("name") or "").strip()
		if not name:
			continue
		out.append({
			"name": name,
			"group": "carob-metadata",
			"type": (row.get("type") or "").strip(),
			"required": (row.get("required") or "").strip(),
			"vocabulary": (row.get("vocabulary") or "").strip(),
			"multiple_allowed": (row.get("multiple_allowed") or "").strip(),
			"valid_min": (row.get("valid_min") or "").strip(),
			"valid_max": (row.get("valid_max") or "").strip(),
			"NAok": (row.get("NAok") or "").strip(),
			"description": (row.get("description") or "").strip(),
			"unit": (row.get("unit") or "").strip(),
		})
	if not out:
		raise SystemExit("vocab: carob-metadata.csv was empty")
	print(f"vocab: loaded {len(out)} carob-metadata variables from {src}")
	return out


def build_vocab(site: str) -> dict:
	variables = _load_variables(site)
	existing = {v["name"] for v in variables}
	for v in _load_carob_metadata(site):
		if v["name"] not in existing:
			variables.append(v)
			existing.add(v["name"])
	return {
		"variables": variables,
		"values": _load_values(site),
		"required": _load_required(site),
		"metaGroups": sorted(META_GROUPS),
	}


def main(argv: list[str]) -> int:
	site = argv[1] if len(argv) > 1 else "_site"
	if not os.path.isdir(site):
		print(f"vocab: site root '{site}' does not exist", file=sys.stderr)
		return 1
	vocab = build_vocab(site)
	out = os.path.join(site, "vocab.json")
	with open(out, "w", encoding="utf-8") as f:
		json.dump(vocab, f, indent=2, ensure_ascii=False)
		f.write("\n")
	print(f"vocab: wrote {len(vocab['variables'])} variables, "
	      f"{len(vocab['values'])} value lists, "
	      f"{len(vocab['required'])} required rules to {out}")
	return 0


if __name__ == "__main__":
	raise SystemExit(main(sys.argv))
