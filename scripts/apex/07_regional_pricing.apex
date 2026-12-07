// Regional uplift rows (placeholder markets and percentages) and an out-of-market demo customer.
Map<String, Decimal> uplifts = new Map<String, Decimal>{
    'Omaha' => 0, 'Lincoln' => 0, 'Des Moines' => 4, 'Kansas City' => 6, 'Denver' => 9
};
List<Thrasher_Region_Uplift__c> rows = new List<Thrasher_Region_Uplift__c>();
for (String region : uplifts.keySet()) {
    rows.add(new Thrasher_Region_Uplift__c(Name = region, Region__c = region, Uplift_Percent__c = uplifts.get(region)));
}
upsert rows Region__c;

List<Account> existing = [SELECT Id FROM Account WHERE Name = 'Ramirez Residence' LIMIT 1];
Account a = existing.isEmpty() ? new Account(Name = 'Ramirez Residence') : existing[0];
a.BillingStreet = '4120 Wornall Rd';
a.BillingCity = 'Kansas City';
a.BillingState = 'MO';
a.BillingPostalCode = '64111';
a.BillingCountry = 'United States';
a.ShippingStreet = a.BillingStreet;
a.ShippingCity = a.BillingCity;
a.ShippingState = a.BillingState;
a.ShippingPostalCode = a.BillingPostalCode;
a.ShippingCountry = a.BillingCountry;
a.Phone = '(816) 555-0188';
upsert a;
if ([SELECT COUNT() FROM Contact WHERE AccountId = :a.Id] == 0) {
    insert new Contact(AccountId = a.Id, FirstName = 'Elena', LastName = 'Ramirez',
        Email = 'elena.ramirez@example.org', Phone = a.Phone);
}
for (Account r : [SELECT Name, BillingPostalCode, Thrasher_Service_Region__c FROM Account
                  WHERE Name IN ('Ramirez Residence', 'Henderson Residence', 'Walker Residence')]) {
    System.debug('REGION ' + r.Name + ' ' + r.BillingPostalCode + ' -> ' + r.Thrasher_Service_Region__c);
}
for (Thrasher_Region_Uplift__c u : [SELECT Region__c, Uplift_Percent__c, Adjustment_Type__c, Adjustment_Value__c FROM Thrasher_Region_Uplift__c]) {
    System.debug('UPLIFT ' + u.Region__c + ' ' + u.Uplift_Percent__c + ' ' + u.Adjustment_Type__c + ' ' + u.Adjustment_Value__c);
}
