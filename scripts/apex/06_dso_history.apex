// Seed 12 weeks of mocked DSO history that trends down to today's real DSO, then capture
// this week from live data. Rerunnable: rows are keyed by week, and weeks already captured
// by the weekly job are left alone.
ThrasherInsightsController.CfoMetrics m = ThrasherInsightsController.getCfoMetrics(null);
Decimal current = m.dso;
Decimal daily = m.dailyBilling;
Decimal pastDueShare = m.openAr > 0 ? m.pastDue / m.openAr : 0.2;
Integer weeksBack = 12;
Decimal startDso = current + 22;
// Week-to-week wobble so the line looks measured rather than drawn.
List<Decimal> wobble = new List<Decimal>{ 0, 1.6, -1.1, 2.3, -0.6, 1.4, -1.8, 0.9, 1.2, -0.7, 0.8, -0.4, 0 };
Map<Integer, String> notes = new Map<Integer, String>{
    9 => 'Milestone billing live',
    6 => 'Portal Pay Now launched',
    3 => 'Completion invoices automated'
};

Date thisWeek = ThrasherInsightsController.weekOf(Date.today());
Set<String> captured = new Set<String>();
for (Thrasher_DSO_Snapshot__c s : [SELECT Week_Key__c FROM Thrasher_DSO_Snapshot__c WHERE Source__c = 'Captured']) {
    captured.add(s.Week_Key__c);
}

List<Thrasher_DSO_Snapshot__c> rows = new List<Thrasher_DSO_Snapshot__c>();
for (Integer k = weeksBack; k >= 1; k--) {
    Date wk = thisWeek.addDays(-7 * k);
    if (captured.contains(String.valueOf(wk))) { continue; }
    Double ratio = k;
    Double curve = 1.15;
    Decimal t = Decimal.valueOf(Math.pow(ratio / weeksBack, curve));
    Decimal dso = (current + (startDso - current) * t + wobble[k]).setScale(1);
    Decimal dayBill = (daily * (0.88 + 0.12 * (1 - t))).setScale(2);
    Decimal ar = (dso * dayBill).setScale(2);
    Decimal share = pastDueShare + (0.45 - pastDueShare) * t;
    rows.add(new Thrasher_DSO_Snapshot__c(
        Week_Of__c = wk,
        Week_Key__c = String.valueOf(wk),
        DSO__c = dso,
        Open_AR__c = ar,
        Past_Due__c = (ar * share).setScale(2),
        Daily_Billing__c = dayBill,
        Collected_30__c = (dayBill * 30 * (0.75 + 0.25 * (1 - t))).setScale(2),
        Source__c = 'Demo history',
        Note__c = notes.get(k)
    ));
}
upsert rows Week_Key__c;
Thrasher_DSO_Snapshot__c now = ThrasherInsightsController.captureWeek();
System.debug('DSO_SEED history=' + rows.size() + ' start=' + startDso + ' now=' + now.DSO__c);
