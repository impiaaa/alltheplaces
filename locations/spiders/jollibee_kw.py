from typing import Iterable

from scrapy.http import Response

from locations.categories import Categories, apply_category
from locations.structured_data_spider import StructuredDataSpider


class JollibeeKWSpider(StructuredDataSpider):
    name = "jollibee_kw"
    item_attributes = {
        "brand": "Jollibee",
        "brand_wikidata": "Q37614",
    }
    allowed_domains = ["www.jollibeekw.com"]
    start_urls = ["https://www.jollibeekw.com/ar/select-branch"]
    convert_microdata = False
    name_is_branch = True
    time_format = "%H:%M:%S"
    search_for_image = False

    def iter_linked_data(self, response: Response) -> Iterable[dict]:
        for data in super().iter_linked_data(response):
            for sub in data["subOrganization"]:
                yield sub

    def post_process_item(self, item, response, ld_data, **kwargs):
        item["branch"] = item["branch"].removeprefix("Jollibee ").removeprefix("جوليبي")
        apply_category(Categories.FAST_FOOD, item)
        yield item
