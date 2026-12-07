@IsTest
private class ThrasherRegionUpliftTest {
    @IsTest
    static void storesUpliftAsNegativePercentage() {
        Thrasher_Region_Uplift__c u = new Thrasher_Region_Uplift__c(Name = 'Old name', Region__c = 'Test market', Uplift_Percent__c = 6);
        insert u;
        u = [SELECT Name, Adjustment_Type__c, Adjustment_Value__c FROM Thrasher_Region_Uplift__c WHERE Id = :u.Id];
        System.assertEquals('Test market', u.Name);
        System.assertEquals('Percentage', u.Adjustment_Type__c);
        System.assertEquals(-6, u.Adjustment_Value__c);
    }
}
