import json
import time
import urllib.parse
from collections import defaultdict

from scrapy import Spider
from scrapy.downloadermiddlewares.retry import get_retry_request
from scrapy.http import JsonRequest

from locations.categories import Categories, Extras, apply_category, apply_yes_no
from locations.dict_parser import DictParser
from locations.hours import DAYS, DAYS_3_LETTERS, OpeningHours
from locations.items import Feature

SOCKET_TYPES = {
    "CCS1": "type1_combo",
    "CCS2": "type2_combo",
    "CHAdeMO": "chademo",
    "CHAdeMO / Combo": "chademo",  # ???
    "Combo": "type1_combo",
    "DOMESTIC-E": "typee",
    "J1772": "type1",
    "Mennekes": "type2",
    "MennekesCOMBO": "type2_combo",
    "NACS - Adapter": "nacs",
    "NACS (Tesla)": "nacs",
    "Schuko": "schuko",
    "Type 1": "type1",
    "Type 2 Cable": "type2_cable",
    "Type 2 Socket": "type2",
    "Type 2": "type2_cable",
    "Type 3 Socket": "type3",
    "Type 3": "type3",
    "Type E": "typee",
    "Wall Outlet": "domestic",
}
UNITS = {
    "HOUR": "hour",
    "KWH": "kWh",
    "MINUTE": "minute",
}
DAYS_MAP = {three.lower(): [two] for two, three in zip(DAYS, DAYS_3_LETTERS)}
DAYS_MAP["alldays"] = DAYS


def convertFixedFeeAmountUnit(price: dict, amount, unit: str | None) -> str:
    if unit is None or unit == "SESSION":
        return f"{amount} {price['currencyCode']}"
    else:
        return f"{amount} {price['currencyCode']}/{UNITS[unit]}"


def convertFixedFee(price: dict, fee: dict) -> str:
    return convertFixedFeeAmountUnit(price, fee["amount"], fee.get("unit"))


def asOpeningHoursInRestriction(hours) -> str:
    s = hours.as_opening_hours()
    if ";" in s:
        return f"({s})"
    else:
        return s.removeprefix("Mo-Su ")


def convertTouFeeList(price: dict, dayFees: list) -> str:
    charges = {}
    for dayFee in dayFees:
        if dayFee["startTime"] == dayFee["endTime"]:
            continue
        fee = (dayFee["fee"]["amount"], dayFee["fee"]["unit"])
        if fee not in charges:
            charges[fee] = OpeningHours()
        charges[fee].add_days_range(
            DAYS_MAP[dayFee["day"]], time.gmtime(dayFee["startTime"]), time.gmtime(dayFee["endTime"])
        )
    return "; ".join(
        f"{convertFixedFeeAmountUnit(price, amount, unit)} @ {asOpeningHoursInRestriction(days)}"
        for (amount, unit), days in charges.items()
    )


