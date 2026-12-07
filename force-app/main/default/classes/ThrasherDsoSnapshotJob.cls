public with sharing class ThrasherDsoSnapshotJob implements Schedulable {
    public static final String JOB_NAME = 'Thrasher weekly DSO snapshot';
    public static final String CRON = '0 0 6 ? * MON';

    public void execute(SchedulableContext ctx) {
        ThrasherInsightsController.captureWeek();
    }

    public static Id scheduleWeekly() {
        for (CronTrigger ct : [SELECT Id FROM CronTrigger WHERE CronJobDetail.Name = :JOB_NAME]) {
            System.abortJob(ct.Id);
        }
        return System.schedule(JOB_NAME, CRON, new ThrasherDsoSnapshotJob());
    }
}
