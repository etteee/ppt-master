#!/usr/bin/env python3
"""Validate the AE deck narrative and expression contract.

Checks the three AE hard requirements:
1. every page declares a narrative role and a page job;
2. every content page has exactly one explicit core claim;
3. content pages stay visual-first and within the density thresholds.

Template mode also checks that ``design_spec.md`` contains the narrative
contract and the Narrative Spine. Project mode additionally requires
``narrative_outline.json`` so page-to-page logic is recorded, not implied.

Usage::

    python3 scripts/validate_ae_deck.py skills/ppt-master/templates/decks/AE --template
    python3 scripts/validate_ae_deck.py projects/<name> --project
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

SVG_NS = "{http://www.w3.org/2000/svg}"
VISIBLE_TAGS = {
    "text", "rect", "line", "circle", "ellipse", "path", "polygon",
    "polyline", "image", "use",
}
NARRATIVE_ROLES = {"agenda", "section", "context", "evidence", "action", "summary"}
VISUAL_KINDS = {"diagram", "chart", "table", "image", "flow", "index"}
CONTENT_ROLES = {"evidence", "action"}

DENSITY_LEVELS = {
    "dense": {
        "min_visible": 48, "max_text": 50, "max_chars": 750,
        "max_ratio": 0.80, "min_non_text": 12,
        "warn_ratio": 0.75, "warn_non_text": 15,
    },
    "anchor": {
        "min_visible": 28, "max_text": 40, "max_chars": 750,
        "max_ratio": 0.85, "min_non_text": 8,
        "warn_ratio": 0.80, "warn_non_text": 10,
    },
    "breathing": {
        "min_visible": 18, "max_text": 30, "max_chars": 750,
        "max_ratio": 0.90, "min_non_text": 6,
        "warn_ratio": 0.85, "warn_non_text": 8,
    },
}
DEFAULT_DENSITY = "dense"


def local_tag(tag: str) -> str:
    return tag.replace(SVG_NS, "") if isinstance(tag, str) else ""


def metrics(root: ET.Element) -> dict[str, int]:
    visible = text_elements = text_chars = non_text = 0
    for element in root.iter():
        tag = local_tag(element.tag)
        if tag not in VISIBLE_TAGS:
            continue
        visible += 1
        if tag == "text":
            text_elements += 1
            text_chars += len("".join(element.itertext()).strip())
        else:
            non_text += 1
    return {
        "visible": visible,
        "text_elements": text_elements,
        "text_chars": text_chars,
        "non_text": non_text,
    }


def check_svg(path: Path) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        return [f"{path.name}: XML parse error: {exc}"], warnings

    role = root.get("data-ae-narrative-role")
    job = root.get("data-ae-page-job")
    visual = root.get("data-ae-visual")
    density = root.get("data-ae-density") or (
        "breathing" if role in {"agenda", "section", "summary"} else DEFAULT_DENSITY
    )

    if role not in NARRATIVE_ROLES:
        errors.append(
            f"{path.name}: data-ae-narrative-role must be one of "
            f"{sorted(NARRATIVE_ROLES)}, got {role!r}"
        )
    if not job or not job.strip():
        errors.append(f"{path.name}: data-ae-page-job is required")
    if visual not in VISUAL_KINDS:
        errors.append(
            f"{path.name}: data-ae-visual must be one of "
            f"{sorted(VISUAL_KINDS)}, got {visual!r}"
        )
    if density not in DENSITY_LEVELS:
        errors.append(
            f"{path.name}: data-ae-density must be one of "
            f"{sorted(DENSITY_LEVELS)}, got {density!r}"
        )

    claims = [
        element for element in root.iter()
        if local_tag(element.tag) == "g"
        and element.get("data-ae-core-claim") == "true"
    ]
    title_claims = [
        element for element in root.iter()
        if local_tag(element.tag) == "g"
        and element.get("data-ae-claim-title") == "true"
    ]
    if role in CONTENT_ROLES:
        if len(claims) != 1:
            errors.append(
                f"{path.name}: content pages need exactly one "
                f"data-ae-core-claim=\"true\" group, found {len(claims)}"
            )
        if len(title_claims) != 1:
            errors.append(
                f"{path.name}: content pages need exactly one "
                f"data-ae-claim-title=\"true\" group, found {len(title_claims)}"
            )
    else:
        if claims:
            errors.append(
                f"{path.name}: {role} pages must not declare a core claim "
                f"({len(claims)} found)"
            )
        if title_claims:
            errors.append(
                f"{path.name}: {role} pages must not declare a claim title "
                f"({len(title_claims)} found)"
            )

    counts = metrics(root)
    limits = DENSITY_LEVELS.get(density, DENSITY_LEVELS[DEFAULT_DENSITY])
    if role in CONTENT_ROLES:
        if counts["visible"] < limits["min_visible"]:
            errors.append(
                f"{path.name}: visible elements {counts['visible']} < "
                f"{limits['min_visible']} ({density})"
            )
        if counts["text_elements"] > limits["max_text"]:
            errors.append(
                f"{path.name}: text elements {counts['text_elements']} > "
                f"{limits['max_text']} ({density})"
            )
        if counts["text_chars"] > limits["max_chars"]:
            errors.append(
                f"{path.name}: text characters {counts['text_chars']} > "
                f"{limits['max_chars']}"
            )
        if counts["visible"] and (
            counts["text_elements"] / counts["visible"] > limits["max_ratio"]
        ):
            errors.append(
                f"{path.name}: text element ratio "
                f"{counts['text_elements'] / counts['visible']:.0%} > "
                f"{limits['max_ratio']:.0%} ({density}); use a visual carrier"
            )
        if counts["non_text"] < limits["min_non_text"]:
            errors.append(
                f"{path.name}: non-text visual elements {counts['non_text']} < "
                f"{limits['min_non_text']} ({density}); page is text-heavy"
            )
        ratio = counts["text_elements"] / counts["visible"] if counts["visible"] else 0
        if limits["warn_ratio"] < ratio <= limits["max_ratio"]:
            warnings.append(
                f"{path.name}: text element ratio {ratio:.0%} > "
                f"{limits['warn_ratio']:.0%}; consider more visual carriers"
            )
        if limits["min_non_text"] <= counts["non_text"] < limits["warn_non_text"]:
            warnings.append(
                f"{path.name}: non-text visual elements {counts['non_text']} < "
                f"{limits['warn_non_text']}; page is label-dense"
            )
    return errors, warnings


def check_spec(spec_path: Path) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    if not spec_path.is_file():
        return [f"missing design spec: {spec_path}"], warnings
    text = spec_path.read_text(encoding="utf-8")
    if "Narrative & Expression Contract" not in text:
        errors.append(
            "design_spec.md: missing 'Narrative & Expression Contract' section"
        )
    if "Narrative Spine" not in text:
        errors.append("design_spec.md: missing 'Narrative Spine' table")
    return errors, warnings


def check_outline(project: Path, svg_files: list[Path]) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    outline_path = project / "narrative_outline.json"
    if not outline_path.is_file():
        return [
            "narrative_outline.json is required for project validation; "
            "record each page's job and link_from_previous"
        ], warnings
    try:
        data = json.loads(outline_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"narrative_outline.json: invalid JSON: {exc}"], warnings

    pages = data.get("pages")
    if not isinstance(pages, list) or not pages:
        return ["narrative_outline.json: 'pages' must be a non-empty list"], warnings

    on_disk = {path.name for path in svg_files}
    listed = [page.get("file") for page in pages if isinstance(page, dict)]
    if set(listed) != on_disk:
        errors.append(
            "narrative_outline.json: page files do not match svg_output "
            f"(missing={sorted(on_disk - set(listed))}, "
            f"extra={sorted(set(listed) - on_disk)})"
        )
    for index, page in enumerate(pages):
        if not isinstance(page, dict):
            errors.append(f"narrative_outline.json: pages[{index}] must be an object")
            continue
        name = page.get("file", f"pages[{index}]")
        if not page.get("job"):
            errors.append(f"{name}: narrative_outline job is required")
        if page.get("role") not in NARRATIVE_ROLES:
            errors.append(
                f"{name}: narrative_outline role must be one of "
                f"{sorted(NARRATIVE_ROLES)}"
            )
        if index > 0 and not page.get("link_from_previous"):
            errors.append(
                f"{name}: link_from_previous is required after the first page"
            )
    return errors, warnings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", help="template workspace or generated project path")
    parser.add_argument("--template", action="store_true", help="validate a template workspace")
    parser.add_argument("--project", action="store_true", help="validate a generated project")
    parser.add_argument("--json", action="store_true", help="emit a JSON report")
    args = parser.parse_args(argv)

    target = Path(args.target)
    if args.template and args.project:
        parser.error("--template and --project are mutually exclusive")

    template_mode = args.template
    if not args.template and not args.project:
        template_mode = (target / "templates").is_dir()

    if template_mode:
        svg_dir = target / "templates"
        spec_path = svg_dir / "design_spec.md"
    else:
        svg_dir = target / "svg_output"
        spec_path = target / "templates" / "design_spec.md"
        if not spec_path.is_file():
            qualified = sorted((target / "templates").glob("design_spec.*.md"))
            if qualified:
                spec_path = qualified[0]

    svg_files = sorted(svg_dir.glob("*.svg"))
    if not svg_files:
        print(f"[ERROR] no SVG files under {svg_dir}", file=sys.stderr)
        return 1

    errors: list[str] = []
    warnings: list[str] = []
    page_rows: list[dict] = []
    for path in svg_files:
        page_errors, page_warnings = check_svg(path)
        errors.extend(page_errors)
        warnings.extend(page_warnings)
        page_rows.append({
            "file": path.name,
            "errors": page_errors,
            "warnings": page_warnings,
        })

    spec_errors, spec_warnings = check_spec(spec_path)
    errors.extend(spec_errors)
    warnings.extend(spec_warnings)

    if not template_mode:
        outline_errors, outline_warnings = check_outline(target, svg_files)
        errors.extend(outline_errors)
        warnings.extend(outline_warnings)

    if args.json:
        print(json.dumps({
            "target": str(target),
            "mode": "template" if template_mode else "project",
            "pages": page_rows,
            "errors": errors,
            "warnings": warnings,
        }, ensure_ascii=False, indent=2))
    else:
        for path in svg_files:
            root = ET.parse(path).getroot()
            role = root.get("data-ae-narrative-role", "-")
            visual = root.get("data-ae-visual", "-")
            density = root.get("data-ae-density") or (
                "breathing" if role in {"agenda", "section", "summary"}
                else DEFAULT_DENSITY
            )
            print(
                f"[PAGE] {path.name}  role={role}  visual={visual}  "
                f"density={density}"
            )
        print()
        for warning in warnings:
            print(f"[WARN] {warning}")
        for error in errors:
            print(f"[ERROR] {error}")
        print()
        print(
            f"[SUMMARY] {len(svg_files)} page(s); "
            f"{len(errors)} error(s); {len(warnings)} warning(s)"
        )

    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
