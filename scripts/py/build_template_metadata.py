#!/usr/bin/env python3
"""Write DocumentTemplate metadata (.dt + .dt-meta.xml) for the Thrasher DocGen templates.

    python3 scripts/py/build_template_metadata.py

Run after build_templates.py, then deploy force-app/main/default/documentTemplates. Templates
must be deployed through the Metadata API: one created through the REST API has no tokenList,
and generation then fails with "You must specify templateContentVersionId".
"""
import pathlib
import shutil
import subprocess
import json

ROOT = pathlib.Path(__file__).resolve().parents[2]
EXTRACT = "/Users/alostumbo/rlm-base-dev-3/scripts/docgen/docgen_template_extract_tokens.py"
OUT = ROOT / "force-app/main/default/documentTemplates"

TEMPLATES = {
    "Thrasher_Proposal": {
        "extract": "RLMQuoteExtractBasic", "mapper": "RLMQuoteTransformBasic",
        "usage": "Revenue_Lifecycle_Management"},
    "Thrasher_Invoice": {
        "extract": "BillingDocumentGenerationGetInvoiceDetails",
        "mapper": "BillingDocumentGenerationTransformInvoiceDetails", "usage": "Invoice"},
}

META = """<?xml version="1.0" encoding="UTF-8"?>
<DocumentTemplate xmlns="http://soap.sforce.com/2006/04/metadata">
    <documentGenerationMechanism>ServerSide</documentGenerationMechanism>
    <extractOmniDataTransformName>{extract}</extractOmniDataTransformName>
    <fileExtension>docx</fileExtension>
    <hasBatchableSection>false</hasBatchableSection>
    <isActive>true</isActive>
    <isSectionProcessed>false</isSectionProcessed>
    <mapperOmniDataTransformName>{mapper}</mapperOmniDataTransformName>
    <name>{name}</name>
    <shouldDisplayUnmappedToken>false</shouldDisplayUnmappedToken>
    <shouldExtractEmbeddedTmplToken>false</shouldExtractEmbeddedTmplToken>
    <status>Active</status>
    <tokenList>{tokens}</tokenList>
    <tokenMappingMethodType>OmniDataTransform</tokenMappingMethodType>
    <tokenMappingType>JSON</tokenMappingType>
    <type>MicrosoftWord</type>
    <uniqueName>{name}_1</uniqueName>
    <usageType>{usage}</usageType>
    <versionNumber>1</versionNumber>
</DocumentTemplate>
"""


def token_list(docx):
    """Comma-separated tokens, loop fields prefixed with their section (Line:ProductName)."""
    out = subprocess.run([str(ROOT / ".venv/bin/python"), EXTRACT, str(docx), "--json"],
                         capture_output=True, text=True, check=True).stdout
    tokens, section = [], None
    for t in json.loads(out)["all"]:
        if t.startswith("#"):
            section = t[1:]
        elif t.startswith("/"):
            section = None
        else:
            name = f"{section}:{t}" if section else t
            if name not in tokens:
                tokens.append(name)
    return ",".join(tokens)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, cfg in TEMPLATES.items():
        docx = ROOT / "docgen" / f"{name}.docx"
        shutil.copyfile(docx, OUT / f"{name}_1.dt")
        (OUT / f"{name}_1.dt-meta.xml").write_text(META.format(name=name, tokens=token_list(docx), **cfg))
        print(f"wrote {name}_1.dt and .dt-meta.xml")


if __name__ == "__main__":
    main()
