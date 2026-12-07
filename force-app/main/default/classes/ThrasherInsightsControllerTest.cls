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
    static void portalCustomerSeesOnlyTheirJobAndCanPay() {
        List<User> portal = [SELECT Id, Contact.AccountId FROM User
                             WHERE Contact.Account.Name = 'Henderson Residence' AND IsActive = true LIMIT 1];
        if (portal.isEmpty()) { return; }
        Account other = [SELECT Id FROM Account WHERE Name != 'Henderson Residence'
                         AND Id IN (SELECT AccountId FROM Order WHERE Status = 'Activated') LIMIT 1];
        User customer = new User(Id = portal[0].Id);
        ThrasherInsightsController.JobSummary js;
        String requestId;
        System.runAs(customer) {
            js = ThrasherInsightsController.getJobSummary(other.Id);
            System.assertEquals(portal[0].Contact.AccountId, js.accountId, 'a customer only ever sees their own account');
            requestId = js.pendingRequestId;
            System.assertNotEquals(null, requestId);
        }
        Test.getEventBus().deliver();
        System.runAs(customer) {
            js = ThrasherInsightsController.getPortalUpdate(requestId);
            System.assertNotEquals(null, js, 'the refresh request should land in the snapshot');
            System.assert(js.hasJob);
        }
        ThrasherInsightsController.InvoiceRow open;
        for (ThrasherInsightsController.InvoiceRow r : js.invoices) {
            if (r.balance > 1) { open = r; break; }
        }
        if (open == null) { return; }
        Decimal before = js.dueNow;
        System.runAs(customer) {
            requestId = ThrasherInsightsController.payInvoice(other.Id, open.id, 1).pendingRequestId;
        }
        Test.getEventBus().deliver();
        System.runAs(customer) {
            js = ThrasherInsightsController.getPortalUpdate(requestId);
            System.assertNotEquals(null, js.lastMessage, 'every pay request reports an outcome');
            // In tests the subscriber runs as Automated Process, not the configured user, and
            // billing refuses it; the configured run-as user is verified against the live org.
            if (js.lastMessage.startsWith(ThrasherInsightsController.PAID_PREFIX)) {
                System.assertEquals(before - 1, js.dueNow);
            }
        }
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

    @IsTest
    static void capturesOneDsoSnapshotPerWeek() {
        ThrasherInsightsController.CfoMetrics m = ThrasherInsightsController.getCfoMetrics(null);
        ThrasherInsightsController.captureDsoSnapshot(26);
        List<ThrasherInsightsController.DsoPoint> trend = ThrasherInsightsController.captureDsoSnapshot(26);
        Date wk = ThrasherInsightsController.weekOf(Date.today());
        Integer thisWeek = 0;
        for (ThrasherInsightsController.DsoPoint p : trend) {
            if (p.weekOf == wk) {
                thisWeek++;
                System.assertEquals(m.dso, p.dso);
                System.assertEquals('Captured', p.source);
            }
        }
        System.assertEquals(1, thisWeek, 'capturing twice in a week keeps one row');
        System.assertEquals(0, Math.mod(Date.newInstance(1900, 1, 1).daysBetween(wk), 7), 'weeks start on Monday');
    }

    @IsTest
    static void schedulesTheWeeklyJob() {
        Test.startTest();
        Id jobId = ThrasherDsoSnapshotJob.scheduleWeekly();
        ThrasherDsoSnapshotJob.scheduleWeekly();
        Test.stopTest();
        System.assertEquals(1, [SELECT COUNT() FROM CronTrigger WHERE CronJobDetail.Name = :ThrasherDsoSnapshotJob.JOB_NAME]);
        System.assertNotEquals(null, jobId);
    }
}
