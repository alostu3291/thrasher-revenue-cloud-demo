// Homeowner accounts for the seeded portfolio (CFO dashboard history). Idempotent by name.
List<List<String>> rows = new List<List<String>>{
    // name, first, last, street, city, state, zip
    new List<String>{'Patel Residence', 'Priya', 'Patel', '2211 S 48th St', 'Lincoln', 'NE', '68506'},
    new List<String>{'Nguyen Residence', 'Linh', 'Nguyen', '9034 Blondo St', 'Omaha', 'NE', '68134'},
    new List<String>{'Garcia Residence', 'Daniel', 'Garcia', '415 Franklin Ave', 'Council Bluffs', 'IA', '51503'},
    new List<String>{'Olson Residence', 'Karen', 'Olson', '3720 Ingersoll Ave', 'Des Moines', 'IA', '50312'},
    new List<String>{'Brooks Residence', 'Marcus', 'Brooks', '6610 W 79th St', 'Overland Park', 'KS', '66204'},
    new List<String>{'Miller Residence', 'Jenna', 'Miller', '1508 N 132nd Ave', 'Omaha', 'NE', '68154'},
    new List<String>{'Schmidt Residence', 'Tom', 'Schmidt', '820 Jackson St', 'Sioux City', 'IA', '51101'},
    new List<String>{'Anderson Residence', 'Erik', 'Anderson', '5302 Pacific St', 'Omaha', 'NE', '68106'}
};
Set<String> names = new Set<String>();
for (List<String> r : rows) { names.add(r[0]); }
Map<String, Account> byName = new Map<String, Account>();
for (Account a : [SELECT Id, Name FROM Account WHERE Name IN :names]) { byName.put(a.Name, a); }
List<Account> accts = new List<Account>();
for (List<String> r : rows) {
    Account a = byName.containsKey(r[0]) ? byName.get(r[0]) : new Account(Name = r[0]);
    a.CurrencyIsoCode = 'USD';
    a.BillingStreet = r[3]; a.BillingCity = r[4]; a.BillingState = r[5]; a.BillingPostalCode = r[6];
    a.BillingCountry = 'United States';
    a.ShippingStreet = r[3]; a.ShippingCity = r[4]; a.ShippingState = r[5]; a.ShippingPostalCode = r[6];
    a.ShippingCountry = 'United States';
    accts.add(a);
}
upsert accts;
Map<Id, Contact> contactByAccount = new Map<Id, Contact>();
for (Contact c : [SELECT Id, AccountId FROM Contact WHERE AccountId IN :accts]) { contactByAccount.put(c.AccountId, c); }
List<Contact> cons = new List<Contact>();
for (Integer i = 0; i < rows.size(); i++) {
    Account a = accts[i];
    if (contactByAccount.containsKey(a.Id)) { continue; }
    List<String> r = rows[i];
    cons.add(new Contact(AccountId = a.Id, FirstName = r[1], LastName = r[2],
        Email = r[1].toLowerCase() + '.' + r[2].toLowerCase() + '@example.com',
        MailingStreet = r[3], MailingCity = r[4], MailingState = r[5], MailingPostalCode = r[6],
        MailingCountry = 'United States'));
}
if (!cons.isEmpty()) { insert cons; }
System.debug('ACCOUNTS=' + accts.size() + ' NEW_CONTACTS=' + cons.size());
