trigger ThrasherRegionUpliftTrigger on Thrasher_Region_Uplift__c (before insert, before update) {
    for (Thrasher_Region_Uplift__c u : Trigger.new) {
        // The decision table keys on Name: a procedure input named Region__c fails Tooling validation.
        u.Name = u.Region__c;
        u.Adjustment_Type__c = 'Percentage';
        u.Adjustment_Value__c = u.Uplift_Percent__c == null ? 0 : -u.Uplift_Percent__c;
    }
}
