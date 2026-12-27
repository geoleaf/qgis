# SPDX-License-Identifier: GPL-2.0-or-later
"""A map service on this computer, for the tests: tiles, WMS, WMTS, WFS and GeoJSON.

Each path answers in one way: `/open` lets any site read, `/closed` lets none, `/empty` is an error,
`/partial` holds features back, `/vague` does not know how many it has, and `/swapped`
puts the latitude first.
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, ClassVar
from urllib.parse import parse_qsl, urlsplit

from qgis.PyQt.QtCore import QBuffer, QByteArray, QIODevice

from tests_qgis.support import image

PLACES = (("Paris", 2.35, 48.86), ("Lyon", 4.83, 45.76), ("Brest", -4.49, 48.39))
_XML = '<?xml version="1.0" encoding="UTF-8"?>'
_LINK = 'xmlns:xlink="http://www.w3.org/1999/xlink"'

WMS = f"""{_XML}<WMS_Capabilities version="1.3.0" xmlns="http://www.opengis.net/wms" {_LINK}>
<Service><Name>WMS</Name><Title>t</Title><OnlineResource xlink:href="@"/></Service>
<Capability><Request><GetMap><Format>image/png</Format><DCPType><HTTP><Get>
<OnlineResource xlink:href="@"/></Get></HTTP></DCPType></GetMap></Request>
<Layer><Title>t</Title><CRS>EPSG:3857</CRS><CRS>EPSG:4326</CRS><EX_GeographicBoundingBox>
<westBoundLongitude>-10</westBoundLongitude><eastBoundLongitude>10</eastBoundLongitude>
<southBoundLatitude>40</southBoundLatitude><northBoundLatitude>52</northBoundLatitude>
</EX_GeographicBoundingBox><Layer><Name>sols</Name><Title>Sols</Title></Layer></Layer>
</Capability></WMS_Capabilities>"""

WFS = f"""{_XML}<wfs:WFS_Capabilities version="2.0.0" xmlns:wfs="http://www.opengis.net/wfs/2.0"
 xmlns:ows="http://www.opengis.net/ows/1.1" xmlns:t="http://t" {_LINK}>
<ows:OperationsMetadata>
<ows:Operation name="DescribeFeatureType"><ows:DCP><ows:HTTP><ows:Get xlink:href="@"/></ows:HTTP>
</ows:DCP></ows:Operation>
<ows:Operation name="GetFeature"><ows:DCP><ows:HTTP><ows:Get xlink:href="@"/></ows:HTTP></ows:DCP>
</ows:Operation></ows:OperationsMetadata>
<wfs:FeatureTypeList><wfs:FeatureType><wfs:Name>t:villes</wfs:Name><wfs:Title>V</wfs:Title>
<wfs:DefaultCRS>urn:ogc:def:crs:EPSG::4326</wfs:DefaultCRS><ows:WGS84BoundingBox>
<ows:LowerCorner>-10 40</ows:LowerCorner><ows:UpperCorner>10 52</ows:UpperCorner>
</ows:WGS84BoundingBox></wfs:FeatureType></wfs:FeatureTypeList></wfs:WFS_Capabilities>"""

SCHEMA = f"""{_XML}<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema" xmlns:t="http://t"
 xmlns:gml="http://www.opengis.net/gml/3.2" targetNamespace="http://t"
 elementFormDefault="qualified">
<xsd:import namespace="http://www.opengis.net/gml/3.2"/>
<xsd:complexType name="villesType"><xsd:complexContent>
<xsd:extension base="gml:AbstractFeatureType"><xsd:sequence>
<xsd:element name="nom" type="xsd:string" minOccurs="0"/>
<xsd:element name="geom" type="gml:PointPropertyType" minOccurs="0"/>
</xsd:sequence></xsd:extension></xsd:complexContent></xsd:complexType>
<xsd:element name="villes" type="t:villesType"
 substitutionGroup="gml:AbstractFeature"/></xsd:schema>"""


def _gml() -> str:
    members = "".join(
        f'<wfs:member><t:villes gml:id="villes.{i}"><t:nom>{name}</t:nom><t:geom>'
        f'<gml:Point gml:id="p{i}" srsName="urn:ogc:def:crs:EPSG::4326"><gml:pos>{lat} {lon}'
        "</gml:pos></gml:Point></t:geom></t:villes></wfs:member>"
        for i, (name, lon, lat) in enumerate(PLACES)
    )
    return (
        f'{_XML}<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" '
        'xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:t="http://t" '
        f'numberMatched="3" numberReturned="3">{members}</wfs:FeatureCollection>'
    )


def collection(swapped: bool = False, whole: int | str = 3) -> str:
    """The same places as GeoJSON; `swapped` puts the latitude first, as some services do."""
    features = [
        {
            "type": "Feature",
            "properties": {"nom": name},
            "geometry": {"type": "Point", "coordinates": [lat, lon] if swapped else [lon, lat]},
        }
        for name, lon, lat in PLACES
    ]
    return json.dumps({"type": "FeatureCollection", "numberMatched": whole, "features": features})


def _count(here: str) -> int | str:
    return 9 if "partial" in here else "unknown" if "vague" in here else 3


def _picture() -> bytes:
    held = QByteArray()
    buffer = QBuffer(held)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image(256).save(buffer, "PNG")
    return bytes(held)


class _Handler(BaseHTTPRequestHandler):
    seen: ClassVar[list[str]] = []
    picture = b""

    def log_message(self, *_: Any) -> None:
        """Nothing on the console."""

    def _wfs(self, asked: dict[str, str], here: str) -> tuple[str, str]:
        request = asked.get("request", "").lower()
        if request == "getcapabilities":
            return "text/xml", WFS.replace("@", here)
        if request == "describefeaturetype":
            return "text/xml", SCHEMA
        if "json" in asked.get("outputformat", ""):
            return "application/json", collection("swapped" in here, _count(here))
        return "text/xml", _gml()

    def do_GET(self) -> None:
        self.seen.append(self.path)
        parts = urlsplit(self.path)
        asked = {k.lower(): v for k, v in parse_qsl(parts.query)}
        here = f"http://127.0.0.1:{self.server.server_address[1]}{parts.path}?"
        kind, body = "image/png", self.picture
        if parts.path.endswith("/wfs"):
            kind, body = self._wfs(asked, here)
        elif parts.path.endswith("/wms") and asked.get("request") == "GetCapabilities":
            kind, body = "text/xml", WMS.replace("@", here)
        elif parts.path.endswith(".geojson"):
            kind, body = "application/json", collection()
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(404 if parts.path.startswith("/empty") else 200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        if not parts.path.startswith("/closed"):
            self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(data)


@contextmanager
def service() -> Iterator[tuple[str, list[str]]]:
    """The address of the service while it runs, and the paths it was asked."""
    _Handler.picture, _Handler.seen = _picture(), []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}", _Handler.seen
    finally:
        server.shutdown()
        server.server_close()
