// Slab (graduated) pricing for helical piers: each band of piers is priced at its own rate.
// The schedule stays inactive: on 264 tiers on an inactive schedule still price, and an
// active schedule refuses tier inserts and bound changes. Rerunnable.
final String SCHEDULE = 'Thrasher Pier Slab Pricing';
Product2 pier = [SELECT Id FROM Product2 WHERE Name = 'Helical Pier Installation' LIMIT 1];
Id psm = [SELECT ProductSellingModelId FROM PricebookEntry WHERE Product2Id = :pier.Id AND IsActive = true
          AND CurrencyIsoCode = 'USD' LIMIT 1].ProductSellingModelId;
Datetime effective = Datetime.newInstanceGmt(2026, 1, 1, 0, 0, 0);

List<PriceAdjustmentSchedule> found = [SELECT Id FROM PriceAdjustmentSchedule WHERE Name = :SCHEDULE LIMIT 1];
PriceAdjustmentSchedule pas = found.isEmpty()
    ? new PriceAdjustmentSchedule(Name = SCHEDULE, ScheduleType = 'Volume', AdjustmentMethod = 'Slab',
        IsActive = false, EffectiveFrom = effective, CurrencyIsoCode = 'USD',
        Description = 'Helical piers: 1-6 at list, 7-12 at 10% off, 13+ at 18% off. Each band priced at its own rate.')
    : found[0];
if (found.isEmpty()) { insert pas; }

delete [SELECT Id FROM PriceAdjustmentTier WHERE PriceAdjustmentScheduleId = :pas.Id];
List<List<Decimal>> bands = new List<List<Decimal>>{
    new List<Decimal>{ 1, 6, 0 },
    new List<Decimal>{ 7, 12, 10 },
    new List<Decimal>{ 13, null, 18 }
};
List<PriceAdjustmentTier> tiers = new List<PriceAdjustmentTier>();
for (List<Decimal> b : bands) {
    tiers.add(new PriceAdjustmentTier(PriceAdjustmentScheduleId = pas.Id, Product2Id = pier.Id,
        ProductSellingModelId = psm, LowerBound = b[0], UpperBound = b[1], TierType = 'AdjustmentPercentage',
        TierValue = b[2], EffectiveFrom = effective, CurrencyIsoCode = 'USD'));
}
insert tiers;
System.debug('PIER_SLAB schedule=' + pas.Id + ' tiers=' + tiers.size() + ' product=' + pier.Id + ' psm=' + psm);
