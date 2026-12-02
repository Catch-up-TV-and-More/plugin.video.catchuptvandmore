# -*- coding: utf-8 -*-
# Copyright: (c) 2017, SylvainCecchetto
# GNU General Public License v2.0+ (see LICENSE.txt or https://www.gnu.org/licenses/gpl-2.0.txt)

# This file is part of Catch-up TV & More

from __future__ import unicode_literals

import base64
import json
import math
import pickle
import random
import re
import time

# noinspection PyUnresolvedReferences
import inputstreamhelper
import requests
from requests.adapters import HTTPAdapter
import urlquick
# noinspection PyUnresolvedReferences
import xbmcvfs

from urllib3.util import create_urllib3_context
from urllib3 import PoolManager

try:
    from urllib.parse import quote, urlencode, urlparse
except ImportError:
    # noinspection PyUnresolvedReferences
    from urllib import quote, urlencode, urlparse
# noinspection PyUnresolvedReferences
from codequick import Listitem, Resolver, Route, Script
# noinspection PyUnresolvedReferences
from kodi_six import xbmcgui

from resources.lib import resolver_proxy, web_utils
from resources.lib.kodi_utils import get_kodi_version, get_selected_item_art, get_selected_item_label, \
    get_selected_item_info, INPUTSTREAM_PROP


URL_ROOT = 'https://www.canalplus.com/'
URL_CONFIG = 'https://player.canalplus.com/one/configs/v2/14'
PROD_URL = URL_CONFIG + '/mycanal/prod.json'
SECURE_GEN_HAPI = 'https://secure-gen-hapi.canal-plus.com'
URL_VIDEO_DATAS = SECURE_GEN_HAPI + '/conso/playset/unit/%s'
URL_STREAM_DATAS = SECURE_GEN_HAPI + '/conso/view'
CERTIFICATE_URL = 'https://secure-webtv-static.canal-plus.com/widevine/cert/cert_license_widevine_com.bin'
EMBEDER_URL = 'https://www.dailymotion.com/video/%s'

GENERIC_HEADERS = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:153.0) Gecko/20100101 Firefox/153.0', }
OFFER_ZONE = "cpfra"
DEVICE_ID = "3"
DRM_ID = "31"
OFFER_LOCATION = 'fr'

LIVE_MYCANAL = {
    'cnews': 480,
    'cstar': 513,
    'cnews_prime': 1172,
    'europe1': 1173,
}

LIVE_DAILYMOTION = {
    'cnews': 'x3b68jn',
    'cstar': 'x5gv5v0',
    'cnews_prime': 'x9u4hka',
    'europe1': 'xqjkfz',
}


class AddedCipherAdapter(HTTPAdapter):
    # Fix issue SSLError: dh key too small on some device.
    def init_poolmanager(self, connections, maxsize, block=False):
        ctx = create_urllib3_context(ciphers=":HIGH:!DH:!aNULL")
        self.poolmanager = PoolManager(
            num_pools=connections,
            maxsize=maxsize,
            block=block,
            ssl_context=ctx
        )


def get_key_id():
    def rnd():
        floor = math.floor((1 + random.random()) * 9007199254740991)
        s = hex(int(floor))
        return str(s)[4:]

    ts = int(1000 * time.time())

    device_key_id = str(ts) + '-' + rnd()
    device_id_full = device_key_id + ':0:' + str(ts + 2000) + '-' + rnd()
    session_id = str(ts + 3000) + '-' + rnd()
    return device_key_id, device_id_full, session_id


def is_valid_drm(drm_type):
    return (drm_type == "DRM MKPC Widevine DASH"
            or drm_type == "Non protégé"
            or drm_type == "UNPROTECTED"
            or drm_type == 'DRM_MKPC_WIDEVINE_DASH'
            or drm_type == 'DRM_WIDEVINE')


