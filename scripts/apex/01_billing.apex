// Thrasher 20/80 project billing: a Default-selection policy whose default
// treatment is a milestone treatment with two items.
//   1. Project Deposit    20%  Date  (offset 0 days from order product activation)
//   2. Project Completion 80%  Event (marked when the crew closes the work order)
// Policies and treatments must be inserted Draft and activated bottom-up
// (item -> treatment -> policy). Idempotent: reuses records by name and only
// activates what is still Draft.

final String POLICY_NAME = 'Thrasher Project Billing Policy';
final String TREATMENT_NAME = 'Thrasher Project 20/80';

List<BillingPolicy> pols = [
    SELECT Id, Status, DefaultBillingTreatmentId FROM BillingPolicy
    WHERE Name = :POLICY_NAME AND BillingTreatmentSelection = 'Default' LIMIT 1
];
BillingPolicy pol = pols.isEmpty() ? null : pols[0];
if (pol == null) {
    pol = new BillingPolicy(Name = POLICY_NAME, Status = 'Draft', BillingTreatmentSelection = 'Default');
    insert pol;
}

List<BillingTreatment> trts = [
    SELECT Id, Status FROM BillingTreatment
    WHERE Name = :TREATMENT_NAME AND BillingPolicyId = :pol.Id LIMIT 1
];
BillingTreatment trt = trts.isEmpty() ? null : trts[0];
if (trt == null) {
    trt = new BillingTreatment(
        Name = TREATMENT_NAME,
        Status = 'Draft',
        BillingPolicyId = pol.Id,
        IsMilestoneBilling = true,
        CanChangeBillingFrequency = true,
        ExcludeFromBilling = 'No',
        CurrencyIsoCode = 'USD'
    );
    insert trt;
}

Map<String, BillingTreatmentItem> itemsByName = new Map<String, BillingTreatmentItem>();
for (BillingTreatmentItem i : [SELECT Id, Name, Status FROM BillingTreatmentItem WHERE BillingTreatmentId = :trt.Id]) {
    itemsByName.put(i.Name, i);
}
List<BillingTreatmentItem> toInsert = new List<BillingTreatmentItem>();
if (!itemsByName.containsKey('Project Deposit')) {
    toInsert.add(new BillingTreatmentItem(
        Name = 'Project Deposit', BillingTreatmentId = trt.Id, Status = 'Draft',
        ProcessingOrder = 1, Type = 'Percentage', Percentage = 20,
        Description = '20% project deposit, billed on each work order at signing',
        BillingType = 'None', Sequencing = 'None', Controller = 'None', Handling0Amount = 'None',
        MilestoneType = 'Date', MilestoneStartDate = 'OrderProductActivation',
        MilestoneStartDateOffset = 0, MilestoneStartDateOffsetUnit = 'Days'
    ));
}
if (!itemsByName.containsKey('Project Completion')) {
    toInsert.add(new BillingTreatmentItem(
        Name = 'Project Completion', BillingTreatmentId = trt.Id, Status = 'Draft',
        ProcessingOrder = 2, Type = 'Percentage', Percentage = 80,
        Description = '80% balance, billed when the crew closes out the work order',
        BillingType = 'None', Sequencing = 'None', Controller = 'None', Handling0Amount = 'None',
        MilestoneType = 'Event'
    ));
}
if (!toInsert.isEmpty()) {
    insert toInsert;
}

List<BillingTreatmentItem> draftItems = [
    SELECT Id, Status FROM BillingTreatmentItem WHERE BillingTreatmentId = :trt.Id AND Status = 'Draft'
];
for (BillingTreatmentItem i : draftItems) { i.Status = 'Active'; }
if (!draftItems.isEmpty()) { update draftItems; }

if (trt.Status != 'Active') {
    trt.Status = 'Active';
    update trt;
}
if (pol.Status != 'Active' || pol.DefaultBillingTreatmentId != trt.Id) {
    pol.DefaultBillingTreatmentId = trt.Id;
    pol.Status = 'Active';
    update pol;
}
System.debug('POLICY_ID=' + pol.Id);
System.debug('TREATMENT_ID=' + trt.Id);
