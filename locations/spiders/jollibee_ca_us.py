import json
import re
from urllib.parse import unquote

from scrapy.spiders import SitemapSpider

from locations.hours import OpeningHours
from locations.structured_data_spider import StructuredDataSpider
from locations.categories import Categories, Extras, PaymentMethods, apply_category, apply_yes_no


class JollibeeCAUSSpider(SitemapSpider, StructuredDataSpider):
    name = "jollibee_ca_us"
    item_attributes = {
        "brand": "Jollibee",
        "brand_wikidata": "Q37614",
    }
    sitemap_urls = ["https://locations.jollibeefoods.com/sitemap.xml"]
    sitemap_rules = [
        (r"/(?P<country>[a-z]+)/(?P<state>[a-z]+)/(?P<city>[a-z-]+)/(?P<addr>[a-z0-9.()-]+)$", "parse")
    ]
    search_for_facebook = False
    search_for_twitter = False

    def post_process_item(self, item, response, ld_data, **kwargs):
        item["image"] = ld_data["department"]["image"]
        item["phone"] = ld_data["department"]["telephone"]

        key = 'decodeURIComponent("'
        js = response.xpath(f"//script[contains(text(), '{key}')]/text()").get()
        start = js.find(key) + len(key)
        end = js.find('")', start)
        page_data = json.loads(unquote(js[start:end]))["document"]

        item["branch"] = page_data.get("geomodifier")
        item["unit"] = page_data["address"].get("line2")
        if hours := page_data.get("hours"):
            item["opening_hours"] = self.parse_opening_hours(hours)
        if delivery_hours := page_data.get("deliveryHours"):
            item["extras"]["opening_hours:delivery"] = self.parse_opening_hours(delivery_hours).as_opening_hours()
        if takeout_hours := page_data.get("takeoutHours"):
            item["extras"]["opening_hours:takeaway"] = self.parse_opening_hours(takeout_hours).as_opening_hours()

        item["extras"]["website:orders"] = response.xpath(
            "//a[substring(@href, string-length(@href) - 6) = '/pickup']/@href"
        ).get()
        item["extras"]["website:booking"] = response.xpath(
            "//a[starts-with(@href, 'http://jollibeecatering.olo.com/')]/@href"
        ).get()

        apply_category(Categories.FAST_FOOD, item)

        yield item

    def parse_opening_hours(self, hours):
        oh = OpeningHours()
        for day, day_hours in hours.items():
            if day != "holidayHours":
                for interval in day_hours["openIntervals"]:
                    oh.add_range(day, interval["start"], interval["end"])
        return oh

    def extract_amenity_features(self, item, selector, ld_item):
        for feature in ld_item.get("amenityFeature", []):
            feature_name = re.sub(r"[\W_]+", " ", feature["name"].casefold())
            if feature_name == "catering":
                apply_category(Categories.CRAFT_CATERER, item)
            elif feature_name not in ("online ordering",):
                tag = {
                    "delivery": Extras.DELIVERY,
                    "dine in": Extras.INDOOR_SEATING,
                    "drive thru": Extras.DRIVE_THROUGH,
                    "gift card accepted": PaymentMethods.GIFT_CARD,
                    "mobile payments": PaymentMethods.CONTACTLESS,
                    "restrooms": Extras.TOILETS,
                    "take out": Extras.TAKEAWAY,
                    "wifi": Extras.WIFI,
                }[feature_name]
                apply_yes_no(tag, item, feature["value"] == "True", feature["value"] != "False")
