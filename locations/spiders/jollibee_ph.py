from scrapy import Request, Spider

from locations.categories import Categories, Extras, apply_category, apply_yes_no
from locations.dict_parser import DictParser
from locations.hours import OpeningHours


class JollibeePHSpider(Spider):
    name = "jollibee_ph"
    item_attributes = {
        "brand": "Jollibee",
        "brand_wikidata": "Q37614",
    }
    start_urls = ["https://www.jollibee.com.ph/stores/map-data"]
    locations_key = "stores"

    def parse(self, response):
        for store in response.json()["stores"]:
            yield Request(response.urljoin(store["url"]), self.parse_store, cb_kwargs={"store": store})

    def parse_store(self, response, store):
        item = DictParser.parse(store)
        item["website"] = response.url
        item["branch"] = item.pop("name").removeprefix("JOLLIBEE ")

        details = self.get_store_data(response)
        item["phone"] = details.get("phone")
        item["addr_full"] = details["location"]
        item["opening_hours"] = details["opening-hours"]

        order_types = set(details["order-types"])
        apply_yes_no(Extras.DELIVERY, item, "Delivery" in order_types)
        apply_yes_no(Extras.DRIVE_THROUGH, item, "Drive-thru" in order_types)
        apply_yes_no(Extras.INDOOR_SEATING, item, "Dine-in" in order_types)

        apply_category(Categories.FAST_FOOD, item)
        yield item

    def get_store_data(self, response):
        store_data = {}
        for field in response.css(".field"):
            classes = field.xpath("@class").get().split()
            field_attrs = dict(c.removeprefix("field--").split("-", 1) for c in classes if c.startswith("field--"))
            if field_attrs["type"] == "email":
                continue
            elif field_attrs["type"] == "link":
                value = field.xpath(".//@href").get()
            elif field_attrs["type"] == "office-hours":
                value = OpeningHours()
                for row in field.xpath(".//*[@class='office-hours__item']"):
                    day = row.xpath(".//*[@class='office-hours__item-label']//text()").get()
                    hours = row.xpath(".//*[@class='office-hours__item-slots']//text()").get()
                    if hours == "Open 24 hours":
                        hours = "00:00-23:59"
                    value.add_ranges_from_string(f"{day} {hours}")
            elif "field__item" in classes:
                value = field.xpath(".//text()").get()
            else:
                value = field.css(".field__item::text").getall()
            store_data[field_attrs["name"].removeprefix("field-")] = value
        return store_data
