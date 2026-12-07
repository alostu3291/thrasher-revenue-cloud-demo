trigger ThrasherPortalRequestTrigger on Thrasher_Portal_Request__e (after insert) {
    ThrasherInsightsController.handleRequests(Trigger.new);
}
