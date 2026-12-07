"""Build Thrasher_Pricing_Procedure from an export of RLM_DefaultPricingProcedure.

    python3 pricing/build_procedure.py pricing/RLM_DefaultPricingProcedure.export.json pricing/Thrasher_Pricing_Procedure.json

Adds two groups to a copy of the default procedure:
  * Regional uplift (after list price is set): a Price Adjustment Matrix over the
    Thrasher_Regional_Uplift decision table, keyed on the quote's Service Region, then the
    line total is recomputed.
  * Pier slab pricing (after the standard volume discount, before manual discounts): a Tier
    Discount over the Thrasher Pier Slab Pricing schedule, so each band of piers is priced at
    its own rate.
Org ids are read from pricing/org_ids.json.
"""
import copy
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent
IDS = json.loads((HERE / "org_ids.json").read_text())

REGION_GROUP = "ThrasherApplyRegionalUplift"
SLAB_GROUP = "ThrasherApplyPierSlabPricing"
AFTER_REGION = "Calculateitemnettotalpriceforlineswithoutderivedpricing"
AFTER_SLAB = "Applyvolumebaseddiscountstolineswithoutcontractorlasttrxnpricing"


def lit(name, value):
    return {"input": True, "name": name, "output": False, "type": "Literal", "value": value}


def par(name, value):
    return {"input": True, "name": name, "output": False, "type": "Parameter", "value": value}


def out(name, value):
    return {"input": False, "name": name, "output": True, "type": "Parameter", "value": value}


def const(name, value):
    return {"collection": False, "dataType": "Text", "decimalPlaces": 2, "description": name,
            "input": False, "name": name, "output": False, "type": "Constant", "value": value}


def step(name, step_type, seq, parent=None, **extra):
    s = {"failedMessageTokenMappings": [], "hasNestedExplainability": False, "name": name,
         "noResultMessageTokenMappings": [], "passedMessageTokenMappings": [], "resultIncluded": False,
         "sequenceNumber": seq, "shouldExposeConditionDetails": False, "shouldExposeExecPathMsgOnly": True,
         "shouldShowExplExternally": False, "stepType": step_type}
    if parent:
        s["parentStep"] = parent
    s.update(extra)
    return s


def by_name(steps, name):
    return next(s for s in steps if s["name"] == name)


def regional_steps(steps, seq):
    base_filter = by_name(steps, "Filterlineswithoutderivedorlasttransactionpricing")
    crit = copy.deepcopy(base_filter["advancedCondition"]["criteria"])
    crit.append({"operator": "IsNotNull", "sequenceNumber": len(crit) + 1,
                 "sourceFieldName": "ThrasherServiceRegion__c"})
    logic = base_filter["advancedCondition"]["conditionLogic"] + f" AND {len(crit)}"
    total = copy.deepcopy(by_name(steps, "Calculateitemnettotalpriceforlineswithoutderivedorlasttrxnpricing"))
    total.update(name="ThrasherRecalculateLineTotalAfterRegionalUplift", parentStep=REGION_GROUP, sequenceNumber=3)
    for p in total["customElement"]["parameters"]:
        if p["name"] == "formula-section-0-input":
            p["value"] = "NetUnitPrice * LineItemQuantity"
    matrix = step("ThrasherLookupRegionalUplift", "BusinessKnowledgeModel", 2, REGION_GROUP,
                  actionType="PriceAdjustmentMatrix", description="Price Adjustment Matrix", resultIncluded=True,
                  customElement={"parameters": [
                      lit("LookUpApiName", "Thrasher_Regional_Uplift"),
                      par("Name", "ThrasherServiceRegion__c"),
                      par("AdjustmentTypeField", "Constant_AdjustmentType_Thrasher_Regional_Uplift_PAM"),
                      par("AdjustmentValueField", "Constant_AdjustmentValue_Thrasher_Regional_Uplift_PAM"),
                      par("Quantity", "LineItemQuantity"),
                      par("InputUnitPrice", "NetUnitPrice"),
                      lit("LookUpName", "Thrasher Regional Uplift"),
                      lit("LookUpId", IDS["regionalTableId"]),
                      lit("IsContractEnabled", "false"),
                      lit("HideWaterfall", "false"),
                      lit("IsOutputResolutionEnabled", "false"),
                      lit("sectionCount", "0"),
                      lit("selectedFunction", "Get"),
                      lit("IsRealTime", "false"),
                      out("NetUnitPrice", "NetUnitPrice"),
                  ]})
    return [
        step(REGION_GROUP, "ListGroup", seq),
        step("ThrasherFilterLinesWithServiceRegion", "AdvancedListFilter", 1, REGION_GROUP,
             advancedCondition={"conditionLogic": logic, "criteria": crit}),
        matrix,
        total,
    ]


