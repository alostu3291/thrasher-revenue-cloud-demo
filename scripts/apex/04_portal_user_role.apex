// A Customer Community Plus user needs its account's owner to have a role.
User me = [SELECT Id, UserRoleId FROM User WHERE Id = :UserInfo.getUserId()];
if (me.UserRoleId == null) {
    me.UserRoleId = [SELECT Id FROM UserRole WHERE DeveloperName = 'CEO' LIMIT 1].Id;
    update me;
}
System.debug('ROLE_OK');