def get_certificate_data(plugin, certificate_url, session_requests):
    resp = session_requests.get(certificate_url, headers=GENERIC_HEADERS)
    if not resp:
        plugin.notify(plugin.localize(30600), 'get_certificate_data response: empty')
        return None
    return base64.b64encode(resp.content).decode('utf-8')


def get_pass_token(plugin, data_pass, pass_url, session_requests):
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Origin": URL_ROOT,
        "Referer": URL_ROOT,
        "User-Agent": web_utils.get_random_windows_ua()
    }
    resp = session_requests.post(pass_url, data=data_pass, headers=headers, timeout=3)
    if not resp:
        plugin.notify(plugin.localize(30600), 'get_pass_token response: empty')
        return None, None
    resp_json = resp.json()
    pass_token = resp_json['response']['passToken']
    device_id = resp_json["response"]["userData"]["deviceId"].split(':')[0]
    return pass_token, device_id


def get_config(plugin, session_requests):
    resp = session_requests.get(PROD_URL, headers=GENERIC_HEADERS)
    if not resp:
        plugin.notify(plugin.localize(30600), 'get_config response: empty')
        return None
    resp_json = resp.json()
    live_init = resp_json['live']['init'].format(offerZone=OFFER_ZONE, deviceId=DEVICE_ID)
    pass_url = resp_json['pass']['url'].format(offerLocation=OFFER_LOCATION)
    certificate_url = resp_json['drm']['certificates']['widevine']
    portail_id = resp_json['pass']['portailId']
    license_url = resp_json['live']['licence'].format(offerZone=OFFER_ZONE, drmId=DRM_ID, provider='Widevine')
    return certificate_url, license_url, live_init, pass_url, portail_id


def get_live_token(plugin, epg_id, device_key_id, live_init, pass_token, session_requests):
    has_drm = True
    live_url = None
    headers = {
        "User-Agent": web_utils.get_random_windows_ua(),
        "Accept": "application/json, text/plain, */*",
        "Content-Type": "application/json",
        "referrer": URL_ROOT
    }
    data = {
        'ServiceRequest': {
            'InData': {
                'UseRmuTokenPlaceHolder': True,
                'PassData': {
                    'Id': 0,
                    'Token': pass_token,
                },
                'DeviceKeyId': 'device-device',
                'PDSData': {
                    'GroupTypes': '1;2;4',
                },
                'Swap': [],
                'DeviceSpecificities': {
                    'BpkCompatibility': True,
                },
                'StreamKeyId': True,
            },
        },
    }

    resp = session_requests.post(live_init, json=data, headers=headers)
    if not resp:
        plugin.notify(plugin.localize(30600), 'get_pass_token response: empty')
        return None

    resp_json = resp.json()
    array = resp_json["ServiceResponse"]["OutData"]
    live_token = array["LiveToken"]
    rmut_token = array["RMUToken"]

    for group in array.get("PDS", {}).get("ChannelsGroups", {}).get("ChannelsGroup", []):
        for channel in group.get("Channels", []):
            if str(epg_id) != str(channel.get("EpgId", None)):
                continue
            live_url = channel.get("WSXUrl", None)

            if channel.get("NoEncrypt", None) not in ["", None]:
                has_drm = str(channel["NoEncrypt"]).lower() != "true"
            if live_url is not None:
                break
        if live_url is not None:
            break

    return has_drm, live_url, live_token, rmut_token


