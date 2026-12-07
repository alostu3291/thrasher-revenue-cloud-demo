// Thrasher catalog and demo customer. Idempotent: upserts by SKU / name.
// Project scopes are One-Time products on the Thrasher 20/80 milestone policy,
// so each scope (one order product = one work order) gets its own milestone plan.
// Care Club is an Evergreen Monthly membership billed in advance.

final Map<String, String> PSM_BY_TYPE = new Map<String, String>();
for (ProductSellingModel m : [SELECT Id, Name FROM ProductSellingModel
                              WHERE Name IN ('One-Time', 'Evergreen Monthly') AND Status = 'Active']) {
    PSM_BY_TYPE.put(m.Name, m.Id);
}
Id projectPolicy = [SELECT Id FROM BillingPolicy WHERE Name = 'Thrasher Project Billing Policy' AND Status = 'Active' LIMIT 1].Id;
Id advancePolicy = [SELECT Id FROM BillingPolicy WHERE Name = 'Billing Policy - Advance' AND Status = 'Active' LIMIT 1].Id;
Id nonTaxable = [SELECT Id FROM TaxPolicy WHERE Name = 'Non Taxable Tax Policy' AND Status = 'Active' LIMIT 1].Id;
Id stdPb = [SELECT Id FROM Pricebook2 WHERE IsStandard = true LIMIT 1].Id;

// sku => name, family, price, selling model, policy, description
List<List<Object>> catalog = new List<List<Object>>{
    new List<Object>{'THR-PIER', 'Helical Pier Installation', 'Foundation Repair', 1450.00, 'One-Time', projectPolicy,
        'Supportworks helical pier, installed to load-bearing soil. Priced per pier.'},
    new List<Object>{'THR-WTRPRF', 'Basement Waterproofing System', 'Basement Waterproofing', 9800.00, 'One-Time', projectPolicy,
        'Interior drain tile, sump pump system and vapor barrier.'},
    new List<Object>{'THR-CONC', 'Concrete Lifting & Leveling', 'Concrete Lifting', 3200.00, 'One-Time', projectPolicy,
        'Polyurethane foam lifting for driveway, walkway and patio slabs.'},
    new List<Object>{'THR-CARE', 'Care Club Membership', 'Care Club', 11.99, 'Evergreen Monthly', advancePolicy,
        'Annual system inspection, sump service and priority scheduling. Billed monthly.'}
};

Set<String> skus = new Set<String>();
for (List<Object> row : catalog) { skus.add((String) row[0]); }
Map<String, Product2> bySku = new Map<String, Product2>();
for (Product2 p : [SELECT Id, StockKeepingUnit FROM Product2 WHERE StockKeepingUnit IN :skus]) {
    bySku.put(p.StockKeepingUnit, p);
}

List<Product2> upserts = new List<Product2>();
for (List<Object> row : catalog) {
    String sku = (String) row[0];
    Product2 p = bySku.containsKey(sku) ? bySku.get(sku) : new Product2();
    p.Name = (String) row[1];
    p.StockKeepingUnit = sku;
    p.ProductCode = sku;
    p.Family = (String) row[2];
    p.Description = (String) row[6];
    p.IsActive = true;
    p.IsAssetizable = true;
    p.BillingPolicyId = (Id) row[5];
    p.TaxPolicyId = nonTaxable;
    upserts.add(p);
}
upsert upserts;
for (Product2 p : upserts) { bySku.put(p.StockKeepingUnit, p); }

Set<Id> productIds = new Map<Id, Product2>(upserts).keySet();
Set<String> haveOption = new Set<String>();
for (ProductSellingModelOption o : [SELECT Product2Id, ProductSellingModelId FROM ProductSellingModelOption
                                    WHERE Product2Id IN :productIds]) {
    haveOption.add(o.Product2Id + ':' + o.ProductSellingModelId);
}
Map<String, PricebookEntry> pbeByKey = new Map<String, PricebookEntry>();
for (PricebookEntry e : [SELECT Id, Product2Id, ProductSellingModelId, UnitPrice, IsActive FROM PricebookEntry
                         WHERE Product2Id IN :productIds AND Pricebook2Id = :stdPb AND CurrencyIsoCode = 'USD']) {
    pbeByKey.put(e.Product2Id + ':' + e.ProductSellingModelId, e);
}

List<ProductSellingModelOption> options = new List<ProductSellingModelOption>();
List<PricebookEntry> pbes = new List<PricebookEntry>();
for (List<Object> row : catalog) {
    Product2 p = bySku.get((String) row[0]);
    Id psm = PSM_BY_TYPE.get((String) row[4]);
    String key = p.Id + ':' + psm;
    if (!haveOption.contains(key)) {
        options.add(new ProductSellingModelOption(Product2Id = p.Id, ProductSellingModelId = psm, IsDefault = true));
    }
    PricebookEntry e = pbeByKey.get(key);
    if (e == null) {
        pbes.add(new PricebookEntry(Pricebook2Id = stdPb, Product2Id = p.Id, ProductSellingModelId = psm,
            UnitPrice = (Decimal) row[3], IsActive = true, CurrencyIsoCode = 'USD'));
    } else if (e.UnitPrice != (Decimal) row[3] || !e.IsActive) {
        e.UnitPrice = (Decimal) row[3];
        e.IsActive = true;
        pbes.add(e);
    }
}
if (!options.isEmpty()) { insert options; }
if (!pbes.isEmpty()) { upsert pbes; }

// Demo customer: a homeowner in Omaha.
final String ACCOUNT_NAME = 'Henderson Residence';
List<Account> accts = [SELECT Id FROM Account WHERE Name = :ACCOUNT_NAME LIMIT 1];
Account a = accts.isEmpty() ? new Account(Name = ACCOUNT_NAME) : accts[0];
a.CurrencyIsoCode = 'USD';
a.Phone = '(402) 555-0142';
a.BillingStreet = '4817 Leavenworth St';
a.BillingCity = 'Omaha';
a.BillingState = 'NE';
a.BillingPostalCode = '68106';
a.BillingCountry = 'United States';
a.ShippingStreet = a.BillingStreet;
a.ShippingCity = a.BillingCity;
a.ShippingState = a.BillingState;
a.ShippingPostalCode = a.BillingPostalCode;
a.ShippingCountry = a.BillingCountry;
upsert a;

List<Contact> cons = [SELECT Id FROM Contact WHERE AccountId = :a.Id AND LastName = 'Henderson' LIMIT 1];
Contact c = cons.isEmpty() ? new Contact(AccountId = a.Id, LastName = 'Henderson') : cons[0];
c.FirstName = 'Mark';
c.Email = 'mark.henderson@example.com';
c.Phone = a.Phone;
c.MailingStreet = a.BillingStreet;
c.MailingCity = a.BillingCity;
c.MailingState = a.BillingState;
c.MailingPostalCode = a.BillingPostalCode;
c.MailingCountry = a.BillingCountry;
upsert c;

for (Product2 p : upserts) { System.debug('PRODUCT ' + p.StockKeepingUnit + '=' + p.Id); }
System.debug('ACCOUNT_ID=' + a.Id);
System.debug('CONTACT_ID=' + c.Id);
