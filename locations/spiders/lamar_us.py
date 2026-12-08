from typing import AsyncIterator, Iterable

from scrapy.http import JsonRequest, Request, TextResponse

from locations.categories import apply_category
from locations.items import Feature
from locations.json_blob_spider import JSONBlobSpider


class LamarUSSpider(JSONBlobSpider):
    name = "lamar_us"
    item_attributes = {"operator": "Lamar Advertising", "operator_wikidata": "Q3216588"}
    locations_key = "structures"

    async def start(self) -> AsyncIterator[JsonRequest | Request]:
        yield JsonRequest(
            "https://ib.lamar.com/service/api/Inventory/Filtered",
            data={
                "current": {
                    "points": [
                        # Bounding box of the contiguous US
                        {"lat": 50, "long": -70},
                        {"lat": 25, "long": -70},
                        {"lat": 25, "long": -125},
                        {"lat": 50, "long": -125},
                    ]
                },
                "exclusionShapes": [],
            },
        )

    def post_process_item(self, item: Feature, response: TextResponse, feature: dict) -> Iterable[Feature]:
        for panel_feature in feature["panels"]:
            panel_item = Feature(lat=item["lat"], lon=item["lon"])
            panel_item["ref"] = panel_feature["panelID"]
            apply_category(
                {
                    "bulletins": {"advertising": "billboard"},
                    "posters": {"advertising": "billboard"},
                    "digital": {"advertising": "screen"},
                    "jr posters": {"advertising": "billboard"},
                    "wallscapes": {"advertising": "tarp"},  # or wall_painting?
                    "benches": {"amenity": "bench", "advertising": "board"},
                    "shelters": {"amenity": "shelter", "advertising": "poster_box"},
                }[panel_feature["productType"].casefold()],
                panel_item,
            )
            panel_item["extras"]["direction"] = panel_feature["heading"]
            yield panel_item
