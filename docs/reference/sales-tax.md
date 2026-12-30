---
title: Sales tax
summary: How sales tax is added at the rate for the customer's service address, how the rate is found and kept current, how approved out-of-area addresses are treated, and how collected tax is tracked until remitted.
audience: [owner, developer]
visibility: internal
status: current
updated: 2026-12-30
tags: [sales-tax, tennessee, georgia, compliance]
related: [docs/decisions/0173-a-weekly-tax-rate-check-that-tells-an-unavailable-source-from-a-change.md, docs/decisions/0140-push-notifications-in-the-control-app.md, docs/decisions/0090-tax-rates-from-the-state-boundaries.md, docs/decisions/0091-google-calls-counted-capped-and-cached.md, docs/decisions/0092-google-fallback-and-locations-set-by-hand.md, docs/operations/addresses-and-sales-tax.md, docs/decisions/0059-quoted-price-is-price-of-record.md, data/service-area.yaml, docs/decisions/0025-sales-tax-by-service-address.md, docs/decisions/0037-approved-out-of-area-addresses.md, docs/reference/bookkeeping-gnucash.md]
---

# Sales tax

Sales tax is added on top of the final price at the rate for the customer's service address. It appears as its own line on the estimate and on the receipt, which is also the invoice. This is the owner's decision. Since Phase 3, Step 1, every quote issued with a service address carries the tax line, and the control app shows it on each job; the receipt page shows it with the jurisdiction and the rate (Phase 6, Step 3, [decision 0190](../decisions/0190-receipts-sent-by-hand-from-one-page.md)). The remittance reports come in a later step. This page is not tax advice.

## Tennessee rates

Tennessee charges 7% statewide, and local governments add up to 2.75%. The state's data on 2026-11-06 listed local rates of 2.75% in Bradley, McMinn and Polk counties and their cities, 2.25% in Hamilton County and all its cities (Chattanooga included, 9.25% combined), and 2% in Meigs County. The system does not rely on these figures: it loads the state's own data, described below. The 7% state rate is in [data/service-area.yaml](../../data/service-area.yaml).

## Verified addresses

Every address records its parts, its map coordinates, its county and how it was verified ([decision 0090](../decisions/0090-tax-rates-from-the-state-boundaries.md)):

- **Google place.** A website address arrives as the Google place ID the customer picked. The server looks the place up itself with its own key and takes the parts, coordinates and county from Google's answer. Coordinates sent from a browser are never trusted.
- **Census geocoder.** An address the owner types in the control app is checked with the Census Bureau's free geocoder when it is saved.
- **Google address search.** The Census map lacks streets in newly built neighborhoods. When the geocoder finds no match, the server asks Google's Text Search for the address, then looks up its best match with Place Details, asking only for address components, formatted address and location. The match is used only if its house number, street and ZIP code agree with the typed address, after both are written the same way ("Road" as "Rd", "Southeast" as "SE", any unit dropped). Otherwise the address stays unmatched. The owner's spelling is kept; Google gives the coordinates and county. Both calls count against Google's daily caps ([decision 0092](../decisions/0092-google-fallback-and-locations-set-by-hand.md)).
- **Location set by hand.** For an address neither finds, the owner pastes its latitude and longitude from Google Maps. The address is marked "Location set by hand" and records who set it; the change history records it too.

An address that none of these verifies is not saved. Whichever way it is verified, the tax comes from its location and the Tennessee boundaries (below), which also give its county.

Changing the street, unit, city, state or ZIP code of a verified address clears its verification, so it is checked again. `python manage.py verify_addresses` checks every existing customer address the same way and reports how each matched: by Census, by Google or set by hand. See [../operations/addresses-and-sales-tax.md](../operations/addresses-and-sales-tax.md).

## Finding the rate for a service address

1. A Tennessee address's coordinates are matched against the Tennessee Department of Revenue's tax rate boundaries to find its city, or its county's unincorporated area, and that area's rate. Each city is cut out of its county's area, so a point is in only one.
2. If an address will not match, or has no coordinates, it takes its county's rate and is flagged for the owner to check before the receipt is sent. The flag shows on the customer's address, on the job and on the control app's Sales tax screen.
3. An address outside Tennessee takes its state's per-state rate (below).

The tax is worked out on the taxable amount at the approved rate in effect on the day of service: the state tax and the local tax are each rounded to the cent, an exact half cent up. The quote stores the taxable amount, the state and local rates, each tax, the jurisdiction and the flag. A job's own tax isn't stored; it is worked out each time from its lines, address and day.

**A total typed after tax** ([decision 0177](../decisions/0177-move-and-reprice.md)). On Reprice, a price can be typed with the tax included. The price before tax is the lowest one whose total reaches it. The two taxes round separately, so about 1 whole-dollar total in 11 has no exact price: the price is then a cent under, and the local tax takes the cent. At 7% + 2.75%, $152.00 is $138.49 + $13.51. The job keeps the total typed, and the cent counts only while the price and its tax come to exactly a cent less. Once a line, the address or the day changes, the tax is the rate's again.

**A job paid by a Full service gift card** ([decision 0199](../decisions/0199-gift-cards-for-a-service.md)). The card's amount was worked out with tax at the highest approved rate in the service area's counties. On the job, the lines it covers and their tax, at the job's own rate, come to exactly that amount: the price is the amount divided by one plus the combined rate, rounded to the cent, and the tax is the rest. The other lines are taxed as usual. The covered lines' price and tax are stored with the payment. A job whose address has no rate on file can't be covered until it is verified.

