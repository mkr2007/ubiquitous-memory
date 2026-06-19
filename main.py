from fastapi import FastAPI, HTTPException, Query
import xml.etree.ElementTree as ET
import os

app = FastAPI()

DATASTORE_PATH = "TestResultsDatastore"
VALID_REPOS = ["reports-service", "settings-service", "workflow-service"]


def get_xml_root(repo_name: str, xml_filename: str):
    filepath = os.path.join(DATASTORE_PATH, repo_name, xml_filename)
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail=f"{xml_filename} not found for {repo_name}")
    return ET.parse(filepath).getroot()


def validate_repo(repo_name: str):
    if repo_name not in VALID_REPOS:
        raise HTTPException(status_code=404, detail=f"Repo '{repo_name}' not found. Valid: {VALID_REPOS}")


# ─────────────────────────────────────────
# PHASE 1 — Top 4 stat cards
# ─────────────────────────────────────────
@app.get("/codecoverage/dashboard/{repo_name}/summary")
def get_repo_summary(repo_name: str):
    validate_repo(repo_name)
    latest = get_xml_root(repo_name, "1.xml")
    previous = get_xml_root(repo_name, "2.xml")

    line_rate_latest     = float(latest.get("line-rate", 0))
    branch_rate_latest   = float(latest.get("branch-rate", 0))
    line_rate_previous   = float(previous.get("line-rate", 0))
    branch_rate_previous = float(previous.get("branch-rate", 0))

    return {
        "line_coverage":         round(line_rate_latest * 100, 1),
        "line_coverage_trend":   round((line_rate_latest - line_rate_previous) * 100, 1),
        "branch_coverage": round(branch_rate_latest * 100, 1),
        "branch_coverage_trend": round((branch_rate_latest - branch_rate_previous) * 100, 1),
        "lines_covered":         int(latest.get("lines-covered", 0)),
        "lines_valid":           int(latest.get("lines-valid", 0)),
        "branches_covered":      int(latest.get("branches-covered", 0)),
        "branches_valid":        int(latest.get("branches-valid", 0)),
    }


# ─────────────────────────────────────────
# PHASE 2 — Package tree with files
# ─────────────────────────────────────────
def insert_into_tree(tree: dict, parts: list, files: list):
    """Recursively insert a package path into the tree"""
    if not parts:
        return

    part = parts[0]
    if part not in tree:
        tree[part] = {"subpackages": {}, "files": []}

    if len(parts) == 1:
        # We're at the final package — add files here
        tree[part]["files"].extend(files)
    else:
        # Go deeper into subpackages
        insert_into_tree(tree[part]["subpackages"], parts[1:], files)


def build_tree_response(tree: dict) -> list:
    """Convert the nested dict into a clean list structure for the response"""
    result = []
    for name, content in tree.items():
        result.append({
            "name":        name,
            "files":       content["files"],
            "subpackages": build_tree_response(content["subpackages"])
        })
    return result


@app.get("/codecoverage/dashboard/{repo_name}/packages")
def get_package_tree(repo_name: str):
    validate_repo(repo_name)

    root = get_xml_root(repo_name, "1.xml")
    tree = {}

    for package in root.iter("package"):
        package_name = package.get("name")
        parts        = package_name.split(".")

        # Get all files (classes) in this package
        files = []
        for cls in package.findall(".//class"):
            all_lines     = cls.find("lines").findall("line") if cls.find("lines") is not None else []
            lines_valid   = len(all_lines)
            lines_covered = sum(1 for line in all_lines if int(line.get("hits", 0)) > 0)

            files.append({
                "filename":        cls.get("filename"),
                "line_coverage":   round(float(cls.get("line-rate", 0)) * 100, 1),
                "branch_coverage": round(float(cls.get("branch-rate", 0)) * 100, 1),
                "lines_covered":   lines_covered,
                "lines_valid":     lines_valid,
            })

        insert_into_tree(tree, parts, files)

    return {"repo": repo_name, "packages": build_tree_response(tree)}


# ─────────────────────────────────────────
# PHASE 3 — Uncovered lines for a file
# ─────────────────────────────────────────
@app.get("/codecoverage/dashboard/{repo_name}/uncovered")
def get_uncovered_lines(repo_name: str, filename: str = Query(..., description="e.g. reports-service/app.ts")):
    validate_repo(repo_name)

    root = get_xml_root(repo_name, "1.xml")
    

    for cls in root.iter("class"):
        if cls.get("filename") == filename:
            all_lines       = cls.find("lines").findall("line") if cls.find("lines") is not None else []
            uncovered_lines = [int(line.get("number")) for line in all_lines if int(line.get("hits", 0)) == 0]

            return {
                "repo":            repo_name,
                "filename":        filename,
                "total_lines":     len(all_lines),
                "uncovered_count": len(uncovered_lines),
                "uncovered_lines": uncovered_lines,
            }

    raise HTTPException(status_code=404, detail=f"File '{filename}' not found in {repo_name}")