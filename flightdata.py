#
# flightdata.py
#
# This was originally pulled from here:
# https://github.com/martinohanlon/flightdata
#
# I made changes to work with the current mutability version of dump1090 and some tweaks to the default output
# kevinabrandon@gmail.com
#
# Original LICENSE from martinohanlon:
#
# Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
# documentation files (the "Software"), to deal in the Software without restriction, including without limitation
# the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software,
# and to permit persons to whom the Software is furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all copies or substantial portions
# of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED
# TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL
# THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF
# CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
# DEALINGS IN THE SOFTWARE.


import json
import logging
import math
from configparser import ConfigParser
from datetime import UTC, datetime
from time import sleep
from urllib.error import URLError
from urllib.request import urlopen

import geomath

logger = logging.getLogger(__name__)

# Read the configuration file for this application.
parser = ConfigParser()
parser.read("config.ini")

# Assign receiver variables.
receiver_latitude = float(parser.get("receiver", "latitude"))
receiver_longitude = float(parser.get("receiver", "longitude"))


class FlightData:
    def __init__(self, data_url=None, parser=None):
        self.data_url = data_url
        self.parser = parser
        self.aircraft = None
        self.refresh()

    def refresh(self):
        try:
            self.req = urlopen(self.data_url, timeout=10)
            self.raw_data = self.req.read()
            self.json_data = json.loads(self.raw_data.decode())
            self.time = datetime.fromtimestamp(self.parser.time(self.json_data), tz=UTC)
            self.aircraft = self.parser.aircraft_data(self.json_data, self.time)
        except URLError, TimeoutError:
            logger.exception("Network error fetching flight data")
            self.aircraft = []  # Return empty list instead of None
        except json.JSONDecodeError:
            logger.exception("Invalid JSON from flight data source")
            self.aircraft = []
        except Exception:
            logger.exception("Unexpected error refreshing flight data")
            self.aircraft = []


class AircraftData:
    def __init__(
        self,
        dhex,
        squawk,
        flight,
        registration,
        lat,
        lon,
        altitude,
        vert_rate,
        track,
        speed,
        messages,
        seen,
        mlat,
        nucp,
        seen_pos,
        rssi,
        dist,
        az,
        el,
        time,
    ):
        self.hex = dhex
        self.squawk = squawk
        self.flight = flight
        self.registration = registration
        self.lat = lat
        self.lon = lon
        self.altitude = altitude
        self.vert_rate = vert_rate
        self.track = track
        self.speed = speed
        self.messages = messages
        self.seen = seen
        self.mlat = mlat
        self.nucp = nucp
        self.seen_pos = seen_pos
        self.rssi = rssi
        self.distance = dist
        self.az = az
        self.el = el
        self.time = time

    def __str__(self):
        return f"<{self.__class__.__name__} {self.ident_desc()} dist={self.distance} el={self.el}>"

    def ident_desc(self):
        idents = [self.hex, self.registration]
        if self.flight != self.registration:
            idents.append(self.flight)
        idents = [i for i in idents if i]
        return "/".join(idents)


class AircraftDataParser:
    def __init__(self):
        pass

    def aircraft_data(self, json_data, time):
        raise NotImplementedError

    def time(self, json_data):
        raise NotImplementedError


class VRSDataParser(AircraftDataParser):
    def _parse_aircraft_data(self, a, time):
        alt = a.get("Alt", 0)
        dist = -1
        az = 0
        el = 0
        if "Lat" in a and "Long" in a:
            rec_pos = (receiver_latitude, receiver_longitude)
            ac_pos = (a["Lat"], a["Long"])
            dist = geomath.distance(rec_pos, ac_pos)
            az = geomath.bearing(rec_pos, ac_pos)
            el = math.degrees(math.atan(alt / (dist * 5280)))
        speed = 0
        if "Spd" in a:
            speed = geomath.knots_to_mph(a["Spd"])
        if "PosTime" in a:
            last_seen_time = datetime.fromtimestamp(a["PosTime"] / 1000.0, tz=UTC)
            seen = (time - last_seen_time).total_seconds()
        else:
            seen = 0
        ac_data = AircraftData(
            a.get("Icao", None).upper(),
            a.get("Sqk", None),
            a.get("Call", None),
            a.get("Reg", None),
            a.get("Lat", None),
            a.get("Long", None),
            alt,
            a.get("Vsi", 0),
            a.get("Trak", None),
            speed,
            a.get("CMsgs", None),
            seen,
            a.get("Mlat", False),
            None,  # NUCP
            None,  # Seen pos
            10.0 * math.log10(a.get("Sig", 0) / 255.0 + 1e-5),
            dist,
            az,
            el,
            time,
        )
        return ac_data

    def aircraft_data(self, json_data, time):
        aircraft_list = [
            self._parse_aircraft_data(d, time) for d in json_data["acList"]
        ]
        return aircraft_list

    def time(self, json_data):
        return json_data["stm"] / 1000.0