class ChargepointSpider(Spider):
    name = "chargepoint"
    item_attributes = {"brand": "ChargePoint", "brand_wikidata": "Q5176149"}
    requires_proxy = True

    def make_request(self, query: dict, **kwargs) -> JsonRequest:
        return JsonRequest(
            url="https://mc.chargepoint.com/map-prod/v2?"
            + urllib.parse.quote(json.dumps(query, separators=(",", ":")).encode("utf-8")),
            **kwargs,
        )

    def make_map_data_request(self, bounds: dict) -> JsonRequest:
        return self.make_request(
            {"map_data": bounds | {"screen_width": 100, "screen_height": 100}}, callback=self.parse_map_data
        )

    def make_station_list_request(self, bounds: dict, page_offset: str = "") -> JsonRequest:
        return self.make_request(
            {
                "station_list": bounds
                | {"screen_width": 100, "screen_height": 100, "page_size": 50, "page_offset": page_offset}
            },
            callback=self.parse_station_list,
            cb_kwargs={"bounds": bounds},
        )

    async def start(self):
        yield self.make_map_data_request(
            {
                "sw_lon": -122.20266475,
                "sw_lat": 36.89302569,
                "ne_lon": -121.20838296,
                "ne_lat": 37.48473243,
            }
        )

    def parse_map_data(self, response):
        if "error" in response.json():
            self.logger.error(f"Server error from {response.url} : {response.json()['error']}")
            if "map_data" not in response.json():
                yield get_retry_request(
                    response.request,
                    spider=self,
                    reason=response.json()["error"],
                )

        map_data = response.json()["map_data"]

        if "error" in map_data:
            self.logger.error(f"Error in map_data from {response.url} :  {map_data['error']}")

        for blob in map_data.get("blobs", []):
            total_station_count = sum(blob["port_count"].values())
            if total_station_count <= 0:
                pass
            elif total_station_count < 1000:
                # If there are few enough stations to be covered by a paginated station_list request, use that
                yield self.make_station_list_request(blob["bounds"])
            else:
                # Otherwise, zoom in further
                yield self.make_map_data_request(blob["bounds"])

        for station in []:  # map_data.get("stations", []):
            # Start with the station information we have in this request
            yield self.parse_station_in_list(station)
            # Also queue a low-priority request to get more detailed information
            yield JsonRequest(
                f"https://mc.chargepoint.com/map-prod/v3/station/info?deviceId={station['device_id']}",
                callback=self.parse_standalone_station,
                priority=1,
            )

    def parse_station_list(self, response, bounds: dict):
        if "error" in response.json():
            self.logger.error(f"Server error from {response.url} : {response.json()['error']}")
            if "station_list" not in response.json():
                yield get_retry_request(
                    response.request,
                    spider=self,
                    reason=response.json()["error"],
                )

        station_list = response.json()["station_list"]

        if "error" in station_list:
            self.logger.error(f"Error in station_list from {response.url} : {station_list['error']}")
            if "stations" not in station_list:
                yield get_retry_request(
                    response.request,
                    spider=self,
                    reason=station_list["error"],
                )

        if "page_offset" in station_list and station_list["page_offset"] != "last_page":
            yield self.make_station_list_request(bounds, station_list["page_offset"])

        for station in station_list.get("stations", []):
            # yield self.parse_station_in_list(station)
            yield JsonRequest(
                f"https://mc.chargepoint.com/map-prod/v3/station/info?deviceId={station['device_id']}",
                callback=self.parse_standalone_station,
                priority=1,
            )

    def parse_station_in_list(self, station: dict):
        item = DictParser.parse(station)

        item["name"] = " / ".join(filter(None, [station.get("name1"), station.get("name2")])).title()
        item["ref"] = station["device_id"]
        item["website"] = f"https://driver.chargepoint.com/stations/{station['device_id']}"
        item["extras"]["network"] = station["network_display_name"]
        item["extras"]["capacity"] = station["total_port_count"]

        if station.get("access_restriction", "NONE") != "NONE":
            item["extras"]["access"] = "private"

        apply_yes_no(
            Extras.WHEELCHAIR, item, station.get("parking_accessibility") in ("DISABLED_PARKING", "VAN_ACCESSIBLE")
        )
        apply_yes_no(Extras.FEE, item, station["payment_type"] == "paid", station["payment_type"] != "free")

        maxPowerPerSocket = defaultdict(float)
        for port in station["ports"]:
            if port["port_type"] in SOCKET_TYPES:
                socket_type = SOCKET_TYPES[port["port_type"]]
            else:
                self.logger.debug(f"On station {station['device_id']}: unknown socket type {port['port_type']}")
                self.crawler.stats.inc_value(f"atp/{self.name}/unhandled_socket_type/{port['port_type']}")
                socket_type = "unknown"
            apply_yes_no(f"socket:{socket_type}", item, True)
            if "available_power" in port:
                maxPowerPerSocket[socket_type] = max(maxPowerPerSocket[socket_type], float(port["available_power"]))
        for socket_type, max_power in maxPowerPerSocket.items():
            item["extras"][f"socket:{socket_type}:output"] = f"{max_power} kW"

        apply_category(Categories.CHARGE_POINT, item)

        return item

    def convertFee(self, price: dict, fee: dict, item: Feature) -> None:
        if len(fee) > 1:
            self.logger.warning(f"Station {item['ref']} has multiple available fee types: {fee}")
        if durationBasedFee := fee.get("durationBasedFee"):
            item["extras"][
                "charge:conditional"
            ] = f"{convertFixedFee(price, durationBasedFee['initialFee'])} @ stay < {durationBasedFee['initialFee']['duration'] / 3600} hours"
            item["extras"]["charge"] = convertFixedFee(price, durationBasedFee["nextFee"])
        elif fixedFee := fee.get("fixedFee"):
            item["extras"]["charge"] = convertFixedFee(price, fixedFee)
        elif touFeeList := fee.get("touFeeList"):
            item["extras"]["charge:conditional"] = convertTouFeeList(price, touFeeList)
        elif chargingBasedFee := fee.get("chargingBasedFee"):
            if whileNotCharging := chargingBasedFee.get("whileNotCharging"):
                item["extras"]["charge"] = convertFixedFee(price, whileNotCharging)
            if whileCharging := chargingBasedFee.get("whileCharging"):
                item["extras"]["charge:conditional"] = f'{convertFixedFee(price, whileCharging)} @ "charging"'
        else:
            self.logger.error(f"No supported fee type found on station {item['ref']}: {fee}")

    def getSocketType(self, connector: dict) -> str:
        if connector["displayPlugType"] in SOCKET_TYPES:
            return SOCKET_TYPES[connector["displayPlugType"]]
        else:
            self.crawler.stats.inc_value(f"atp/{self.name}/unhandled_socket_type/{connector['displayPlugType']}")
            return "unknown"

    def parse_standalone_station(self, response):
        station = response.json()
        item = DictParser.parse(station)

        item["name"] = " / ".join(filter(None, station.get("name", []))).title()
        item["ref"] = station["deviceId"]
        item["website"] = f"https://driver.chargepoint.com/stations/{station['deviceId']}"
        item["extras"]["model"] = station.get("modelNumber")
        item["extras"]["network"] = station["network"]["displayName"]
        item["operator"] = station["hostName"]
        item["extras"]["capacity"] = station["portsInfo"]["portCount"]

        if station.get("accessRestriction", "NONE") != "NONE":
            item["extras"]["access"] = "private"

        apply_yes_no(
            Extras.WHEELCHAIR, item, station.get("parkingAccessibility") in ("DISABLED_PARKING", "VAN_ACCESSIBLE")
        )

        maxPowerPerSocket = defaultdict(float)
        for port in station["portsInfo"].get("ports", []):
            if "powerRange" in port and port["powerRange"]["unit"] != "kW":
                self.logger.error(
                    f"Unexpected power unit {port['powerRange']['unit']} on station {station['deviceId']}"
                )
                continue
            for connector in port["connectorList"]:
                socket_type = self.getSocketType(connector)
                apply_yes_no(f"socket:{socket_type}", item, True)
                if "powerRange" in port:
                    maxPowerPerSocket[socket_type] = max(
                        maxPowerPerSocket[socket_type], float(port["powerRange"]["max"])
                    )
        for socket_type, max_power in maxPowerPerSocket.items():
            item["extras"][f"socket:{socket_type}:output"] = f"{max_power} kW"
        for connector in station["portsInfo"].get("sitePortInfoList", []):
            socket_type = self.getSocketType(connector)
            apply_yes_no(f"socket:{socket_type}", item, True)

        if "stationPrice" in station:
            price = station["stationPrice"]
            apply_yes_no(Extras.FEE, item, not price.get("free", False), False)
            if not price.get("free", False) and "currencyCode" in price:
                if energyFee := price.get("energyFee"):
                    self.convertFee(price, energyFee, item)
                elif parkingFee := price.get("parkingFee"):
                    self.convertFee(price, parkingFee, item)
                elif flatFee := price.get("flatFee"):
                    item["extras"]["charge"] = convertFixedFee(price, flatFee)
                elif guestFee := price.get("guestFee"):
                    item["extras"]["charge"] = convertFixedFee(price, guestFee)
                else:
                    self.logger.error(
                        f"No supported pricing scheme found on station {station['deviceId']}; available: {price}"
                    )

        apply_category(Categories.CHARGE_POINT, item)

        yield item
