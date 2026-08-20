from html import unescape
from html import escape
import sys
import xml.etree.ElementTree as ET
from datetime import date
import os

try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:
    import tomli as tomllib  # Python <3.11

import re
from pathlib import Path


def load_long_description(directory: str):
    readme_candidates = ["README.md", "README.rst", "README.txt", "README"]

    # Find a valid README file
    readme_path = next(
        (
            Path(directory) / Path(f)
            for f in readme_candidates
            if (Path(directory) / Path(f)).is_file()
        ),
        None,
    )
    if not readme_path:
        raise FileNotFoundError("No README file found.")

    with readme_path.open(encoding="utf-8") as f:
        content = f.read()

    # Split into paragraphs
    paragraphs = re.split(r"\n\s*\n", content)

    for para in paragraphs:
        para = para.strip()

        # Skip headings: Markdown or reStructuredText style
        if para.startswith("#") or re.match(r"^[=\-]{3,}$", para):
            continue

        # Skip paragraphs in italic (Markdown-style)
        if re.match(r"^[_*].*[_*]$", para) and not re.search(r"\*\*", para):
            continue

        # Normalize line breaks, ensure it's >80 chars
        para_flat = " ".join(para.splitlines()).strip()
        if len(para_flat) >= 80:
            return para_flat

    raise ValueError("No suitable paragraph found in README.")


def generate_changelog(directory: str) -> ET.Element:
    changelog_candidates = ["CHANGELOG.md", "ChangeLog.md"]

    # Find a valid README file
    changelog_path = next(
        (
            Path(directory) / Path(f)
            for f in changelog_candidates
            if (Path(directory) / Path(f)).is_file()
        ),
        None,
    )
    if not changelog_path:
        raise FileNotFoundError("No CHANGELOG.md file found.")
    return markdown_changelog_to_xml(open(changelog_path, "r").read())


def markdown_changelog_to_xml(markdown: str) -> ET.Element:
    release_re = re.compile(r"^##\s+v?([^\s]+)\s+\((\d{4}-\d{1,2}-\d{1,2})\)\s*$")

    root = ET.Element("releases")
    current_release = None
    description = None
    changes = None

    for line in markdown.splitlines():
        match = release_re.match(line)

        if match:
            version, date = match.groups()

            current_release = ET.SubElement(
                root,
                "release",
                version=version,
                date=date,
            )

            ET.SubElement(
                current_release,
                "url",
                type="details",
            ).text = f"https://example.org/changelog.html#version_{version}"

            description = ET.SubElement(current_release, "description")
            changes = ET.SubElement(description, "ul")
            continue

        if current_release is not None:
            match = re.match(r"^\s*-\s+(.*?)\s*$", line)

            if match:
                ET.SubElement(changes, "li").text = unescape(match.group(1))

    return root


def generate_metainfo(
    pyproject_path: str,
    app_id: str,
    output_path: str,
):
    with open(pyproject_path, "rb") as f:
        pyproject = tomllib.load(f)

    project = pyproject.get("project", {})

    name = project.get("name", "unknown")
    summary_raw = project.get("description", "No description provided.")
    summary = summary_raw.rstrip(".")  # Flathub requires no trailing dot
    version = project.get("version", "0.1.0")
    homepage = project.get("urls", {}).get("Homepage", "")
    repository = project.get("urls", {}).get("Repository", "")
    donate = project.get("urls", {}).get("Donate", "")
    issues = project.get("urls", {}).get("Issues", "")
    authors = project.get("authors", [])
    _license = project.get("license", "")
    if isinstance(_license, dict):
        license = _license.get("text")
    author_name = authors[0]["name"] if authors else "Unknown Developer"
    author_id = authors[0]["email"].split("@")[-1] if authors else "Unknown Developer"

    # Start XML structure
    root = ET.Element("component", type="desktop")
    ET.SubElement(root, "id").text = app_id
    ET.SubElement(root, "metadata_license").text = license
    ET.SubElement(root, "project_license").text = license
    ET.SubElement(root, "name").text = name
    ET.SubElement(root, "summary").text = summary

    # Description (long enough first paragraph)
    description = ET.SubElement(root, "description")
    ET.SubElement(description, "p").text = load_long_description(
        os.path.dirname(pyproject_path)
    )

    # Developer
    developer = ET.SubElement(root, "developer", id=author_id)
    ET.SubElement(developer, "name").text = author_name

    # Homepage
    if homepage:
        url_elem = ET.SubElement(root, "url", type="homepage")
        url_elem.text = homepage
    # Repository
    if repository:
        url_elem = ET.SubElement(root, "url", type="vcs-browser")
        url_elem.text = repository

    # Donate
    if donate:
        url_elem = ET.SubElement(root, "url", type="donation")
        url_elem.text = donate

    # Issues
    if issues:
        url_elem = ET.SubElement(root, "url", type="bugtracker")
        url_elem.text = issues

    # Launchable
    ET.SubElement(root, "launchable", type="desktop-id").text = f"{app_id}.desktop"

    # Content rating placeholder (generate real one at https://hughsie.github.io/oars/)
    rating = ET.SubElement(root, "content_rating", type="oars-1.1")
    ET.SubElement(rating, "content_attribute", id="violence-cartoon").text = "none"
    ET.SubElement(rating, "content_attribute", id="language-profanity").text = "none"

    # Load manual metadata if available
    manual_path = os.path.join(os.path.dirname(__file__), "manual_metainfo.xml")
    if os.path.exists(manual_path):
        append_manual_metainfo(root, manual_path)
    else:
        print("SKIPPING appending manual metainfo")
    root.append(generate_changelog(os.path.dirname(pyproject_path)))

    # Output to file
    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    tree.write(output_path, encoding="utf-8", xml_declaration=True)
    print(f"Generated {output_path} with Flathub-compatible metadata.")


def append_manual_metainfo(root: ET.Element, manual_path: str):
    """Load and append extra XML fragments under the <component> root."""
    if not os.path.isfile(manual_path):
        return

    with open(manual_path, "rb") as f:
        content = f.read().strip()

    try:
        # Wrap in a dummy root so we can parse multiple top-level tags
        wrapper = f"<extra>{content.decode('utf-8')}</extra>"
        extra_root = ET.fromstring(wrapper)
    except ET.ParseError as e:
        raise ValueError(f"Invalid XML in {manual_path}: {e}")

    for child in list(extra_root):
        # Replace an existing element with the same tag.
        for existing in list(root):
            if existing.tag == child.tag:
                root.remove(existing)
        root.append(child)


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print(
            "Usage: python generate_metainfo.py pyproject.toml com.example.MyApp com.example.MyApp.desktop"
        )
        sys.exit(1)
    # print(sys.argv)
    pyproject_path = sys.argv[1]
    app_id = sys.argv[2]
    output_path = sys.argv[3]
    generate_metainfo(
        pyproject_path=pyproject_path,
        app_id=app_id,
        output_path=output_path,
    )
