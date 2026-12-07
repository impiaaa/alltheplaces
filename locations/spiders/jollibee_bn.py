import scrapy

from locations.categories import Categories, Extras, apply_category, apply_yes_no
from locations.google_url import url_to_coords
from locations.hours import OpeningHours
from locations.items import Feature


class JollibeeBNSpider(scrapy.Spider):
    name = "jollibee_bn"
    start_urls = ["https://www.jollibee.com.bn/branches/"]
    item_attributes = {
        "brand": "Jollibee",
        "brand_wikidata": "Q37614",
    }

    def parse(self, response):
        for i, branch_item in enumerate(response.xpath("//div[starts-with(@class, 'branch-item')]")):
            item = Feature(ref=str(i))
            item["branch"] = branch_item.xpath(".//h4/text()").get().removesuffix(" Branch")
            item["addr_full"] = branch_item.xpath(".//p/text()").get()
            item["phone"] = branch_item.xpath(".//a[starts-with(@href, 'tel:')]/@href").get().removeprefix("tel:")

            oh = OpeningHours()
            for h in branch_item.xpath(".//p[text()='Business Hours']/../p[2]//text()").getall():
                oh.add_ranges_from_string(h)
            item["opening_hours"] = oh

            services = set(branch_item.xpath(".//p[text()='Services']/following-sibling::p/text()").getall())
            apply_yes_no(Extras.DRIVE_THROUGH, item, "Drive-Thru" in services or "Drive Thru" in services)
            apply_yes_no(Extras.TAKEAWAY, item, "Takeaway" in services)
            apply_yes_no(Extras.DELIVERY, item, "Jollibee Delivery" in services)
            apply_yes_no(Extras.INDOOR_SEATING, item, "Dine-in" in services)

            item["lat"], item["lon"] = url_to_coords(branch_item.xpath("//span[text()='Locate Branch']/../@href").get())

            apply_category(Categories.FAST_FOOD, item)
            yield item
