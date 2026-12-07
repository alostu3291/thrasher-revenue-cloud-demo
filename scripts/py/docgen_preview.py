"""Generate a document in the org, download the PDF and render page PNGs.

    python scripts/py/docgen_preview.py <record-id> <template-name> <label>

Output lands in docgen/out/<label>.pdf and docgen/out/<label>-<page>.png.
The generated files are deleted from the org afterwards unless --keep is given.
"""
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
TOOLS = pathlib.Path("/Users/alostumbo/rlm-base-dev-3/scripts/docgen")
PY = str(ROOT / ".venv/bin/python")
OUT = ROOT / "docgen/out"
ORG = "thrasher"


def sf_json(*args):
    r = subprocess.run(["sf", *args, "--json"], capture_output=True, text=True)
    return json.loads(r.stdout)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    keep = "--keep" in sys.argv
    record_id, template, label = args
    q = sf_json("data", "query", "-o", ORG, "-q",
                f"SELECT Id FROM DocumentTemplate WHERE Name = '{template}' AND IsActive = true LIMIT 1")
    template_id = q["result"]["records"][0]["Id"]
    r = subprocess.run([PY, str(TOOLS / "docgen_template_generate.py"), "--record-id", record_id,
                        "--template-id", template_id, "--org", ORG, "--title", label, "--json"],
                       capture_output=True, text=True)
    text = r.stdout
    dgp = json.loads(text[text.index("{\n"):])
    if dgp.get("Status") != "Success":
        sys.exit(f"generation failed: {json.dumps(dgp)[:800]}")
    OUT.mkdir(parents=True, exist_ok=True)
    pdf = None
    doc_ids = []
    for vid in dgp["ResponseText"].split(","):
        v = sf_json("data", "query", "-o", ORG, "-q",
                    f"SELECT Id, FileExtension, ContentDocumentId FROM ContentVersion WHERE Id = '{vid}'")
        rec = v["result"]["records"][0]
        doc_ids.append(rec["ContentDocumentId"])
        target = OUT / f"{label}.{rec['FileExtension']}"
        subprocess.run([PY, str(TOOLS / "docgen_template_manage.py"), "download", "--version-id", rec["Id"],
                        "--org", ORG, "-o", str(target)], capture_output=True, text=True, check=True)
        if rec["FileExtension"] == "pdf":
            pdf = target
    for old in OUT.glob(f"{label}-*.png"):
        old.unlink()
    subprocess.run(["pdftoppm", "-png", "-r", "70", str(pdf), str(OUT / label)], check=True)
    print("pdf:", pdf)
    print("pages:", *sorted(str(p) for p in OUT.glob(f"{label}-*.png")))
    if not keep:
        for d in doc_ids:
            subprocess.run(["sf", "data", "delete", "record", "-o", ORG, "-s", "ContentDocument", "-i", d],
                           capture_output=True, text=True)


if __name__ == "__main__":
    main()
