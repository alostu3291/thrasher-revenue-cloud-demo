// Thrasher sales catalog: one category per product Family, each Thrasher product in its
// family's category. Idempotent: catalog and categories upsert by Code, assignments are added
// only when missing. Afterwards rebuild the catalog search index
// (POST connect/pcm/index/deploy) so quotes can browse and search the catalog.
final String CATALOG_CODE = 'CAT-THR';
// Family value -> category code, in browse order.
final List<List<String>> CATEGORIES = new List<List<String>>{
    new List<String>{'Foundation Repair', 'PC-THR-FOUNDATION'},
    new List<String>{'Basement Waterproofing', 'PC-THR-WATERPROOFING'},
    new List<String>{'Concrete Lifting', 'PC-THR-CONCRETE'},
    new List<String>{'Care Club', 'PC-THR-CARECLUB'}
};

List<ProductCatalog> cats = [SELECT Id FROM ProductCatalog WHERE Code = :CATALOG_CODE];
ProductCatalog catalog = cats.isEmpty() ? new ProductCatalog() : cats[0];
catalog.Name = 'Thrasher Home Services';
catalog.Code = CATALOG_CODE;
catalog.CatalogType = 'Sales';
catalog.Description = 'Foundation repair, basement waterproofing, concrete lifting and the Care Club.';
upsert catalog;

Set<String> codes = new Set<String>();
for (List<String> c : CATEGORIES) { codes.add(c[1]); }
Map<String, ProductCategory> byCode = new Map<String, ProductCategory>();
for (ProductCategory pc : [SELECT Id, Code FROM ProductCategory WHERE Code IN :codes]) { byCode.put(pc.Code, pc); }
List<ProductCategory> upserts = new List<ProductCategory>();
for (Integer i = 0; i < CATEGORIES.size(); i++) {
    ProductCategory pc = byCode.containsKey(CATEGORIES[i][1]) ? byCode.get(CATEGORIES[i][1]) : new ProductCategory();
    pc.Name = CATEGORIES[i][0];
    pc.Code = CATEGORIES[i][1];
    if (pc.Id == null) { pc.CatalogId = catalog.Id; }
    pc.SortOrder = i + 1;
    pc.IsNavigational = true;
    upserts.add(pc);
}
upsert upserts;

Map<String, Id> categoryByFamily = new Map<String, Id>();
for (Integer i = 0; i < CATEGORIES.size(); i++) { categoryByFamily.put(CATEGORIES[i][0], upserts[i].Id); }
Set<String> existing = new Set<String>();
for (ProductCategoryProduct a : [SELECT ProductId, ProductCategoryId FROM ProductCategoryProduct
                                 WHERE ProductCategoryId IN :categoryByFamily.values()]) {
    existing.add(a.ProductId + ':' + a.ProductCategoryId);
}
List<ProductCategoryProduct> adds = new List<ProductCategoryProduct>();
for (Product2 p : [SELECT Id, Family FROM Product2 WHERE StockKeepingUnit LIKE 'THR-%' AND IsActive = true]) {
    Id cat = categoryByFamily.get(p.Family);
    if (cat != null && !existing.contains(p.Id + ':' + cat)) {
        adds.add(new ProductCategoryProduct(ProductId = p.Id, ProductCategoryId = cat, IsPrimaryCategory = true));
    }
}
insert adds;
System.debug('THRASHER_CATALOG catalog=' + catalog.Id + ' categories=' + upserts.size() + ' newAssignments=' + adds.size());
