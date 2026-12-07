/**
 * Ties Field Service work orders to Revenue Cloud milestone billing.
 *
 * One work order per sold scope (order product). Closing a work order marks the
 * completion milestone of every billing schedule for that scope, including
 * change-order (amendment) schedules, so the next invoice run bills the revised
 * completion amount. Scopes are resolved through the asset's AssetActionSource
 * rows, whose ReferenceEntityItemId matches BillingSchedule.ReferenceEntityItemId
 * (an OrderItem for a sale, an OrderItemDetail for a reduction).
 */
public with sharing class ThrasherJobService {

    public static final String COMPLETED = 'Completed';

    @InvocableMethod(label='Create Thrasher Work Orders' description='One work order per order product on an activated order')
    public static List<Integer> createWorkOrdersInvocable(List<Id> orderIds) {
        Integer created = createWorkOrders(new Set<Id>(orderIds));
        List<Integer> results = new List<Integer>();
        for (Id i : orderIds) { results.add(created); }
        return results;
    }

    public static Integer createWorkOrders(Set<Id> orderIds) {
        List<OrderItem> items = [
            SELECT Id, Product2.Name, Quantity, OrderId, Order.AccountId, Order.BillToContactId,
                   Order.ShippingStreet, Order.ShippingCity, Order.ShippingState,
                   Order.ShippingPostalCode, Order.ShippingCountry
            FROM OrderItem
            WHERE OrderId IN :orderIds AND Quantity > 0 AND Product2.StockKeepingUnit LIKE 'THR-%'
              AND Product2.StockKeepingUnit != 'THR-CARE'
        ];
        Set<Id> itemIds = new Map<Id, OrderItem>(items).keySet();
        Set<Id> covered = new Set<Id>();
        for (WorkOrder wo : [SELECT Thrasher_Order_Product__c FROM WorkOrder WHERE Thrasher_Order_Product__c IN :itemIds]) {
            covered.add(wo.Thrasher_Order_Product__c);
        }
        List<WorkOrder> toInsert = new List<WorkOrder>();
        for (OrderItem oi : items) {
            if (covered.contains(oi.Id)) { continue; }
            toInsert.add(new WorkOrder(
                Subject = oi.Product2.Name,
                Description = 'Install ' + oi.Quantity.format() + ' x ' + oi.Product2.Name,
                AccountId = oi.Order.AccountId,
                ContactId = oi.Order.BillToContactId,
                Status = 'New',
                Priority = 'Medium',
                Street = oi.Order.ShippingStreet,
                City = oi.Order.ShippingCity,
                State = oi.Order.ShippingState,
                PostalCode = oi.Order.ShippingPostalCode,
                Country = oi.Order.ShippingCountry,
                Thrasher_Order_Product__c = oi.Id
            ));
        }
        if (!toInsert.isEmpty()) { insert toInsert; }
        return toInsert.size();
    }

    /** Called from the WorkOrder trigger with work orders that just moved to Completed. */
    public static void onCompleted(Set<Id> workOrderIds) {
        if (workOrderIds.isEmpty()) { return; }
        if (System.isQueueable() || System.isFuture() || System.isBatch()) {
            accomplishCompletion(workOrderIds);
        } else {
            System.enqueueJob(new CompletionJob(workOrderIds));
        }
    }

    public class CompletionJob implements Queueable {
        private final Set<Id> workOrderIds;
        public CompletionJob(Set<Id> workOrderIds) { this.workOrderIds = workOrderIds; }
        public void execute(QueueableContext ctx) { accomplishCompletion(workOrderIds); }
    }

    /**
     * Marks every unaccomplished event milestone for each closed work order's scope.
     * Safe to retry: an item already accomplished is skipped, so a repeated closeout
     * never bills twice.
     */
    public static void accomplishCompletion(Set<Id> workOrderIds) {
        Map<Id, WorkOrder> workOrders = new Map<Id, WorkOrder>([
            SELECT Id, Thrasher_Order_Product__c, AssetId FROM WorkOrder
            WHERE Id IN :workOrderIds AND Thrasher_Order_Product__c != null
        ]);
        if (workOrders.isEmpty()) { return; }

        Map<Id, Id> workOrderByItem = new Map<Id, Id>();
        for (WorkOrder wo : workOrders.values()) { workOrderByItem.put(wo.Thrasher_Order_Product__c, wo.Id); }

        // Order product -> asset (sale source row), then every source row of that asset.
        Map<Id, Id> workOrderByAsset = new Map<Id, Id>();
        Set<Id> saleItemIds = workOrderByItem.keySet();
        for (AssetActionSource src : [
            SELECT AssetAction.AssetId, ReferenceEntityItemId FROM AssetActionSource
            WHERE ReferenceEntityItemId IN :saleItemIds
        ]) {
            workOrderByAsset.put(src.AssetAction.AssetId, workOrderByItem.get(src.ReferenceEntityItemId));
        }
        Map<Id, Id> workOrderByScopeItem = new Map<Id, Id>(workOrderByItem);
        Set<Id> assetIds = workOrderByAsset.keySet();
        for (AssetActionSource src : [
            SELECT AssetAction.AssetId, ReferenceEntityItemId FROM AssetActionSource
            WHERE AssetAction.AssetId IN :assetIds
        ]) {
            workOrderByScopeItem.put(src.ReferenceEntityItemId, workOrderByAsset.get(src.AssetAction.AssetId));
        }

        Set<Id> scopeItemIds = workOrderByScopeItem.keySet();
        Map<Id, Id> workOrderByPlan = new Map<Id, Id>();
        for (BillingSchedule bs : [
            SELECT BillingMilestonePlanId, ReferenceEntityItemId FROM BillingSchedule
            WHERE ReferenceEntityItemId IN :scopeItemIds AND BillingMilestonePlanId != null
        ]) {
            workOrderByPlan.put(bs.BillingMilestonePlanId, workOrderByScopeItem.get(bs.ReferenceEntityItemId));
        }

        Set<Id> planIds = workOrderByPlan.keySet();
        List<BillingMilestonePlanItem> toMark = [
            SELECT Id, BillingMilestonePlanId, MilestoneAmount FROM BillingMilestonePlanItem
            WHERE BillingMilestonePlanId IN :planIds AND MilestoneType = 'Event' AND IsMilestoneAccomplished = false
        ];
        Map<Id, Decimal> releasedByWorkOrder = new Map<Id, Decimal>();
        // The update carries only the flag: the platform refuses a save that includes
        // the item's read-only fields (plan, amount).
        List<BillingMilestonePlanItem> marks = new List<BillingMilestonePlanItem>();
        for (BillingMilestonePlanItem item : toMark) {
            marks.add(new BillingMilestonePlanItem(Id = item.Id, IsMilestoneAccomplished = true));
            Id woId = workOrderByPlan.get(item.BillingMilestonePlanId);
            Decimal running = releasedByWorkOrder.containsKey(woId) ? releasedByWorkOrder.get(woId) : 0;
            releasedByWorkOrder.put(woId, running + (item.MilestoneAmount == null ? 0 : item.MilestoneAmount));
        }

        List<WorkOrder> statusUpdates = new List<WorkOrder>();
        Map<Id, String> errorByWorkOrder = new Map<Id, String>();
        if (!marks.isEmpty()) {
            List<Database.SaveResult> results = Database.update(marks, false);
            for (Integer i = 0; i < results.size(); i++) {
                if (!results[i].isSuccess()) {
                    Id woId = workOrderByPlan.get(toMark[i].BillingMilestonePlanId);
                    errorByWorkOrder.put(woId, results[i].getErrors()[0].getMessage());
                    System.debug(LoggingLevel.ERROR, 'Milestone mark failed for ' + toMark[i].Id + ': '
                        + results[i].getErrors()[0].getMessage());
                }
            }
        }
        for (WorkOrder wo : workOrders.values()) {
            String status;
            if (errorByWorkOrder.containsKey(wo.Id)) {
                status = 'Billing hold: ' + errorByWorkOrder.get(wo.Id);
            } else if (releasedByWorkOrder.containsKey(wo.Id)) {
                status = 'Completion released for billing: $' + releasedByWorkOrder.get(wo.Id).setScale(2).format();
            } else {
                status = 'Nothing left to release';
            }
            statusUpdates.add(new WorkOrder(Id = wo.Id, Thrasher_Billing_Status__c = status.left(255)));
        }
        update statusUpdates;
    }
}
