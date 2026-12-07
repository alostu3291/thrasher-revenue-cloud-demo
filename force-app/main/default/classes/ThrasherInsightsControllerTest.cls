// Reads the seeded demo jobs, so it needs the org's billing records.
@IsTest(SeeAllData=true)
private class ThrasherInsightsControllerTest {

    @IsTest
    static void summarisesTheDemoJob() {
        ThrasherInsightsController.JobSummary js = ThrasherInsightsController.getJobSummary(null);
        System.assert(js.hasJob, 'Henderson Residence should have an activated job');
        System.assert(!js.scopes.isEmpty());
        Decimal contract = 0;
        for (ThrasherInsightsController.Scope s : js.scopes) {
            contract += s.contract;
            System.assert(s.dueNow >= 0, 'nothing is due before it is invoiced');
        }
        System.assertEquals(contract, js.contract);
        System.assertEquals(js.contract - js.paid, js.owes);
        System.assertEquals(ThrasherInsightsController.STAGES[js.stageIndex], js.stage);
    }

    @IsTest
    static void cfoMetricsAreConsistent() {
        ThrasherInsightsController.CfoMetrics m = ThrasherInsightsController.getCfoMetrics(12);
        Decimal aged = 0;
        for (ThrasherInsightsController.Bucket b : m.aging) { aged += b.amount; }
        System.assertEquals(m.openAr, aged, 'aging buckets must add up to open AR');
        System.assert(m.pastDue <= m.openAr);
        System.assertEquals((m.openAr * 12 / 100 / 12).setScale(2), m.monthlyCostOfAr);
    }

    @IsTest
    static void refusesToPayAnInvoiceWithNothingOpen() {
        Invoice paid = [SELECT Id FROM Invoice WHERE Status = 'Posted' AND Balance = 0
                        AND BillingAccount.Name = 'Henderson Residence' LIMIT 1];
        try {
            ThrasherInsightsController.payInvoice(null, paid.Id, 10);
            System.assert(false, 'expected a refusal');
        } catch (AuraHandledException e) {
            System.assert(true);
        }
    }
}