@Resolver.register
def get_live_url(plugin, item_id, **kwargs):
    if xbmcgui.Dialog().select(Script.localize(30174), ["MyCanal", "Dailymotion"]):
        return resolver_proxy.get_stream_dailymotion(plugin, LIVE_DAILYMOTION[item_id], False, embeder=EMBEDER_URL % LIVE_DAILYMOTION[item_id])

    epg_id = LIVE_MYCANAL[item_id]
    device_key_id, device_id_full, session_id = get_key_id()
    session_requests = requests.sessions.Session()
    session_requests.mount(SECURE_GEN_HAPI, AddedCipherAdapter())
    certificate_url, license_url, live_init, pass_url, portail_id = get_config(plugin, session_requests)

    data_pass = {
        "deviceId": device_id_full,
        "media": "web",
        "noCache": "false",
        "portailId": portail_id,
        "sessionId": session_id,
        "passIdType": "pass",
        "vect": "INTERNET",
        "offerZone": OFFER_ZONE,
    }

    pass_token, device_id = get_pass_token(plugin, data_pass, pass_url, session_requests)
    if pass_token is None:
        return False

    has_drm, live_url, live_token, rmut_token = get_live_token(plugin, epg_id, device_key_id, live_init, pass_token, session_requests)
    if live_token is None:
        return False

    resp = session_requests.get(live_url.replace("{RMUToken}", rmut_token),
                                headers=GENERIC_HEADERS,
                                ).content.decode()

    if not resp:
        plugin.notify(plugin.localize(30600), 'get dash-ssl response: empty')
        return None

    resp_json = json.loads(resp)
    url_stream = resp_json["primary"]["src"]

    license_headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:153.0) Gecko/20100101 Firefox/153.0',
        'Content-Type': 'application/json',
    }

    # body_data = urllib.parse.quote(json.dumps(dict_data))+
    data_drm = quote('{"ServiceRequest":{"InData":{"EpgId":"' + str(epg_id) + '","DeviceKeyId":"' + device_key_id + '","LiveToken":"' + live_token + '","Mode":"MKPL","PersistentLicense":"false","ChallengeInfo":"b{SSM}"}}}')

    lic_req_data = json.dumps({
        "ServiceRequest": {
            "InData": {
                "EpgId": epg_id,
                "LiveToken": live_token,
                "DeviceKeyId": device_key_id,
                "ChallengeInfo": "{CHA-B64}",
                "Mode": "MKPL",
                "PersistentLicense": "false",
            },
        },
    }).encode("utf-8")

    if has_drm:
        certificate_data = get_certificate_data(plugin, certificate_url, session_requests)
        if certificate_data is None:
            return False

    item = Listitem()
    item.label = get_selected_item_label()
    item.art.update(get_selected_item_art())
    item.info.update(get_selected_item_info())
    item.path = url_stream
    item.property[INPUTSTREAM_PROP] = "inputstream.adaptive"
    item.property['inputstream.adaptive.manifest_type'] = 'mpd'
    item.property['inputstream.adaptive.stream_headers'] = urlencode(GENERIC_HEADERS)
    item.property['inputstream.adaptive.manifest_headers'] = urlencode(GENERIC_HEADERS)
    item.property['inputstream.adaptive.common_headers'] = urlencode(GENERIC_HEADERS)
    if has_drm:
        # Site uses Widevine L1 DRM for HD video streaming. If device hasn't capability, select SD video streaming.
        item.property['inputstream.adaptive.stream_selection_type'] = 'ask-quality'
        if get_kodi_version() < 22:
            item.property['inputstream.adaptive.license_type'] = 'com.widevine.alpha'
            item.property['inputstream.adaptive.license_key'] = license_url + '|' + urlencode(
                license_headers) + '|' + data_drm + '|JBLicenseInfo'
            item.property['inputstream.adaptive.server_certificate'] = certificate_data
        else:
            drm_cfg = {'com.widevine.alpha':
                       {'license':
                        {'server_certificate': certificate_data,
                         'server_url': license_url,
                         'req_headers': urlencode(license_headers),
                         'req_data': base64.b64encode(lic_req_data).decode("utf-8"),
                         'unwrapper': 'json,base64',
                         'unwrapper_params':
                         {'path_data': 'ServiceResponse/OutData/LicenseInfo'}}}}

            item.property['inputstream.adaptive.drm'] = json.dumps(drm_cfg)
    return item
