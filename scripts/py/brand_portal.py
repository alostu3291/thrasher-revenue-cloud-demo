"""Apply Thrasher branding to the Billing Portal ExperienceBundle (idempotent)."""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2] / "force-app/main/default/experiences/Billing_Portal1"
NAVY, BLUE, ACCENT, GRAY, LIGHT = "#003A5D", "#0096C9", "#CF411C", "#505759", "#E9F1F5"

BRANDING = {
    "ActionColor": ACCENT,
    "_ActionColorDarker": "#A3330F",
    "_ActionColorTrans": "rgba(207, 65, 28, 0.9)",
    "LinkColor": BLUE,
    "_LinkColorDarker": NAVY,
    "_HoverColor": "rgba(0, 150, 201, 0.06)",
    "TextColor": GRAY,
    "CompanyLogo": "/file-asset/Thrasher_Logo_Color?v=1",
    "HeaderFonts": "Montserrat",
    "LoginBackgroundColor": LIGHT,
    "_PrimaryAccentColor1": BLUE,
    "_PrimaryAccentColor2": NAVY,
    "brandNavigationBackgroundColor": NAVY,
    "brandNavigationBarBackgroundColor": NAVY,
    "_brandNavigationBarBackgroundColor": NAVY,
    "brandNavigationColorText": "#FFFFFF",
}

FOOTER = (
    f"<div style='background-color: {NAVY}; color: #ffffff; font-family: Lato, Arial, sans-serif; "
    f"padding: 2rem 4rem; border-top: 4px solid {ACCENT};'>"
    "<div class='slds-grid slds-wrap slds-grid_vertical-align-center slds-grid_align-spread'>"
    "<div class='slds-col slds-size_1-of-2 slds-text-align_left'>"
    "<div style='font-weight: 700; font-size: 1rem; letter-spacing: .04em;'>THRASHER FOUNDATION REPAIR</div>"
    "<div class='slds-text-body_small slds-m-top_x-small' style='color: #cfe3ee;'>"
    "Foundation Repair · Basement Waterproofing · Concrete Lifting · Since 1975</div>"
    "<div class='slds-text-body_small slds-m-top_x-small' style='color: #cfe3ee;'>"
    "© Thrasher Foundation Repair. All rights reserved.</div></div>"
    "<div class='slds-col slds-size_1-of-2 slds-text-align_right'>"
    "<div class='slds-text-body_small' style='color: #cfe3ee;'>Questions about your project?</div>"
    f"<a href='https://www.gothrasher.com' target='_blank' style='color: #ffffff; font-weight: 700;'>gothrasher.com</a>"
    "</div></div></div>"
)

HERO = {
    "bgImage": f"background: linear-gradient(100deg, {NAVY} 0%, #0b4f7a 55%, {BLUE} 100%)",
    "captionText": "Welcome back,",
    "captionTextColor": "#CFE3EE",
    "titleTextColor": "#FFFFFF",
    "subtitleText": "Track your Thrasher project: your contract, where the crew is, what's been billed and what you've paid. Pay securely when an invoice is due.",
    "subtitleTextColor": "#FFFFFF",
    "ctaShowBtnTwo": False,
    "heroHeight": 30,
}

HEADER = {"linkColor": NAVY, "linkHoverColor": BLUE, "logoWidth": 220}


def walk(node):
    if isinstance(node, dict):
        attrs = node.get("componentAttributes")
        name = node.get("componentName")
        if attrs is not None:
            if name == "forceCommunity:htmlBlock" and "All rights reserved" in attrs.get("richTextValue", ""):
                attrs["richTextValue"] = FOOTER
            elif name == "forceCommunity:themeHeroStarter":
                attrs.update(HERO)
            elif name == "forceCommunity:themeHeaderStacked":
                attrs.update({k: v for k, v in HEADER.items() if k in attrs})
        for v in node.values():
            walk(v)
    elif isinstance(node, list):
        for v in node:
            walk(v)


def main():
    bs = ROOT / "brandingSets/selfServiceBillingPortal.json"
    data = json.loads(bs.read_text())
    data["values"].update(BRANDING)
    bs.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")

    theme = ROOT / "themes/selfServiceBillingPortal.json"
    data = json.loads(theme.read_text())
    walk(data)
    theme.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")

    cfg = ROOT / "config/billingPortal.json"
    data = json.loads(cfg.read_text())
    print("site config label:", data.get("label"), "| keys:", ", ".join(sorted(data)))


if __name__ == "__main__":
    main()