class Dump1090DataParser(AircraftDataParser):
    def aircraft_data(self, json_data, time):
        aircraft_list = []
        for a in json_data["aircraft"]:
            alt_raw = a.get("alt_baro", a.get("altitude", 0))
            # API may use string 'ground'
            if isinstance(alt_raw, str) and alt_raw.lower() == "ground":
                alt = 0.0
            else:
                try:
                    alt = float(alt_raw)
                except TypeError, ValueError:
                    alt = 0.0
            if alt == "ground":
                alt = 0
            dist = -1
            az = 0
            el = 0
            if "lat" in a and "lon" in a:
                dist = geomath.distance(
                    (receiver_latitude, receiver_longitude), (a["lat"], a["lon"])
                )
                az = geomath.bearing(
                    (receiver_latitude, receiver_longitude), (a["lat"], a["lon"])
                )
                try:
                    if dist and dist > 0:
                        # Ensure units are consistent (dist expected in miles -> 5280 ft/mile)
                        el = math.degrees(math.atan(alt / (dist * 5280)))
                    else:
                        el = 0.0
                except ValueError, KeyError, TypeError:
                    el = 0.0
            speed = 0
            if "speed" in a:
                speed = geomath.knots_to_mph(a["speed"])
            if "gs" in a:
                speed = geomath.knots_to_mph(a["gs"])
            if "mach" in a:
                speed = geomath.mach2mph(a["mach"])

            aircraftdata = AircraftData(
                a["hex"].upper() if "hex" in a else None,
                a.get("squawk", None),
                a.get("flight", None),
                None,
                a.get("lat", None),
                a.get("lon", None),
                alt,
                a.get("vert_rate", 0),
                a.get("track", None),
                speed,
                a.get("messages", None),
                a.get("seen", None),
                a.get("mlat", None),
                a.get("nucp", None),
                a.get("seen_pos", None),
                a.get("rssi", None),
                dist,
                az,
                el,
                time,
            )

            aircraft_list.append(aircraftdata)
        return aircraft_list

    def time(self, json_data):
        return json_data["now"]


if __name__ == "__main__":
    import os

    flightdata = FlightData()
    while True:
        os.system("clear")
        print("Now: {}".format(flightdata.time.strftime("%Y-%m-%d %H:%M:%S")))
        print(
            "|  icao   | flight  | miles |   az  |  el  |  alt  | mi/h  | vert  | rssi  | mesgs | seen |"
        )
        print(
            "|---------+---------+-------+-------+------+-------+-------+-------+-------+-------+------|"
        )
        sortedlist = []
        for a in flightdata.aircraft:
            if a.lat is None or a.lon is None:
                continue
            sortedlist.append(a)

        sortedlist.sort(key=lambda x: x.distance)  # actually do the sorting here

        for a in sortedlist:
            print(
                "| {:<7} | {:^8}| {:>5} | {:>5} | {:>4} | {:>5} | {:>5} | {:>+5} | {:>5} | {:>5} | {:>4} |".format(
                    a.hex,
                    a.flight,
                    f"{a.distance:.1f}",
                    f"{a.az:.1f}",
                    f"{a.el:.1f}",
                    a.altitude,
                    f"{a.speed:.1f}",
                    a.vert_rate,
                    f"{a.rssi:0.1f}",
                    a.messages,
                    f"{a.seen:.1f}",
                )
            )
        sleep(0.5)
        flightdata.refresh()
