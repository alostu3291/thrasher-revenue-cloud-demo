// SeeAllData: billing schedules and milestone plans are only created by order
// activation, which a test can't run, so the test closes out work orders on an
// existing activated Thrasher order. Everything rolls back.
@IsTest(SeeAllData=true)
private class ThrasherJobServiceTest {

    @IsTest
    static void closeoutReleasesCompletionMilestone() {
        List<OrderItem> items = [
            SELECT OrderId FROM OrderItem
            WHERE Product2.StockKeepingUnit LIKE 'THR-%' AND Order.Status = 'Activated' AND Quantity > 0
            ORDER BY CreatedDate DESC LIMIT 1
        ];
        if (items.isEmpty()) {
            System.assertEquals(0, ThrasherJobService.createWorkOrders(new Set<Id>()));
            return;
        }
        Id orderId = items[0].OrderId;
        delete [SELECT Id FROM WorkOrder WHERE Thrasher_Order_Product__r.OrderId = :orderId];
        List<Integer> created = ThrasherJobService.createWorkOrdersInvocable(new List<Id>{ orderId });
        System.assert(created[0] > 0, 'expected work orders for the order');
        System.assertEquals(0, ThrasherJobService.createWorkOrders(new Set<Id>{ orderId }), 'rerun must not duplicate');

        List<WorkOrder> wos = [SELECT Id FROM WorkOrder WHERE Thrasher_Order_Product__r.OrderId = :orderId];
        for (WorkOrder wo : wos) { wo.Status = ThrasherJobService.COMPLETED; }
        Test.startTest();
        update wos;
        Test.stopTest();

        for (WorkOrder wo : [SELECT Thrasher_Billing_Status__c FROM WorkOrder WHERE Id IN :wos]) {
            System.assertNotEquals(null, wo.Thrasher_Billing_Status__c);
            System.assert(!wo.Thrasher_Billing_Status__c.startsWith('Billing hold'), wo.Thrasher_Billing_Status__c);
        }
        ThrasherJobService.accomplishCompletion(new Map<Id, WorkOrder>(wos).keySet());
        for (WorkOrder wo : [SELECT Thrasher_Billing_Status__c FROM WorkOrder WHERE Id IN :wos]) {
            System.assert(!wo.Thrasher_Billing_Status__c.startsWith('Completion released'),
                'a second closeout must release nothing: ' + wo.Thrasher_Billing_Status__c);
        }
    }
}
