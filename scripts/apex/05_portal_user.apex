// Portal login for the demo customer. Safe to rerun: skips a contact that already has a user.
Contact c = [SELECT Id, FirstName, LastName, Email FROM Contact
             WHERE Account.Name = 'Henderson Residence' AND LastName = 'Henderson' LIMIT 1];
List<User> existing = [SELECT Id, Username FROM User WHERE ContactId = :c.Id];
if (!existing.isEmpty()) {
    System.debug('PORTAL_USER|exists|' + existing[0].Id + '|' + existing[0].Username);
    return;
}
Profile p = [SELECT Id FROM Profile WHERE Name = 'Customer Community Plus User' LIMIT 1];
String orgSuffix = UserInfo.getOrganizationId().substring(10, 15).toLowerCase();
User u = new User(
    ContactId = c.Id, ProfileId = p.Id,
    FirstName = c.FirstName, LastName = c.LastName, Alias = 'mhender',
    Email = c.Email, Username = 'mark.henderson.' + orgSuffix + '@example.org',
    CommunityNickname = 'markhenderson' + orgSuffix,
    TimeZoneSidKey = 'America/Chicago', LocaleSidKey = 'en_US',
    LanguageLocaleKey = 'en_US', EmailEncodingKey = 'UTF-8');
insert u;
System.debug('PORTAL_USER|created|' + u.Id + '|' + u.Username);