The control app's booking form shows the tax line as soon as a service address is picked. On the website, the estimate card will show it once the address is entered; before that it says the estimate is before sales tax.

## Keeping rates current

The state publishes its rate boundaries as a map service, updated quarterly, with each area's local rate. Changes normally take effect on the first day of a quarter.

- `python manage.py import_tax_rates` loads, for the five counties, every city's and unincorporated area's rate and boundary, and for every other Tennessee county its county rate without a boundary, so an approved out-of-area Tennessee address can take its county's rate. A jurisdiction's first rate is approved as it is loaded. Run it by hand at setup and when the check reports a new area. It stops with the reason when the source is unavailable.
- **The weekly check.** `dixie-tax-rate-check.timer` runs `import_tax_rates --check` every Monday at 5:15 AM ([decision 0173](../decisions/0173-a-weekly-tax-rate-check-that-tells-an-unavailable-source-from-a-change.md)). It never changes a rate in use, a boundary or a jurisdiction. It ends one of two ways:
  - **Rate differs.** The comparison is completed and any changed rate is stored to wait for the owner's approval, as an action item on **Alerts** (below). An area the import has not loaded is listed in the check's summary.
  - **Source unavailable.** The state's service is missing or unreachable, or its layer or fields are not what the settings expect. The check compares nothing, and logs the reason as a warning. This is not urgent: the stored, approved rates keep being used.
- **Its Healthchecks alert.** The check pings Healthchecks only after a completed comparison, whatever it found. The check's period and grace time are 7 days each, so the owner gets an email only after about two weeks without a completed comparison ([../operations/monitoring.md](../operations/monitoring.md)).
- **Where the rates come from is a setting.** The service's address, the layer or table number and the names of its four fields (the area's code, county, city and local rate) are the `TAX_RATES_*` settings in `.env`, each defaulting to today's service ([configuration.md](configuration.md#the-states-sales-tax-rate-service)). `python manage.py tax_rate_source` tests them: it prints the layer and fields it found and each area in the five counties with its local rate, then "Tax rate source: OK" or the reason it is unavailable. It changes nothing.
- **Approving a change.** On the Sales tax screen, a manager approves a waiting rate with the date it takes effect, or rejects it. The rate before it ends the day before. A waiting rate is never used, and a rejected one is not flagged again.
- Each job is taxed at the rate in effect for its address on the day of service. If a rate changes after a job is booked, the new rate applies to its receipt, and the approval message counts the booked jobs it affects. The price before tax never changes ([decision 0059](../decisions/0059-quoted-price-is-price-of-record.md)). A new rate waiting for approval notifies everyone who has push notifications on, as an action item on **Alerts** (decision 0140); the notification says only that a new rate is waiting.

## Approved out-of-area addresses

The owner can mark any address outside the five counties as an exception. Today that is one customer just over the state line in Cohutta, Georgia, where the service is performed.

- The address passes the service-area check, can book online and gets normal drive times.
- It is charged no Tennessee tax, because the work happens in Georgia.
- Georgia generally does not tax detailing labor (Georgia letter ruling LR SUT-2019-11, on car wash charges), so its rate is kept as a per-state setting at 0%. The import seeds it from [data/service-area.yaml](../../data/service-area.yaml); after that a manager changes it on the Sales tax screen, with the date a new rate takes effect.
- The owner is to confirm both points with the accountant, and ask whether Georgia work creates a Georgia income tax filing.

## The sourcing rule is one setting

Charging the service address's rate is the owner's decision. The state's guidance for in-state sellers describes the business-location rate for shipped goods, and how it treats mobile services could not be confirmed. The rule is therefore a single setting, "Tax sourcing" on the control app's **More → Locations** screen, in case the accountant ever advises the business-location rate instead. With the business-location rule, every job takes the home base's rate.

## Tracking tax until it is remitted

- Every quote stores the taxable amount, state tax, local tax and jurisdiction. A job's tax is worked out from its lines, its address and its day, and the job's screen, its receipt and its email all use that one figure.
- Tips are kept out of the taxable amount, and promotions reduce it. Tips are recorded on payments, never as priced lines, so they never reach the taxable amount; promotion lines take their discount off it.
- The control app will show tax collected and not yet remitted, and a report per filing period broken down by jurisdiction (Phase 6).
- Tax never counts as income. It posts to Liabilities:Sales Tax Payable in GnuCash and clears when the owner remits it. See [bookkeeping-gnucash.md](bookkeeping-gnucash.md).

## Sources

- [Tennessee local sales tax](https://www.tn.gov/revenue/taxes/sales-and-use-tax/local-sales-tax.html) and the [state boundary map service](https://tnmap.tn.gov/arcgis/rest/services/COMMUNITY/REVENUE_TAX_RATE_BOUNDARIES/MapServer)
- [SUT-29 on in-state sellers](https://revenue.support.tn.gov/hc/en-us/articles/360058174652-SUT-29-Online-Sales-by-In-State-Sellers)
- [Georgia letter ruling LR SUT-2019-11](https://ezel.ai/tax-rulings/ga/lr-sut-2019-11-car-wash-service)
