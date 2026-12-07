trigger ThrasherWorkOrderTrigger on WorkOrder (after update) {
    Set<Id> completed = new Set<Id>();
    for (WorkOrder wo : Trigger.new) {
        WorkOrder before = Trigger.oldMap.get(wo.Id);
        if (wo.Status == ThrasherJobService.COMPLETED && before.Status != ThrasherJobService.COMPLETED
                && wo.Thrasher_Order_Product__c != null) {
            completed.add(wo.Id);
        }
    }
    ThrasherJobService.onCompleted(completed);
}