def slab_steps(steps, seq):
    base_filter = by_name(steps, "Filterlineswithoutcontractorlasttransactionpricing36")
    crit = copy.deepcopy(base_filter["advancedCondition"]["criteria"])
    crit.append({"operator": "Equals", "sequenceNumber": len(crit) + 1, "sourceFieldName": "Product",
                 "value": f"'{IDS['pierProductId']}'", "valueType": "Literal"})
    logic = f"({base_filter['advancedCondition']['conditionLogic']}) AND {len(crit)}"
    tier = step("ThrasherCalculatePierSlabPrice", "BusinessKnowledgeModel", 2, SLAB_GROUP,
                actionType="VolumeTierDiscount", description="Tier Discount", resultIncluded=True,
                customElement={"parameters": [
                    par("PriceAdjustmentScheduleId", "ThrasherPierSlabPASIdConstant"),
                    par("Product2Id", "Product"),
                    par("ProductSellingModelId", "ProductSellingModel"),
                    par("EffectiveFrom", "EffectiveDate"),
                    par("EffectiveTo", "EffectiveDate"),
                    par("CurrencyIsoCode", "CurrencyIsoCode"),
                    par("Quantity", "LineItemQuantity"),
                    par("InputUnitPrice", "NetUnitPrice"),
                    par("TierTypeField", "Constant_TierType_Tiered_Adjustment_Tier_Decision_Table_TD"),
                    par("TierValueField", "Constant_TierValue_Tiered_Adjustment_Tier_Decision_Table_TD"),
                    par("LowerBoundField", "Constant_LowerBound_Tiered_Adjustment_Tier_Decision_Table_TD"),
                    par("UpperBoundField", "Constant_UpperBound_Tiered_Adjustment_Tier_Decision_Table_TD"),
                    lit("LookUpName", "Tiered Adjustment Entries"),
                    lit("LookUpApiName", "Tiered_Adjustment_Tier_Decision_Table"),
                    lit("LookUpId", IDS["tieredTableId"]),
                    lit("IsContractEnabled", "false"),
                    lit("HideWaterfall", "false"),
                    lit("sectionCount", "0"),
                    lit("selectedFunction", "Get"),
                    lit("IsRealTime", "false"),
                    out("NetUnitPrice", "NetUnitPrice"),
                    out("Subtotal", "ItemNetTotalPrice"),
                ]})
    return [
        step(SLAB_GROUP, "ListGroup", seq),
        step("ThrasherFilterPierLinesForSlabPricing", "AdvancedListFilter", 1, SLAB_GROUP,
             advancedCondition={"conditionLogic": logic, "criteria": crit}),
        tier,
    ]


def main(src, dst):
    d = json.loads(pathlib.Path(src).read_text())
    d["apiName"] = "Thrasher_Pricing_Procedure"
    d["name"] = "Thrasher Pricing Procedure"
    d["description"] = "Copy of RLM_DefaultPricingProcedure with Thrasher regional uplift and pier slab pricing."
    v = d["versions"][0]
    v.pop("id", None)
    v["apiName"] = "Thrasher_Pricing_Procedure_V1"
    v["name"] = "Thrasher Pricing Procedure V1"
    steps = v["steps"]

    top = sorted((s for s in steps if "parentStep" not in s), key=lambda s: s["sequenceNumber"])
    region_after = by_name(steps, AFTER_REGION)["sequenceNumber"]
    slab_after = by_name(steps, AFTER_SLAB)["sequenceNumber"]
    for s in top:
        n = s["sequenceNumber"]
        s["sequenceNumber"] = n + (1 if n > region_after else 0) + (1 if n > slab_after else 0)
    steps += regional_steps(steps, region_after + 1)
    steps += slab_steps(steps, slab_after + 2)

    v["variables"] += [
        const("Constant_AdjustmentType_Thrasher_Regional_Uplift_PAM", "Adjustment_Type__c"),
        const("Constant_AdjustmentValue_Thrasher_Regional_Uplift_PAM", "Adjustment_Value__c"),
        const("ThrasherPierSlabPASIdConstant", IDS["pierSlabScheduleId"]),
        const("Constant_TierType_Tiered_Adjustment_Tier_Decision_Table_TD", "TierType"),
        const("Constant_TierValue_Tiered_Adjustment_Tier_Decision_Table_TD", "TierValue"),
        const("Constant_LowerBound_Tiered_Adjustment_Tier_Decision_Table_TD", "LowerBound"),
        const("Constant_UpperBound_Tiered_Adjustment_Tier_Decision_Table_TD", "UpperBound"),
    ]
    labels = d.setdefault("labels", {})
    labels.update({
        REGION_GROUP: "Thrasher: apply regional uplift",
        "ThrasherFilterLinesWithServiceRegion": "Lines with a service region",
        "ThrasherLookupRegionalUplift": "Regional uplift",
        "ThrasherRecalculateLineTotalAfterRegionalUplift": "Recalculate line total after regional uplift",
        SLAB_GROUP: "Thrasher: pier slab pricing",
        "ThrasherFilterPierLinesForSlabPricing": "Helical pier lines",
        "ThrasherCalculatePierSlabPrice": "Pier slab pricing",
    })
    pathlib.Path(dst).write_text(json.dumps(d, indent=2) + "\n")
    print(f"wrote {dst}: {len(steps)} steps, {len(v['variables'])} variables")


if __name__ == "__main__":
    main(*sys.argv[1:3])
