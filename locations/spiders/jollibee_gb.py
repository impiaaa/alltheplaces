import json
import re

from scrapy.linkextractors import LinkExtractor
from scrapy.spiders import CrawlSpider, Rule

from locations.categories import Categories, apply_category
from locations.hours import OpeningHours
from locations.items import Feature


class JollibeeGBSpider(CrawlSpider):
    name = "jollibee_gb"
    item_attributes = {
        "brand": "Jollibee",
        "brand_wikidata": "Q37614",
    }
    allowed_domains = ["www.jollibee.uk"]
    start_urls = ["https://www.jollibee.uk/findus"]
    rules = [
        Rule(
            LinkExtractor(restrict_text="VIEW MORE"),
            callback="parse",
        ),
    ]

    def parse(self, response):
        map_data = json.loads(response.xpath("//@data-context").get())
        item = Feature(
            lat=map_data["location"]["markerLat"],
            lon=map_data["location"]["markerLng"],
            street_address=map_data["location"].get("addressLine1"),
        )
        item["branch"] = response.xpath("//h2/text()").get()
        item["addr_full"] = response.xpath("//meta[@itemprop='description']/@content").get()

        texts = [
            "\n".join(text.xpath(".//text()").getall()).strip()
            for text in response.xpath("//p[@class='sqsrte-large' and @style='white-space:pre-wrap;']")
        ]
        item["phone"] = [text for text in texts if re.match(r"^[\s\d]+$", text)][0]

        try:
            i = texts.index("Opening Hours:")
        except ValueError:
            pass
        else:
            oh = OpeningHours()
            oh.add_ranges_from_string(texts[i + 1])
            item["opening_hours"] = oh

        item["website"] = item["ref"] = response.url
        apply_category(Categories.FAST_FOOD, item)
        yield item
