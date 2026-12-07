from scrapy.linkextractors import LinkExtractor
from scrapy.spiders import CrawlSpider, Rule

from locations.categories import Categories, apply_category
from locations.structured_data_spider import StructuredDataSpider


class JollibeeITSpider(CrawlSpider, StructuredDataSpider):
    name = "jollibee_it"
    item_attributes = {
        "brand": "Jollibee",
        "brand_wikidata": "Q37614",
    }
    allowed_domains = ["www.jollibee.it"]
    start_urls = ["https://www.jollibee.it/i-nostri-negozi"]
    rules = [
        Rule(
            LinkExtractor(restrict_text="SCOPRI DI PIÙ"),
            callback="parse",
        ),
    ]
    search_for_facebook = False

    def post_process_item(self, item, response, ld_data, **kwargs):
        apply_category(Categories.FAST_FOOD, item)
        yield item
